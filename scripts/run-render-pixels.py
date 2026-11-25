"""Run the eight rendering checks offline, or collect them from a WebGL-enabled HAP."""
import argparse
from functools import partial
from html import unescape
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import uuid


scripts = Path(__file__).resolve().parent
pages = scripts.parent / 'probes/browser'
page = 'render-pixels/index.html'
required = {'中文字体', '缺字回退', 'jpg', 'png', 'webp', 'avif', '实例化', '纹理采样'}


def host(browser, webgl):
    with tempfile.TemporaryDirectory() as profile:
        process = subprocess.run([
            browser, '--headless', '--no-first-run', '--disable-background-networking',
            *(['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] if webgl == 'on' else ['--disable-webgl']),
            '--allow-file-access-from-files',
            '--user-data-dir=' + profile, '--virtual-time-budget=10000', '--dump-dom',
            (pages / page).as_uri() + '?webgl=' + webgl], capture_output=True, text=True, timeout=60)
        match = re.search(r'<pre id="results">([^<]+)</pre>', process.stdout)
        if process.returncode or not match:
            raise RuntimeError('浏览器未完成测试\n' + process.stderr[-2000:])
        return json.loads(unescape(match[1]))


def device(args):
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    public = output / 'pages'
    shutil.copytree(pages / 'render-pixels', public / 'render-pixels')
    shutil.copyfile(pages / 'submit-acceptance.js', public / 'submit-acceptance.js')
    receipt = output / 'results'
    receipt.mkdir()
    handler = runpy.run_path(str(scripts / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
    run_id = uuid.uuid4().hex

    def hdc(*command):
        result = subprocess.run([args.hdc, '-t', args.device, *command], capture_output=True, text=True, timeout=30)
        if result.returncode or '[Fail]' in result.stdout + result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    with ThreadingHTTPServer(('127.0.0.1', 0), partial(handler, directory=public, results_dir=receipt)) as server:
        port = f'tcp:{server.server_port}'
        if port in hdc('fport', 'ls').split():
            raise RuntimeError('转发端口已占用 ' + port)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        hdc('rport', port, port)
        try:
            launch = subprocess.run([sys.executable, str(scripts / 'collect-browser-startup.py'),
                '--hdc', args.hdc, '--device', args.device, '--hap', args.hap, '--conditions', args.conditions,
                '--service-model', 'site-isolated', '--runs', '1', '--expected-title', '像素通过 - Ladybird',
                '--url', f'http://127.0.0.1:{server.server_port}/{page}?run={run_id}&webgl={args.webgl}', '--output-dir', output / 'launch'])
            remote = '/data/local/tmp/ohlb-render-' + run_id + '.jpeg'
            try:
                hdc('shell','snapshot_display','-f',remote)
                hdc('file','recv',remote, str(output/'display.jpeg'))
            finally:
                hdc('shell','rm','-f',remote)
        finally:
            try:
                hdc('fport', 'rm', port, port)
            finally:
                server.shutdown()
                thread.join()
    payload = json.loads((receipt / (run_id + '.json')).read_text())
    if payload['page'] != '/' + page or payload['runId'] != run_id:
        raise RuntimeError('回传记录与本轮页面不符')
    if launch.returncode:
        print(json.dumps(payload['result'], ensure_ascii=False), file=sys.stderr)
        raise RuntimeError('启动或窗口标题校验失败，详见 ' + str(output / 'launch'))
    return payload['result']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', default=shutil.which('chromium') or '/Applications/Chromium.app/Contents/MacOS/Chromium')
    parser.add_argument('--device')
    parser.add_argument('--webgl', choices=('on','off'), default='on')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--hap', type=Path)
    parser.add_argument('--conditions', type=Path)
    parser.add_argument('--output-dir', type=Path)
    args = parser.parse_args()
    options = [args.device, args.hap, args.conditions, args.output_dir]
    if any(options) and not all(options):
        parser.error('设备采集需要 --device、--hap、--conditions 和全新的 --output-dir')
    results = device(args) if args.device else host(args.browser, args.webgl)
    print(json.dumps(results, indent=2, ensure_ascii=False))
    expected = required if args.webgl == 'on' else required.difference({'实例化', '纹理采样'}).union({'普通包关闭WebGL'})
    return 0 if isinstance(results, dict) and results.keys() == expected and all(value is True for value in results.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
