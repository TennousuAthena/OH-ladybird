#!/usr/bin/env python3
import argparse
import json
import shlex
import subprocess
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread


class Pages(BaseHTTPRequestHandler):
    def do_GET(self):
        pages = {'/1': ('Atlas', 'AMBER ORCHARD'), '/2': ('Cedar', 'GREEN MEADOW'), '/': ('Birch', 'VIOLET FOREST'), '/3': ('Maple', 'SILVER MAPLE')}
        if self.path not in pages:
            self.send_error(404)
            return
        title, text = pages[self.path]
        links = '<a style="margin:10vw;font:36px sans-serif" target="_blank" href="/2">Open Cedar</a>'
        if self.path == '/':
            links += '<a style="font:36px sans-serif" href="/3">Visit Maple</a>'
        body = f'<!doctype html><title>{title}</title><h1 style="margin:15vh 10vw;font:48px sans-serif">{text}</h1>{links}'.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    parser = argparse.ArgumentParser(description='用地址栏导航并交替点击两个标签，按可见正文验证画面')
    parser.add_argument('--device', required=True)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--ocr', type=Path, default=Path('build/read-device-screenshot'))
    parser.add_argument('--new-tab', action='store_true', help='额外验证 Ctrl+T 创建的标签可导航，原标签正文仍可返回')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    token = uuid.uuid4().hex

    def hdc(*command):
        reply = subprocess.run([args.hdc, '-t', args.device, *map(str, command)], capture_output=True, text=True, timeout=30, check=True)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout

    def shell(*command):
        return hdc('shell', shlex.join(list(map(str, command))))

    def capture(label, expected):
        remote = '/data/local/tmp/ohlb-tabs-' + token + '.jpeg'
        image = out / (label + '.jpeg')
        for attempt in range(8):
            time.sleep(1)
            try:
                shell('snapshot_display', '-f', remote)
                hdc('file', 'recv', remote, image)
            finally:
                shell('rm', '-f', remote)
            regions = json.loads(subprocess.check_output([args.ocr, image]))['regions']
            image.with_suffix('.json').write_text(json.dumps(regions, ensure_ascii=False, indent=2))
            if any(expected in region['text'].upper() for region in regions):
                return regions
        raise RuntimeError(f'{label} 没有显示正文 {expected}')

    def click_tab(regions, title):
        matches = [region for region in regions if title in region['text']]
        if len(matches) != 1:
            raise RuntimeError(f'无法唯一定位标签 {title}')
        left, top, right, bottom = matches[0]['bounds']
        shell('uitest', 'uiInput', 'click', (left+right)//2, (top+bottom)//2)

    def enter_address(address, label='typed-address'):
        keycodes = {'.': 2044, ':': 2062, '/': 2064}
        shell('uitest', 'uiInput', 'keyEvent', 2072, 2017)
        for char in address:
            code = 2000 + int(char) if char.isdecimal() else keycodes[char]
            keys = ['-d',2047,'-d',code,'-u',code,'-u',2047] if char == ':' else ['-d',code,'-u',code]
            shell('uinput', '-K', *keys)
        capture(label, address)
        shell('uitest', 'uiInput', 'keyEvent', 2054)

    with ThreadingHTTPServer(('127.0.0.1', 0), Pages) as server:
        port = f'tcp:{server.server_port}'
        if port in hdc('fport', 'ls').split():
            raise RuntimeError('端口已有转发')
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        hdc('rport', port, port)
        try:
            bundle = 'moe.kiwi.ladybird'
            shell('aa', 'force-stop', bundle)
            host = f'127.0.0.1:{server.server_port}'
            argv = ['--diagnostic-run-id='+token, 'http://'+host+'/1']
            shell('aa', 'start', '-b', bundle, '-a', 'QAbility', '-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps(argv))
            regions = capture('initial', 'AMBER ORCHARD')
            if any('Ladybird quit unexpectedly' in row['text'] for row in regions):
                click_tab(regions, 'Not now')
            click_tab(regions, 'Cedar')
            regions = capture('second-open', 'GREEN MEADOW')
            click_tab(regions, host)
            enter_address(host)
            regions = capture('address', 'VIOLET FOREST')
            click_tab(regions, 'Atlas')
            regions = capture('first-tab', 'AMBER ORCHARD')
            click_tab(regions, 'Birch')
            capture('second-tab', 'VIOLET FOREST')
            result = {'addressNavigation': True, 'switchToFirst': True, 'switchBack': True}
            if args.new_tab:
                shell('uitest', 'uiInput', 'keyEvent', 2072, 2036)
                enter_address(host, 'new-tab-address')
                regions = capture('new-tab-loaded', 'VIOLET FOREST')
                click_tab(regions, 'Visit Maple')
                regions = capture('new-tab', 'SILVER MAPLE')
                click_tab(regions, 'Birch')
                capture('original-tab', 'VIOLET FOREST')
                result['newTabShortcut'] = True
            (out/'summary.json').write_text(json.dumps(result))
        finally:
            hdc('fport', 'rm', port, port)
            server.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
