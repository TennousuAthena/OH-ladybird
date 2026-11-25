"""Serve only verified benchmark assets and capture same-origin Navigation Timing."""
import argparse
import hashlib
import json
import mimetypes
import os
import re
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PAGES = ('python', 'go', 'lua')
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def load_assets():
    assets = {}
    for line in (ROOT / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ', 1)
        data = (ROOT / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'checksum mismatch: {name}')
        if name.endswith(('.html', '.css', '.js')):
            assets['/' + Path(name).name] = data
    return assets


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        release = re.fullmatch('/return/([a-f0-9]{32})', path)
        if release:
            self.send_response(200)
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            self.wfile.write(b'return' if (self.server.results/('return-'+release[1])).is_file() else b'wait')
            return
        data = self.server.assets.get(path)
        if data is None:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mimetypes.guess_type(path)[0] + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy', POLICY)
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path != '/result':
            return self.send_error(404)
        if self.headers.get('Origin') != self.server.origin:
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 8192:
                return self.send_error(413)
            record = json.loads(self.rfile.read(size))
            browser, pair, page = (record[key] for key in ('browser', 'pair', 'page'))
            if (browser not in ('ladybird', 'system', 'local-test') or page not in PAGES
                    or not isinstance(pair, str) or not re.fullmatch(r'[1-9][0-9]{0,5}', pair)):
                return self.send_error(400)
            payload = json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False)
        except (ValueError, TypeError, KeyError):
            return self.send_error(400)
        destination = self.server.results / f'{page}-{pair}-{browser}.json'
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, mode='w', encoding='utf-8') as stream:
                stream.write(payload + '\n')
                stream.flush()
                os.link(stream.name, destination)
        except FileExistsError:
            return self.send_error(409)
        self.send_response(201)
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--results', type=Path, required=True, help='new directory')
    args = parser.parse_args()
    assets = load_assets()
    with HTTPServer(('127.0.0.1', args.port), Handler) as server:
        args.results.mkdir(parents=True, exist_ok=False)
        server.results = args.results
        server.assets = assets
        server.origin = f'http://127.0.0.1:{server.server_port}'
        print(server.origin, flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
