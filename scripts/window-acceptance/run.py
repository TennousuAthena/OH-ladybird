#!/usr/bin/env python3
import argparse
import json
import runpy
import shutil
import subprocess
import tempfile
import time
import uuid
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode

import device
import host

HERE = Path(__file__).resolve().parent
SDK = Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony')


def web_lock_checks(pages):
    sequence = [pages[key] for key in ('ready', 'playing', 'returned', 'paused')]
    return dict(sentinels=[page['held'] for page in sequence] == [False, True, True, False],
                releases=[page['releases'] for page in sequence] == [0, 0, 1, 2],
                pageErrors=all(not page['error'] for page in sequence))


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--device', help='明确选择的 HDC 目标')
    mode.add_argument('--host', help='隔离 Chromium 可执行文件')
    parser.add_argument('--hdc', default=str(SDK / 'toolchains/hdc'))
    parser.add_argument('--native', type=Path, default=SDK / 'native')
    parser.add_argument('--output', type=Path, required=True, help='本轮新目录')
    parser.add_argument('--web-lock', action='store_true', help='在无媒体页面申请、隐藏、重新申请并释放亮屏锁')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {'mode': 'device' if args.device else 'host', 'pages': {}, 'passed': False}
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        root = temp / 'site'
        root.mkdir()
        shutil.copy(HERE / ('web-lock.html' if args.web_lock else 'page.html'), root / 'page.html')
        if args.web_lock:
            shutil.copy(HERE / 'lifecycle.js', root)
        keys = {name:uuid.uuid4().hex for name in ('ready', 'playing', 'returned', 'paused')}

        def receipt(stage):
            path = args.output / (keys[stage] + '.json')
            deadline = time.monotonic() + 20
            while not path.exists():
                if time.monotonic() > deadline:
                    raise TimeoutError('缺少页面回执 ' + stage)
                time.sleep(.1)
            page = json.loads(path.read_text())
            report['pages'][stage] = page
            if page['stage'] != stage or page['runId'] != keys[stage]:
                raise ValueError('阶段回执不匹配')

        def stop():
            pending = root / 'stop.tmp'
            pending.write_text('{"stop":true}')
            pending.replace(root / 'control.json')

        try:
            if not args.web_lock:
                subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x120:rate=12',
                                '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono', '-t', '4', '-c:v', 'libvpx',
                                '-c:a', 'libopus', str(root / 'sample.webm')], check=True)
            (root / 'control.json').write_text('{"stop":false}')
            handler = runpy.run_path(str(HERE.parent / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
            with ThreadingHTTPServer(('127.0.0.1', 0), partial(handler, directory=root, results_dir=args.output)) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                port = server.server_port
                try:
                    (device if args.device else host).run(args, f'http://127.0.0.1:{port}/page.html?' + urlencode(keys),
                                                         port, temp, report, receipt, stop)
                finally:
                    server.shutdown()
                    thread.join()
            ready, playing, returned, paused = (report['pages'][stage] for stage in keys)
            checks = dict(secure=all(page['secure'] is True for page in report['pages'].values()),
                          sameDocument=all(page['documentId'] == ready['documentId'] for page in report['pages'].values()),
                          visibility=ready['visibility'] == playing['visibility'] == ['visible'] and
                          returned['visibility'] == paused['visibility'] == ['visible', 'hidden', 'visible'])
            if args.web_lock:
                checks.update(web_lock_checks(report['pages']))
            else:
                checks.update(playback=ready['paused'] and playing['width'] > 0 and playing['time'] >= .15 and
                              not playing['paused'] and not playing['error'] and paused['paused'],
                              microphone=ready['permission'] == 'denied',
                              webGamepads=all(page['gamepads'] == 0 for page in report['pages'].values()))
            if args.device:
                checks.update(windowLocks=all(report[stage]['passed'] for stage in
                                              ('baseline', 'acquired', 'background', 'resumed', 'released')),
                              nativeGamepads=report['nativeGamepads'] == 0,
                              microphoneUndeclared='ohos.permission.MICROPHONE' not in report['requestedPermissions'])
            report.update(checks=checks, passed=all(checks.values()))
        except Exception as error:
            report['error'] = str(error)
        finally:
            (args.output / 'summary.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
    print(args.output / 'summary.json')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
