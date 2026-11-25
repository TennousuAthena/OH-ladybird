#!/usr/bin/env python3
import argparse
import fcntl
import json
import math
import os
import runpy
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import measure
from benchmark_setup import settled_after_mute
from serve import server
from volume import write_record

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SDK = Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony')
TREES = {'JetStream2.2': '632d159c8832b3c7c2996fe100ca9de243ef5d89', 'MotionMark1.2': '22541e7199ba3d0df0846b68bbbac28f66cfe2a7'}
SUPPORTED_TREES = {**TREES, 'Speedometer3.1': 'f67a67ef89ac4fd2bd53febfabfc0a326951da4c'}
MOTION_TESTS = ['Multiply', 'Canvas Arcs', 'Leaves', 'Paths', 'Canvas Lines', 'Images', 'Design', 'Suits']
JETSTREAM_TESTS = frozenset('''
3d-cube-SP 3d-raytrace-SP Air Babylon Basic Box2D FlightPlanner HashSet-wasm ML OfflineAssembler UniPoker WSL
acorn-wtb ai-astar async-fs babylon-wtb base64-SP bomb-workers cdjs chai-wtb coffeescript-wtb crypto
crypto-aes-SP crypto-md5-SP crypto-sha1-SP date-format-tofte-SP date-format-xparb-SP delta-blue earley-boyer
espree-wtb first-inspector-code-load float-mm.c gaussian-blur gbemu gcc-loops-wasm hash-map jshint-wtb
json-parse-inspector json-stringify-inspector lebab-wtb mandreel multi-inspector-code-load n-body-SP navier-stokes
octane-code-load octane-zlib pdfjs prepack-wtb quicksort-wasm raytrace regex-dna-SP regexp richards richards-wasm
segmentation splay stanford-crypto-aes stanford-crypto-pbkdf2 stanford-crypto-sha256 string-unpack-code-SP
tagcloud-SP tsf-wasm typescript uglify-js-wtb
'''.split())


def preflight(source, suites):
    def git(*args):
        return subprocess.check_output(['git', '--no-optional-locks', '-C', source, *args], text=True).strip()
    for suite in suites:
        if not (source / suite / 'index.html').is_file() or git('rev-parse', 'HEAD:./' + suite) != SUPPORTED_TREES[suite]:
            raise ValueError('缺少锁定版本的资源 ' + suite)
    if git('status', '--porcelain', '--', *suites):
        raise ValueError('基准资源有未提交的更改')


def validate(directory, results, suite, pairs, browser_filter=None):
    rows = json.loads((directory / 'summary.json').read_text())
    expected = [(pair, browser) for pair in range(1, pairs + 1) for browser in
                (('ladybird','system') if pair % 2 else ('system','ladybird')) if browser_filter in (None, browser)]
    if [(row['pair'], row['browser']) for row in rows] != expected or len({r['runId'] for r in rows}) != len(rows):
        raise ValueError('配对顺序、数量或样本标识不匹配')
    for row in rows:
        data = json.loads((results / (row['runId'] + '.json')).read_text())
        score = data.get('score')
        if (row.get('completed') is not True or data.get('valid') is not True or row.get('valid') is not True
                or data.get('runId') != row['runId'] or data.get('suite') != suite or row['suite'] != suite
                or type(score) not in (int,float) or not math.isfinite(score) or score <= 0 or row.get('score') != score):
            raise ValueError('分数、运行标识或套件回传无效')
        details = data.get('details')
        if suite == 'JetStream2.2':
            tests = details['JetStream2.0']['tests']
            if set(tests) != JETSTREAM_TESTS:
                raise ValueError('JetStream 2.2 完整浏览器运行需要锁定版本的全部 64 项')
            values = [item['metrics']['Score']['current'][0] for item in tests.values()]
            if not values or not all(type(value) in (int,float) and math.isfinite(value) and value > 0 for value in values):
                raise ValueError('缺少 JetStream 子项成绩')
            if abs(statistics.geometric_mean(values) - score) > .000501:
                raise ValueError('JetStream 公布总分与全部子项几何平均数不符')
        elif suite == 'Speedometer3.1':
            if len(details) != 10 or any(len(item['tests']) != 20 or sum(len(test['tests']) for test in item['tests'].values()) != 58 for item in details):
                raise ValueError('Speedometer 默认十轮、二十套和五十八个步骤不完整')
        else:
            if not isinstance(details, list) or len(details) != 3 or not all(isinstance(s, str) for s in details):
                raise ValueError('缺少 MotionMark 分项表')
            names, scores, errors = [[line.strip() for line in column.splitlines() if line.strip()] for column in details]
            if names != ['Test Name', *MOTION_TESTS] or len(scores) != 9 or scores[0] != 'Score' or len(errors) != 8:
                raise ValueError('MotionMark 八个子项不完整')
            values = [float(value) for value in scores[1:]]
            if any(not math.isfinite(value) or value <= 0 for value in values):
                raise ValueError('MotionMark 子项分数无效')
            lower = statistics.geometric_mean(max(value - .005, sys.float_info.min) for value in values)
            upper = statistics.geometric_mean(value + .005 for value in values)
            if not lower - .005001 <= score <= upper + .005001:
                raise ValueError('MotionMark 总分与八项几何平均数不符')
    if pairs >= 5 and browser_filter is None:
        summarize = runpy.run_path(str(HERE.parent / 'summarize-paired-benchmark.py'))['summarize']
        write_record(directory / 'paired.json', summarize(rows))
    return len(rows)


class Session:
    def __init__(self, out, record):
        self.out = out
        self.record = record
        self.audio_guard = None

    def update(self, **fields):
        self.record.update(fields)
        write_record(self.out / 'recovery.json', self.record)

    def hdc(self, *args):
        timeline = measure.Timeline(self.out, self.record['device'])
        result = timeline.run([self.record['hdc'], '-t', self.record['device'], *args], timeout=40)
        if '[Fail]' in result.stdout + result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def model(self):
        if self.hdc('shell', 'param get const.product.model') != 'HAD-W32':
            raise ValueError('设备型号与 HAD-W32 不符')

    def volume(self, action, output=None):
        if self.record.get('noAudio'):
            if action != 'check' or self.audio_guard is None:
                raise RuntimeError('无音频模式只允许运行中守卫的只读核验')
            output.mkdir()
            for name, arg in [('policy', '-v'), ('routes', '-d'), ('streams', '-s')]:
                (output/(name+'.txt')).write_text(self.hdc('shell', 'hidumper -s AudioPolicyService -a '+arg))
            return
        folder = self.out / 'volume'
        args = SimpleNamespace(**{key:self.record[key] for key in ('device','hdc','reader','policy_arg','routes_arg','volume_method')},
                                    volume_backend=self.record.get('volume_backend', 'sdk'), action=action, output=output or folder,
                                    volume_parent=folder / 'volume-session.json' if action == 'check' else None)
        try:
            measure.run(args)
        except Exception as error:
            if action == 'check':
                raise measure.PlaybackBlocked('测量前后音量核验失败') from error
            raise

    def before(self, bundle, directory):
        if not self.record.get('noAudio'):
            self.volume('check', directory / 'mute-before')
        self.update(active=bundle)

    def stop(self):
        if self.record.get('warmProject'):
            return
        bundle = self.record['active']
        if not bundle:
            return
        self.hdc('shell', 'aa force-stop ' + bundle)
        for _ in range(30):
            if not self.hdc('shell', 'pidof ' + bundle + ' || true'):
                self.update(active=None)
                return
            time.sleep(.2)
        raise RuntimeError('本轮浏览器仍在运行，保持静音')

    def after(self, bundle, directory):
        try:
            if not self.record.get('noAudio'):
                self.volume('check', directory / 'mute-after')
        finally:
            self.stop()

    def restore(self):
        if self.record['finished']:
            return
        self.model()
        self.stop()
        try:
            if (self.out / 'volume/volume-session.json').exists() and not self.record['volume_restored']:
                self.volume('restore')
                self.update(volume_restored=True)
        finally:
            address = self.record['forward']
            if address:
                listing = self.hdc('fport', 'ls').splitlines()
                matches = [line for line in listing if address in line.split()]
                if matches and (len(matches) != 1 or matches[0].split().count(address) != 2 or '[Forward]' in matches[0]):
                    raise RuntimeError('端口映射与本轮记录不符，保留恢复日志')
                if matches:
                    self.hdc('fport', 'rm', address, address)
                    if address in self.hdc('fport','ls').split():
                        raise RuntimeError('端口清理未得到确认')
                self.update(forward=None)
        if self.record['reader_pending']:
            self.hdc('shell', 'rm -f ' + self.record['reader'])
        self.update(reader_pending=False, finished=True)


def collect(args, out, audio_guard=None, frozen=None):
    suites = (args.suite,) if args.suite else tuple(TREES)
    source = args.source.resolve()
    preflight(source, suites)
    if audio_guard is not None:
        source = frozen
    write_record(out / 'plan.json', dict(device=args.device, browsers=[args.browser] if args.browser else ['ladybird', 'system'],
                                        rounds=args.pairs, pairs=0 if args.browser else args.pairs, source=str(source), trees={suite:SUPPORTED_TREES[suite] for suite in suites}))
    pages = out / 'pages'
    pages.mkdir()
    shutil.copyfile(ROOT / 'probes/browser/benchmark-launcher.html', pages / 'benchmark-launcher.html')
    native = args.sdk.resolve() / 'native'
    reader = out / 'audio-read'
    remote = None
    if audio_guard is None and args.volume_backend == 'sdk':
        subprocess.run([native/'llvm/bin/aarch64-unknown-linux-ohos-clang', '--sysroot='+str(native/'sysroot'), HERE/'audio-read.c', '-lohaudio', '-o', reader], check=True)
        remote = '/data/local/tmp/bench-read-'+uuid.uuid4().hex
    ocr = args.ocr.resolve()
    if not os.access(ocr, os.X_OK):
        ocr = out / 'read-device-screenshot'
        subprocess.run(['xcrun','swiftc', HERE.parent/'read-device-screenshot.swift','-o',ocr], check=True)
    session = Session(out, dict(device=args.device, hdc=str(args.sdk.resolve()/'toolchains/hdc'), reader=remote, volume_backend=args.volume_backend,
                                policy_arg=args.policy_arg, routes_arg=args.routes_arg, volume_method=args.volume_method,
                                forward=None, reader_pending=False, volume_restored=False, active=None, finished=False,
                                warmProject=bool(getattr(args, 'warm_project', None))))
    if audio_guard is not None:
        session.record['noAudio'] = True
        session.audio_guard = audio_guard
    paired = runpy.run_path(str(HERE.parent / 'collect-paired-navigation.py'))['main']
    results = out / 'results'
    report = {}
    with server(pages, results, benchmark=session.record['warmProject']) as http:
        port = str(http.server_port)
        address = 'tcp:' + port
        session.model()
        if address in session.hdc('fport','ls').split():
            raise RuntimeError('端口转发已存在')
        try:
            if remote:
                session.update(reader_pending=True)
                session.hdc('file','send', str(reader), remote)
                session.hdc('shell','chmod 700 ' + remote)
            if audio_guard is None:
                session.volume('mute')
            session.update(forward=address)
            session.hdc('rport',address,address)
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                for suite in suites:
                    target = out / suite
                    try:
                        setup = settled_after_mute(session, lambda *args: session.hdc('shell', ' '.join(args)),
                                                   out / (suite + '-setup-stable'), None)
                        status = paired(['--device',args.device,'--port',port,'--results',str(results),'--ocr',str(ocr),'--output-dir',str(target),
                                         '--pairs',str(args.pairs),'--suite',suite,'--pages',str(pages),'--benchmark-source',str(source),'--hdc',session.record['hdc'],
                                         *(['--browser', args.browser] if args.browser else []),
                                         *(['--warm-project', str(args.warm_project)] if session.record['warmProject'] else [])],
                                        before_start=session.before, after_result=session.after, manage_port=False,
                                        setup_conditions=setup, **({'audio_guard':audio_guard} if audio_guard else {}))
                        if status:
                            raise RuntimeError('采集器未取得完整成绩，见该套件目录')
                        if session.record['warmProject'] and audio_guard is None:
                            session.volume('check', target/'mute-after')
                        if audio_guard is None:
                            report[suite] = dict(samples=validate(target, results, suite, args.pairs, args.browser), complete=True)
                        else:
                            report[suite] = dict(complete=False, pendingHandback=True)
                    except Exception as error:
                        report[suite] = dict(complete=False, error=str(error))
                        if audio_guard is not None or isinstance(error, (InterruptedError, measure.PlaybackBlocked)):
                            raise
                        session.stop()
                    finally:
                        write_record(out / 'summary.json', report)
                    if audio_guard is None and not report[suite]['complete']:
                        session.volume('check', out / (suite + '-mute-check'))
            finally:
                http.shutdown()
        finally:
            session.restore()
    return 0 if audio_guard is not None else int(any(not row['complete'] for row in report.values()))


def collect_no_audio(args, out, frozen):
    from audited_speedometer import GuardedResources
    from renderer_guard import renderer_guard
    hdc = str(args.sdk.resolve()/'toolchains/hdc')

    @contextmanager
    def arm(directory):
        with renderer_guard(device=args.device, hdc=hdc, directory=directory/'renderer-guard',
                            mode='audited-zero-hit', workload=args.suite, audit=frozen.parent/'source-audit.json') as guard:
            guard.checkpoint()
            yield GuardedResources(frozen, guard.checkpoint)
            guard.checkpoint()

    try:
        collect(args, out, arm, frozen)
        target = out/args.suite
        rows = json.loads((target/'summary.json').read_bytes())
        if not rows or any(row.get('audioProtocol') != 'audited-zero-hit-v2' or row.get('projectReturned') is not True for row in rows):
            raise RuntimeError('缺少逐臂守卫或项目工作负载退出凭证')
        count = validate(target, out/'results', args.suite, args.pairs, args.browser)
    except BaseException as error:
        write_record(out/'summary.json', {args.suite:dict(complete=False, error=str(error) or type(error).__name__)})
        raise
    write_record(out/'summary.json', {args.suite:dict(complete=True, samples=count, audioProtocol='audited-zero-hit-v2')})
    return 0


def main(argv=None, *, audited_source=None):
    parser = argparse.ArgumentParser(description='静音运行 HAD-W32 双浏览器 JetStream 和 MotionMark 并恢复原值')
    commands = parser.add_subparsers(dest='action', required=True)
    run = commands.add_parser('run')
    run.add_argument('--device', required=True)
    run.add_argument('--source', type=Path, default=ROOT/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org')
    run.add_argument('--sdk', type=Path, default=SDK)
    run.add_argument('--ocr', type=Path, default=ROOT/'build/read-device-screenshot')
    run.add_argument('--suite', choices=SUPPORTED_TREES)
    run.add_argument('--pairs', type=int, choices=range(1,11), default=5)
    run.add_argument('--browser', choices=('ladybird', 'system'), help='每轮只测指定浏览器，结果作为独立样本')
    run.add_argument('--warm-project', type=Path)
    run.add_argument('--volume-method', choices=('toggle',), default='toggle')
    run.add_argument('--volume-backend', choices=('sdk', 'service'), default='sdk')
    run.add_argument('--policy-arg', default='-v')
    run.add_argument('--routes-arg', default='-d')
    restore = commands.add_parser('restore')
    for command in (run, restore):
        command.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    if getattr(args, 'warm_project', None) and args.suite != 'Speedometer3.1':
        parser.error('此暖进程入口仅适用于 Speedometer3.1')
    if audited_source is not None and (args.suite != 'Speedometer3.1' or not args.warm_project):
        parser.error('无音频模式要求暖 Speedometer3.1')
    out = args.output.resolve()
    if args.action == 'run':
        out.mkdir(parents=True, exist_ok=False)
    with (out/'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'restore':
            Session(out, json.loads((out/'recovery.json').read_text())).restore()
            return 0
        if audited_source is not None:
            return collect_no_audio(args, out, audited_source)
        return collect(args, out)


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    sys.exit(main())
