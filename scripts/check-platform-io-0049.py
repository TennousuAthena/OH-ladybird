#!/usr/bin/env python3
"""Serve a run-specific fixture and check an explicitly selected disposable emulator."""
import argparse
import hashlib
import json
import secrets
import shlex
import subprocess
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

PAGE = Path(__file__).resolve().parents[1] / 'probes/browser/platform-io-0049.html'
BUNDLE = 'moe.kiwi.ladybird'
ALLOWED = {
    'paste': {'match', 'mismatch'}, 'selected': {'match', 'mismatch'}, 'cancel': {'cancel'},
    'location': {'denied', 'unavailable', 'timeout', 'unexpected-grant', 'unknown'},
    'microphoneState': {'denied', 'prompt', 'granted', 'unavailable'},
    'microphone': {'NotAllowedError', 'NotFoundError', 'NotReadableError', 'NotSupportedError', 'unavailable', 'unexpected-grant'},
    'camera': {'NotAllowedError', 'NotFoundError', 'NotReadableError', 'NotSupportedError', 'unavailable', 'unexpected-grant'},
    'notification': {before + '-' + after for before in ('default', 'denied', 'granted') for after in ('default', 'denied', 'granted')} | {'unavailable'},
}


class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == self.server.prefix:
            data, mime = PAGE.read_bytes(), 'text/html; charset=utf-8'
            if getattr(self.server, 'automated', False):
                controls = PAGE.with_name('platform-io-collect.js').read_bytes()
                data = data.replace(b'</html>', b'<script>' + controls + b'</script></html>')
        elif self.path == self.server.prefix + self.server.filename:
            data, mime = self.server.payload, 'application/octet-stream'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        if mime == 'application/octet-stream':
            self.send_header('Content-Disposition', f'attachment; filename="{self.server.filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != self.server.prefix + 'result' or self.headers.get('Origin') != self.server.origin:
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size < 2048:
                return self.send_error(413)
            values = json.loads(self.rfile.read(size))
            if not isinstance(values, dict) or any(key not in ALLOWED or value not in ALLOWED[key] for key, value in values.items()):
                return self.send_error(400)
        except (TypeError, ValueError):
            return self.send_error(400)
        self.server.values = values
        self.send_response(204)
        self.end_headers()
        self.server.finished.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--device', help='explicit HAD-W32 target for --collect, or disposable emulator for --isolated')
    target.add_argument('--host-only', action='store_true', help='serve the fixture without HDC')
    parser.add_argument('--isolated', action='store_true', help='device is disposable, with clipboard sync off and no personal data')
    parser.add_argument('--collect', action='store_true', help='自动验收下载、文件选择及权限，无剪贴板交互')
    parser.add_argument('--ocr', type=Path, default=PAGE.parents[2] / 'build/read-device-screenshot')
    parser.add_argument('--picker-directory', default='/storage/Users/currentUser/Download', help='系统文件选择器中的下载目录')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--output', type=Path, required=True, help='new result file')
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args()
    if args.device and not (args.isolated or args.collect):
        parser.error('device mode requires --isolated')
    if args.timeout <= 0:
        parser.error('--timeout must be positive')

    def raw_hdc(*command):
        return subprocess.run([args.hdc, '-t', args.device, *command], capture_output=True, text=True, timeout=30)

    def hdc(*command):
        reply = raw_hdc(*command)
        reply.check_returncode()
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError('HDC failed: ' + command[0])
        return reply.stdout

    token = secrets.token_hex(12)
    with args.output.open('x', encoding='utf-8') as output, ThreadingHTTPServer(('127.0.0.1', 0), Fixture) as server:
        server.prefix = f'/{token}/'
        server.automated = args.collect
        server.origin = f'http://127.0.0.1:{server.server_port}'
        server.filename = f'ladybird-{token}.txt'
        server.payload = f'Ladybird-{token}\n'.encode()
        server.finished = Event()
        server.values = {}
        url = server.origin + server.prefix
        port = f'tcp:{server.server_port}'
        forwarded = False
        report = {'run': token, 'mode': 'device' if args.device else 'host-only', 'sha256': hashlib.sha256(server.payload).hexdigest(), 'downloads': {}}
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if args.device:
                if args.collect and hdc('shell', 'param get const.product.model').strip() != 'HAD-W32':
                    raise RuntimeError('自动采集仅支持 HAD-W32')
                dump = hdc('shell', 'bm', 'dump', '-n', BUNDLE)
                bundle = json.loads(dump[dump.index('{'):])
                requested = bundle['reqPermissions']
                if not isinstance(requested, list):
                    raise RuntimeError('missing bundle permission list')
                sensors = {'ohos.permission.' + name for name in ('MICROPHONE', 'CAMERA', 'LOCATION', 'APPROXIMATELY_LOCATION')}
                if sensors.intersection(requested):
                    raise RuntimeError('this denial fixture requires a package without sensor permissions')
                report['undeclaredPermissions'] = sorted(sensors)
                report['bundleVersionCode'] = bundle.get('versionCode')
                if port in hdc('fport', 'ls').split():
                    raise RuntimeError('selected port already has a forwarding rule')
                hdc('rport', port, port)
                forwarded = True
                command = ['aa', 'start', '-a', 'QAbility', '-b', BUNDLE, '-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([url])]
                hdc('shell', shlex.join(command))
            print(url, flush=True)
            if args.device and args.collect:
                from platform_io_collect import collect
                collect(server, hdc, raw_hdc, args.ocr, args.picker_directory, report, args.timeout)
            if not server.finished.wait(args.timeout):
                raise TimeoutError('no final page receipt')
            if args.device:
                with tempfile.TemporaryDirectory() as directory:
                    for suffix in ('', ' (1)'):
                        filename = f'ladybird-{token}{suffix}.txt'
                        path = Path(directory) / filename
                        remote = '/data/storage/el2/base/files/Downloads/' + filename
                        deadline = time.monotonic() + 10
                        while True:
                            try:
                                hdc('file', 'recv', '-b', BUNDLE, remote, str(path))
                                downloaded = path.read_bytes()
                                report.setdefault('downloadSha256', {})[filename] = hashlib.sha256(downloaded).hexdigest()
                                if downloaded == server.payload:
                                    report['downloads'][filename] = 'match'
                                    break
                            except (RuntimeError, OSError, subprocess.SubprocessError):
                                pass
                            if time.monotonic() >= deadline:
                                report['downloads'][filename] = 'missing-or-mismatch'
                                break
                            time.sleep(.25)
        except BaseException as error:
            report['error'] = str(error) or type(error).__name__
            raise
        finally:
            try:
                if forwarded:
                    hdc('fport', 'rm', port, port)
            except Exception as error:
                report['cleanupError'] = str(error)
                raise
            finally:
                server.shutdown()
                thread.join()
                values = report['page'] = server.values
                report['profile'] = 'files-and-permissions' if args.collect else 'clipboard-files-and-permissions'
                report['passed'] = ('error' not in report and 'cleanupError' not in report and server.finished.is_set()
                    and (args.collect or values.get('paste') == 'match') and values.get('selected') == 'match'
                    and values.get('cancel') == 'cancel' and values.get('location') == 'denied'
                    and values.get('microphoneState') == 'denied' and values.get('microphone') in ('NotAllowedError', 'NotFoundError')
                    and values.get('camera') in ('NotSupportedError', 'NotAllowedError')
                    and values.get('notification') == 'default-denied'
                    and all(value == 'match' for value in report['downloads'].values()))
                json.dump(report, output, ensure_ascii=False, indent=2)
                output.write('\n')
        return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
