"""Measure five alternating JIT pairs per official suite, in fresh Qt processes."""
import argparse
import functools
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import runpy
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time

from release14_host import audit, build_inputs, output, quiet, snapshot, stamp

scripts = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('build', type=Path)
args = parser.parse_args()
build = args.build.resolve(strict=True)
qt = build / 'native/bin/Ladybird.app/Contents/MacOS'
work = Path(tempfile.mkdtemp(prefix='matrix-', dir=build))
print(work, flush=True)
source = scripts.parent / '.local/src/ohos-browserbench-webkit/Websites/browserbench.org'
trees = {'Speedometer3.1': 'f67a67ef89ac4fd2bd53febfabfc0a326951da4c',
         'JetStream2.2': '632d159c8832b3c7c2996fe100ca9de243ef5d89'}
targets = ('React-Stockcharts-SVG', 'NewsSite-Next', 'TodoMVC-jQuery')
environment = {key: value for key, value in os.environ.items() if not key.startswith(
    ('ASAN_', 'UBSAN_', 'MSAN_', 'TSAN_', 'LSAN_', 'DYLD_', 'QT_', 'QML', 'LIBJS_', 'LIBGC_', 'LIBWEB_', 'LADYBIRD_'))}
environment.update(QT_PLUGIN_PATH=str(build / 'deps/arm64-osx-dynamic/Qt6/plugins'), LADYBIRD_SOURCE_DIR=str(build / 'src'))


def save(name, data):
    (work / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


Handler = runpy.run_path(str(scripts / 'serve-browser-acceptance.py'))['IsolatedPageHandler']


class QuietHandler(Handler):
    def log_message(self, fmt, *args):
        if len(args) < 2 or str(args[1]) not in ('200', '304'):
            super().log_message(fmt, *args)


class Server(ThreadingHTTPServer):
    request_queue_size = 128


def launch(label, url, mode, receipt=None):
    seen = {}
    start = time.monotonic()
    with (work / (label + '.log')).open('w') as log:
        proc = subprocess.Popen([qt / 'Ladybird', '--temporary-profile', '--test-mode', url], env=dict(environment, LIBJS_JIT=mode),
                                start_new_session=True, stdout=log, stderr=log)
        try:
            while True:
                rows, blockers = snapshot(work, label)
                if blockers:
                    return False
                if proc.poll() is not None:
                    raise RuntimeError((label, proc.returncode))
                if receipt and b'WebContent process crashed!' in (work / (label + '.log')).read_bytes():
                    raise RuntimeError(label + ' WebContent process crashed')
                audit(rows, proc.pid, mode, seen, label, work, qt, build)
                ready = {'Hub', 'Ladybird', 'WebContent', 'RequestServer'}.issubset(seen.values())
                if ready and (receipt.exists() if receipt else time.monotonic() - start > 8):
                    return True
                if time.monotonic() - start > (5400 if receipt else 60):
                    raise TimeoutError(label)
                time.sleep(3)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            proc.wait(timeout=20)


def score(suite, receipt):
    data = json.loads(receipt.read_text())
    if data['valid'] is not True or data['runId'] != receipt.stem or data['suite'] != suite:
        raise ValueError(receipt)
    if suite == 'JetStream2.2':
        tests = data['details']['JetStream2.0']['tests']
        if set(tests) != jet_names:
            raise ValueError('JetStream 子项缺失')
        values = [item['metrics']['Score']['current'][0] for item in tests.values()]
        if not all(math.isfinite(val) and val > 0 for val in values):
            raise ValueError('JetStream 子项分数异常')
        value = statistics.geometric_mean(values)
        if abs(data['score'] - value) > .000501:
            raise ValueError('JetStream 总分不符')
        timings = {}
    else:
        rounds = data['details']
        if len(rounds) != 10:
            raise ValueError('Speedometer 迭代缺失')
        for row in rounds:
            tests = row['tests']
            if set(tests) != speed_names or sum(len(test['tests']) for test in tests.values()) != 58:
                raise ValueError('Speedometer 子项缺失')
            values = [item['tests'][phase] for test in tests.values() for item in test['tests'].values() for phase in ('Sync', 'Async')]
            if not all(math.isfinite(val) and val > 0 for val in values) or not math.isclose(row['score'], 1000 / statistics.geometric_mean(test['total'] for test in tests.values()), rel_tol=1e-8):
                raise ValueError('Speedometer 分数不符')
        value = statistics.mean(row['score'] for row in rounds)
        timings = {name: statistics.mean(row['tests'][name]['total'] for row in rounds) for name in targets}
    return dict(score=value, ms=timings, receipt=receipt.name, viewport=data['viewport'], dpr=data['dpr'])


for suite, tree in trees.items():
    if output('git', '-C', source, 'rev-parse', 'HEAD:./' + suite) != tree or output('git', '-C', source, 'status', '--porcelain', '--', suite):
        raise ValueError(suite)
inputs = build_inputs(build, qt)
save('inputs.json', dict(trees=trees, **inputs))
sys.path.insert(0, str(scripts / 'media-measure'))
jet_names = runpy.run_path(str(scripts / 'media-measure/quiet-browserbench.py'))['JETSTREAM_TESTS']
blocks = (source / 'Speedometer3.1/resources/tests.mjs').read_text().split('Suites.push({')[1:]
speed_names = {re.search(r'name: "([^"]+)"', block)[1] for block in blocks if 'disabled: true' not in block}
if len(speed_names) != 20 or len(jet_names) != 64:
    raise ValueError('官方套件数不符')
quiet(work, 'preflight')
subprocess.run([sys.executable, scripts / 'verify-speedometer-jit-code.py', work, '--binary', qt / 'Ladybird', '--qt-plugins', environment['QT_PLUGIN_PATH']], env=environment, check=True)
runs = []
(work / 'www').mkdir()
with Server(('127.0.0.1', 0), functools.partial(QuietHandler, directory=work / 'www', results_dir=work)) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    while True:
        quiet(work, 'helper-smoke')
        if launch('helper-smoke', base + '/', 'on'):
            break
    for suite in trees:
        for pair in range(1, 6):
            for mode in (('on', 'off') if pair % 2 else ('off', 'on')):
                while True:
                    entry = output(sys.executable, scripts / 'prepare-browserbench-run.py', '--source', source, '--suite', suite, '--directory', work / 'www')
                    receipt = work / (entry.split('/')[1] + '.json')
                    label = f'{suite}-{pair}-{mode}-{receipt.stem}'
                    quiet(work, label)
                    started = stamp()
                    print(started, label, flush=True)
                    if launch(label, base + entry, mode, receipt):
                        break
                runs.append(dict(suite=suite, pair=pair, mode=mode, started=started, ended=stamp(), **score(suite, receipt)))
                save('runs.json', runs)
                print(label, runs[-1]['score'], flush=True)
    server.shutdown()
if len({(tuple(row['viewport']), row['dpr']) for row in runs}) != 1:
    raise ValueError('窗口尺寸发生改变')
if build_inputs(build, qt) != inputs:
    raise ValueError('测试期间构建产物发生改变')
summary = {}
for suite in trees:
    ratios = []
    for pair in range(1, 6):
        modes = {row['mode']: row for row in runs if row['pair'] == pair and row['suite'] == suite}
        ratios.append(dict(score=modes['on']['score'] / modes['off']['score'], **{
            name: modes['off']['ms'][name] / modes['on']['ms'][name] for name in modes['off']['ms']}))
    summary[suite] = dict(ratios=ratios, ranges={key: [min(row[key] for row in ratios), max(row[key] for row in ratios)] for key in ratios[0]})
save('summary.json', summary)
