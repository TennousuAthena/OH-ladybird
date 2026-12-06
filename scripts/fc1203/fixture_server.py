#!/usr/bin/env python3
"""Local fixture server for the files/clipboard acceptance run.

Serves the interactive fixture page, downloadable sample payloads, and a
report endpoint the page POSTs incremental results to. State lands in a JSON
file the driver can poll while the page is being exercised on the device.
"""

import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread

PAGE = Path(__file__).resolve().parents[2] / 'probes/browser/files-clipboard-1203.html'


class FixtureState:
    def __init__(self, directory):
        self.token = secrets.token_hex(8)
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.report_file = self.directory / f'page-reports-{self.token}.json'
        self.filename = f'ladybird-fc-{self.token}.txt'
        self.marker = f'Ladybird-FC-{self.token}'
        self.payload = (self.marker + '\n').encode()
        self.values = {}
        self.finished = Event()
        self.finish_values = {}
        self._commands = []
        self._lock = Lock()

    def record(self, key, value):
        with self._lock:
            self.values[key] = value
            stamps = getattr(self, 'stamps', None)
            if stamps is None:
                stamps = self.stamps = {}
            stamps[key] = time.time()
            data = {'token': self.token, 'values': dict(self.values),
                    'stamps': dict(stamps), 'updatedAt': time.time()}
            # Atomic replace: the harness reads this file from its own thread
            # while handler threads keep writing, and a torn read used to make
            # the paste poll believe nothing ever arrived.
            tmp = self.report_file.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n')
            tmp.replace(self.report_file)

    def snapshot(self):
        with self._lock:
            return {
                'token': self.token,
                'values': dict(self.values),
                'stamps': dict(getattr(self, 'stamps', {}) or {}),
                'updatedAt': time.time(),
            }

    def push_command(self, code):
        self._commands.append(code)

    def pop_command(self):
        if self._commands:
            return self._commands.pop(0)
        return ''


class FixtureHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        prefix = self.server.prefix
        if self.path == prefix:
            data, mime = PAGE.read_bytes(), 'text/html; charset=utf-8'
        elif self.path == prefix + 'file/' + self.server.state.filename:
            data, mime = self.server.state.payload, 'application/octet-stream'
        elif self.path == prefix + 'state':
            data, mime = json.dumps(self.server.state.values).encode(), 'application/json'
        elif self.path == prefix + 'cmd':
            data, mime = self.server.state.pop_command().encode(), 'text/plain; charset=utf-8'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(data)))
        if mime == 'application/octet-stream':
            self.send_header('Content-Disposition', f'attachment; filename="{self.server.state.filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        prefix = self.server.prefix
        if self.headers.get('Origin') != self.server.origin:
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', 0))
            if not 0 < size < 8192:
                return self.send_error(413)
            body = json.loads(self.rfile.read(size))
        except (TypeError, ValueError):
            return self.send_error(400)
        if self.path == prefix + 'report':
            if not isinstance(body, dict) or set(body) != {'key', 'value'}:
                return self.send_error(400)
            self.server.state.record(str(body['key']), body['value'])
            self.send_response(204)
            self.end_headers()
            return
        if self.path == prefix + 'finish':
            if isinstance(body, dict):
                self.server.state.finish_values = body
                for key, value in body.items():
                    self.server.state.record(str(key), value)
            self.server.state.finished.set()
            self.send_response(204)
            self.end_headers()
            return
        self.send_error(404)


class FixtureServer:
    def __init__(self, directory):
        self.state = FixtureState(directory)
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), FixtureHandler)
        self.httpd.state = self.state
        self.httpd.prefix = f'/{self.state.token}/'
        self.httpd.origin = f'http://127.0.0.1:{self.httpd.server_port}'
        self.thread = Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def port(self):
        return self.httpd.server_port

    @property
    def url(self):
        return self.httpd.origin + self.httpd.prefix

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.thread.join(timeout=10)

    def reports(self):
        try:
            return json.loads(self.state.report_file.read_text())
        except (OSError, ValueError):
            # Fall back to the in-memory authoritative state rather than an
            # empty dict: the harness shares the process, so a transient file
            # hiccup must never erase events that already arrived.
            return self.state.snapshot()

    def wait_value(self, key, timeout=20):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            values = self.reports().get('values', {})
            if key in values:
                return values[key]
            time.sleep(0.3)
        return None


if __name__ == '__main__':
    import sys
    server = FixtureServer(sys.argv[1] if len(sys.argv) > 1 else '/tmp/fc1203-fixture').start()
    print(server.url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()
