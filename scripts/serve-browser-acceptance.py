#!/usr/bin/env python3
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class IsolatedPageHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        self.send_header('Cross-Origin-Embedder-Policy', 'require-corp')
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()


def main():
    parser = argparse.ArgumentParser(description='通过本机回环地址提供鸿蒙浏览器验收页面')
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18785)
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error('测试资源目录不存在')
    handler = partial(IsolatedPageHandler, directory=args.directory.resolve())
    with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
