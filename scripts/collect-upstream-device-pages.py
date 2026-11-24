#!/usr/bin/env python3
import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description='采集上游专项与 PDF 真机回归。先安装指定 HAP 并完成设备保活回读。')
    parser.add_argument('--hdc', type=Path, default=Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'))
    parser.add_argument('--device', required=True)
    parser.add_argument('--hap', type=Path, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--conditions', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--expect-webgl', action='store_true')
    parser.add_argument('--ocr', type=Path, default=Path('build/read-device-screenshot'), help='由 swiftc scripts/read-device-screenshot.swift 编译的 macOS Vision 工具')
    parser.add_argument('--port', type=int, default=18859)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    pages = output / 'pages'
    pages.mkdir()
    for name in ('pdf-viewer-check.html', 'upstream-regression.html', 'submit-acceptance.js'):
        shutil.copyfile(root / 'probes/browser' / name, pages / name)
    shutil.copyfile(args.source / 'Tests/LibWeb/Layout/input/pdf-viewer.pdf', pages / 'pdf-viewer.pdf')

    def hdc(*command):
        result = subprocess.run([str(args.hdc), '-t', args.device, *command], capture_output=True, text=True, timeout=30, check=True)
        if '[Fail]' in result.stdout or '[Fail]' in result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout

    port = f'tcp:{args.port}'
    if port in hdc('fport', 'ls').split():
        raise RuntimeError(f'{port} 已有转发')
    base = f'http://127.0.0.1:{args.port}'
    rows = {}
    with (output / 'http.log').open('w') as log:
        server = subprocess.Popen([sys.executable, str(root / 'scripts/serve-browser-acceptance.py'), '--directory', str(pages),
                                   '--results-dir', str(output / 'results'), '--port', str(args.port)], stdout=log, stderr=log)
        forwarding = False
        try:
            for attempt in range(30):
                if server.poll() is not None:
                    raise RuntimeError('本地验收服务启动失败')
                try:
                    with urllib.request.urlopen(base + '/pdf-viewer.pdf', timeout=1) as response:
                        if response.read() == (pages / 'pdf-viewer.pdf').read_bytes():
                            break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('PDF 样本与本地服务响应不一致')
            hdc('rport', port, port)
            forwarding = True
            for page, title in [('upstream-regression', '上游专项 5/5' if args.expect_webgl else '上游专项 3/5'), ('pdf-viewer-check', 'PDF 样本已打开')]:
                run_id = uuid.uuid4().hex
                directory = output / page
                launch = subprocess.run([sys.executable, str(root / 'scripts/collect-browser-startup.py'), '--hdc', str(args.hdc),
                                         '--device', args.device, '--hap', str(args.hap), '--service-model', 'site-isolated',
                                         '--expected-title', title + ' - Ladybird', '--url', f'{base}/{page}.html?run={run_id}',
                                         '--conditions', str(args.conditions), '--runs', '1', '--output-dir', str(directory)])
                report = output / 'results' / (run_id + '.json')
                deadline = time.monotonic() + 35
                while not report.exists() and time.monotonic() < deadline:
                    time.sleep(.25)
                result = json.loads(report.read_text())['result'] if report.exists() else None
                if page == 'pdf-viewer-check':
                    screen = directory / 'viewer-screen'
                    visual = subprocess.run([sys.executable, str(root / 'scripts/collect-pdf-screen.py'), '--hdc', str(args.hdc),
                                             '--device', args.device, '--ocr', str(args.ocr), '--output-dir', str(screen), '--auto-zoom'])
                    passed = isinstance(result, dict) and result.get('frameLoaded') is True and visual.returncode == 0
                else:
                    required = {'0005-js', '0009-wasm', '0027-canvas', '0028-webgl', '0028-webgl2'}
                    passed = isinstance(result, list) and len(result) == len(required) and {item['name'] for item in result} == required and all(
                        (item['pass'] is True if args.expect_webgl or not item['name'].startswith('0028-') else
                         item['pass'] is False and item['detail'] == 'Error: ' + item['name'][5:] + ' 上下文') for item in result)
                remote = f'/data/local/tmp/ohlb-{run_id}.jpeg'
                try:
                    hdc('shell', 'snapshot_display', '-f', remote)
                    hdc('file', 'recv', remote, str(directory / 'display.jpeg'))
                finally:
                    hdc('shell', 'rm', '-f', remote)
                rows[page] = dict(runId=run_id, launchExit=launch.returncode, result=result, passed=passed and launch.returncode == 0)
                (output / 'summary.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False) + '\n')
        finally:
            try:
                if forwarding:
                    hdc('fport', 'rm', port, port)
            finally:
                server.terminate()
                server.wait(timeout=10)
    return 0 if all(row['passed'] for row in rows.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
