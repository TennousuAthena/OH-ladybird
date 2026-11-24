#!/usr/bin/env python3
import argparse
import json
import os
import re
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class IsolatedPageHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, results_dir=None, **kwargs):
        self.results_dir = results_dir
        super().__init__(*args, **kwargs)

    def do_POST(self):
        match = re.fullmatch(r'/results/([a-f0-9]{32})', self.path)
        if self.results_dir is None or not match:
            return self.send_error(404)
        port = self.server.server_port
        if self.headers.get('Origin') not in (f'http://127.0.0.1:{port}', f'http://localhost:{port}'):
            return self.send_error(403)
        if self.headers.get_content_type() != 'application/json':
            return self.send_error(415)
        try:
            length = int(self.headers.get('Content-Length', ''))
            if not 0 < length <= 1024 * 1024:
                return self.send_error(413)
            payload = self.rfile.read(length)
            result = json.loads(payload)
            if not isinstance(result, dict) or result.get('runId') != match[1]:
                return self.send_error(400)
        except (ValueError, UnicodeError):
            return self.send_error(400)
        with tempfile.NamedTemporaryFile(dir=self.results_dir) as temporary:
            temporary.write(payload)
            temporary.flush()
            try:
                os.link(temporary.name, self.results_dir / (match[1] + '.json'))
            except FileExistsError:
                return self.send_error(409)
        self.send_response(201)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def end_headers(self):
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description='通过本机回环地址提供鸿蒙浏览器验收页面')
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18785)
    parser.add_argument('--results-dir', type=Path, help='按本轮 ID 保存同源测试页回传的 JSON')
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error('测试资源目录不存在')
    if args.results_dir:
        args.results_dir.mkdir(mode=0o700, exist_ok=True, parents=True)
        if args.results_dir.resolve().is_relative_to(args.directory.resolve()):
            parser.error('证据目录需放在静态资源目录之外')
    handler = partial(IsolatedPageHandler, directory=args.directory.resolve(), results_dir=args.results_dir)
    with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
