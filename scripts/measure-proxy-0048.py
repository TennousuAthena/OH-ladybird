"""Serve two one-use HTTP receipts on a dedicated test interface."""

import argparse
import http.client
import ipaddress
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bind', default='127.0.0.1', type=ipaddress.IPv4Address)
    address = parser.parse_args().bind
    if not (address.is_loopback or any(address in ipaddress.ip_network(net) for net in
                                       ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))):
        parser.error('use a loopback or dedicated private IPv4 address')
    address = str(address)
    run = secrets.token_hex(12)
    marker = secrets.token_hex(24)
    paths = {f'/{run}/{phase}': phase for phase in ('proxy', 'direct')}
    lock = threading.Lock()
    seen = set()

    def emit(**fields):
        print(json.dumps(dict(run=run, **fields)), flush=True)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body=b'', content_type='text/plain; charset=utf-8'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get_all('Host') != [authority]:
                return self.reply(403)
            if self.server is proxy:
                path = self.path.removeprefix(base)
                if path not in paths or self.path != base + path:
                    return self.reply(403)
                emit(event='proxy', phase=paths[path])
                connection = http.client.HTTPConnection(address, origin.server_port, timeout=5)
                try:
                    connection.request('GET', path, headers={'X-0048-Hop': marker})
                    response = connection.getresponse()
                    self.reply(response.status, response.read(), response.getheader('Content-Type'))
                finally:
                    connection.close()
                return
            if self.path not in paths:
                return self.reply(404)
            phase = paths[self.path]
            route = 'proxy' if self.headers.get('X-0048-Hop') == marker else 'direct'
            with lock:
                if phase in seen:
                    emit(event='duplicate', phase=phase)
                    return self.reply(409)
                seen.add(phase)
                receipt = str(secrets.randbelow(9 * 10**15) + 10**15)
                emit(event='origin', phase=phase, route=route, receipt=receipt)
            body = f'<!doctype html><meta charset=utf-8><style>body{{padding:6vh 2vw;font:32px sans-serif}}strong{{font: bold 40px monospace}}</style><p>{phase} / {route}</p><strong>{receipt}</strong><p>{run}</p>'
            if phase == 'proxy':
                body += f'<p><a href="/{run}/direct">Open direct receipt</a></p>'
            self.reply(200, body.encode(), 'text/html; charset=utf-8')

    with ThreadingHTTPServer((address, 0), Handler) as origin, ThreadingHTTPServer((address, 0), Handler) as proxy:
        authority = f'{address}:{origin.server_port}'
        base = f'http://{authority}'
        emit(event='ready', proxy_endpoint=f'{address}:{proxy.server_port}',
             urls=[base + path for path in paths])
        threading.Thread(target=origin.serve_forever, daemon=True).start()
        try:
            proxy.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            origin.shutdown()


if __name__ == '__main__':
    main()
