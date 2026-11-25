#!/usr/bin/env python3
"""Run one official workload per native Qt process and optionally sample helpers."""
import argparse
import functools
import json
import math
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer


ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'build/speedometer-supervision11'
SUITES = ('React-Stockcharts-SVG', 'NewsSite-Next', 'TodoMVC-jQuery')
STEPS = (('Render', 'PanTheChart', 'ZoomTheChart'), ('NavigateToUS', 'NavigateToWorld', 'NavigateToPolitics'),
         ('Adding100Items', 'CompletingAllItems', 'DeletingAllItems'))
SCRIPTS = ROOT / 'scripts'


def add_geometry_probe(page):
    resources = page.parent / 'resources'
    upstream = resources.resolve(strict=True)
    resources.unlink()
    resources.mkdir()
    for item in upstream.iterdir():
        if item.name != 'benchmark-runner.mjs':
            (resources / item.name).symlink_to(item)
    runner = (upstream / 'benchmark-runner.mjs').read_text()
    before = '            test.run(this._page);'
    after = '        suiteResults.total += total;'
    if runner.count(before) != 1 or runner.count(after) != 1:
        raise ValueError('官方计时入口不匹配')
    runner = runner.replace(before, '''            const metrics = {calls: 0, ms: 0};
            let depth = 0;
            const restores = [];
            for (const realm of [window, this._frame.contentWindow]) {
                for (const [proto, name] of [[realm.Element.prototype, "getBoundingClientRect"],
                        [realm.Document.prototype, "elementFromPoint"]]) {
                    const original = proto[name];
                    proto[name] = function (...args) {
                        if (depth++) {
                            try { return original.apply(this, args); } finally { depth--; }
                        }
                        const start = performance.now();
                        try { return original.apply(this, args); } finally {
                            metrics.ms += performance.now() - start;
                            metrics.calls++;
                            depth--;
                        }
                    };
                    restores.push(() => { proto[name] = original; });
                }
            }
            try { test.run(this._page); } finally { for (const restore of restores) restore(); }
            this.geometryProbe = metrics;''').replace(after,
        '        suiteResults.tests[test.name].geometryProbe = this.geometryProbe;' + chr(10) + after)
    (resources / 'benchmark-runner.mjs').write_text(runner)


def measure(suite, directory, port, args):
    entry = subprocess.check_output([sys.executable, SCRIPTS / 'prepare-browserbench-run.py',
        '--source', ROOT / '.local/src/ohos-browserbench-webkit/Websites/browserbench.org',
        '--directory', directory / 'www', '--suite', 'Speedometer3.1'], text=True).strip()
    result = directory / (entry.split('/')[1] + '.json')
    if args.geometry:
        add_geometry_probe(directory / 'www' / entry.lstrip('/'))
    url = f'http://127.0.0.1:{port}{entry}?suite={suite}&iterationCount={args.iterations}'
    env = dict(os.environ, QT_PLUGIN_PATH=str(ROOT / 'build/host-qt-sdk/6.12.0/macos/plugins'))
    binary = WORK / 'Ladybird.app/Contents/MacOS/Ladybird'
    env['LIBJS_JIT'] = 'threshold=1600' if args.candidate else 'threshold=400'
    if args.compile_threads:
        env['LIBJS_JIT'] += f',compile-threads={args.compile_threads}'
    if args.interpreter:
        env['LIBJS_JIT'] = 'off'
    if args.gc_threads:
        env['LIBGC_MARKER_THREADS'] = str(args.gc_threads)
    else:
        env.pop('LIBGC_MARKER_THREADS', None)
    if args.style_threads is not None:
        env['LIBWEB_STYLE_THREADS'] = str(args.style_threads)
    else:
        env.pop('LIBWEB_STYLE_THREADS', None)
    if args.sample:
        env.update(LADYBIRD_DISPLAY_LIST_TIMING='1', LADYBIRD_RUST_PAINTING_TIMING='1')
    if args.mach_send:
        probe = directory / 'mach-send.dylib'
        if not probe.exists():
            subprocess.run(['cc', '-dynamiclib', '-O2', '-Wall', '-Wextra', '-Werror',
                SCRIPTS / 'speedometer-mach-send.c', '-o', probe], check=True)
        env['DYLD_INSERT_LIBRARIES'] = str(probe)
    with (directory / f'{suite}.log').open('w') as log:
        browser = subprocess.Popen([binary, '--temporary-profile', '--test-mode', url],
            env=env, stdout=log, stderr=log, start_new_session=True)
        deadline = time.monotonic() + 150
        samplers = {}
        try:
            while not result.exists():
                if browser.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(f'{suite} 未回传，请检查 {log.name}')
                if args.sample:
                    rows = [line.split(None, 2) for line in subprocess.check_output(
                        ['ps', '-axo', 'pid=,ppid=,comm='], text=True).splitlines()]
                    hubs = {pid for pid, parent, command in rows if parent == str(browser.pid)
                            and Path(command).name == 'Hub'}
                    for pid, parent, command in rows:
                        name = Path(command).name
                        if parent in hubs and name in ('WebContent', 'Compositor') and pid not in samplers:
                            target = directory / f'{suite}-{name}-{pid}.sample'
                            samplers[pid] = subprocess.Popen(['sample', pid, '120', '2', '-file', target],
                                stdout=log, stderr=log)
                time.sleep(.25)
            payload = json.loads(result.read_text())
            if not payload['valid'] or len(payload['details']) != args.iterations or any(
                    set(item['tests']) != {suite} for item in payload['details']):
                raise RuntimeError(f'{suite} 结果不完整')
            for item in payload['details']:
                steps = item['tests'][suite]['tests']
                if set(steps) != set(STEPS[SUITES.index(suite)]) or any(
                    not math.isfinite(step['tests'][phase]) or step['tests'][phase] <= 0
                    for step in steps.values() for phase in ('Sync', 'Async')
                ):
                    raise ValueError(f'{suite} 缺少有效步骤')
            print(suite, result.name, flush=True)
        finally:
            try:
                os.killpg(browser.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            browser.wait(timeout=15)
            for sampler in samplers.values():
                sampler.wait(timeout=30)
    if args.mach_send:
        output = (directory / f'{suite}.log').read_text()
        if any(f'IPC_SEND process={process} ' not in output for process in ('Ladybird', 'Hub')):
            raise ValueError(f'{suite} 缺少 Qt UI 或 Hub 的发送记录')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--candidate', action='store_true', help='推迟热点函数 JIT 编译阈值到 1600')
    parser.add_argument('--style-threads', type=int, choices=range(1, 17))
    parser.add_argument('--compile-threads', type=int, choices=range(1, 9))
    parser.add_argument('--gc-threads', type=int, choices=range(1, 9))
    parser.add_argument('--interpreter', action='store_true', help='使用解释器以接近 0047 的 LibJS 构建')
    parser.add_argument('--geometry', action='store_true', help='在单独诊断轮测量同步几何读取与命中测试')
    parser.add_argument('--mach-send', action='store_true', help='记录主机 LibIPC 数据消息的 Mach 发送调用')
    parser.add_argument('--iterations', type=int, default=10)
    args = parser.parse_args()
    if args.iterations < 1 or (args.interpreter and (args.candidate or args.compile_threads)):
        parser.error('迭代次数须大于零，解释器模式不能设置 JIT 参数')
    if not (WORK / 'Ladybird.app/Contents/MacOS/Ladybird').is_file():
        subprocess.run([sys.executable, SCRIPTS / 'prepare-speedometer-qt.py'], check=True)
    checkout = ROOT / '.local/src/ohos-browserbench-webkit'
    suite_path = 'Websites/browserbench.org/Speedometer3.1'
    tree = subprocess.check_output(['git', '-C', checkout, 'rev-parse', f'HEAD:{suite_path}'], text=True).strip()
    if tree != 'f67a67ef89ac4fd2bd53febfabfc0a326951da4c' or subprocess.check_output(
            ['git', '-C', checkout, 'status', '--porcelain', '--', suite_path]):
        raise ValueError('Speedometer 3.1 检出与留证的官方版本不符')
    directory = Path(tempfile.mkdtemp(dir=WORK, prefix='profile-'))
    print(directory, flush=True)
    handler = runpy.run_path(str(SCRIPTS / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
    (directory / 'options.json').write_text(json.dumps(dict(vars(args), officialTree=tree)))
    class BenchServer(ThreadingHTTPServer):
        request_queue_size = 128

    with BenchServer(('127.0.0.1', 0), functools.partial(handler,
            directory=directory / 'www', results_dir=directory)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for suite in SUITES:
                measure(suite, directory, server.server_port, args)
        finally:
            server.shutdown()
    if args.sample:
        subprocess.run([sys.executable, SCRIPTS / 'summarize-speedometer-profile.py', directory], check=True)


if __name__ == '__main__':
    main()
