import argparse
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import shlex
import signal
import subprocess
import time
import threading
import uuid
from pathlib import Path

from PIL import Image, ImageStat


TARGET = '127.0.0.1:15283'
BUNDLE = 'moe.kiwi.ladybird'
HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'
SCHEME = {'dark': (24, 112, 72), 'light': (184, 56, 56)}
EVENTS = [(112, 64, 176), (204, 112, 32), (40, 112, 188), (190, 48, 128), (104, 132, 32)]


def hdc(*args):
    result = subprocess.run([HDC, '-t', TARGET, *map(str, args)], capture_output=True, text=True, timeout=30, check=True)
    if '[Fail]' in result.stdout + result.stderr:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout.strip()


def shell(*args):
    return hdc('shell', shlex.join(list(map(str, args))))


def mode(receipt=None):
    shell('aa', 'start', '-a', 'com.huawei.hmos.settings.MainAbility', '-b', 'com.huawei.hmos.settings')
    remote = '/data/local/tmp/appearance-ui-' + uuid.uuid4().hex + '.json'
    def nodes(tree):
        yield tree['attributes']
        for child in tree['children']:
            yield from nodes(child)
    try:
        for attempt in range(10):
            time.sleep(.35)
            shell('uitest', 'dumpLayout', '-p', remote)
            items = list(nodes(json.loads(shell('cat', remote))))
            columns = [a for a in items if a.get('type') == 'Column' and 'dark_once' in a.get('text', '')]
            states = [a['text'].split(',')[0].lower() for a in columns if a.get('selected') == 'true']
            if len(states) == 1 and states[0] in SCHEME:
                if receipt:
                    receipt.write_text(json.dumps([{key: a.get(key) for key in ('text', 'selected', 'bounds')} for a in columns], indent=2))
                return states[0]
            entry = next((a for a in items if a.get('id') == 'display_settings.title'), None)
            if entry:
                left, top, right, bottom = map(int, re.findall('[0-9]+', entry['bounds']))
                shell('uitest', 'uiInput', 'click', (left+right)//2, (top+bottom)//2)
    finally:
        shell('rm', '-f', remote)
    raise RuntimeError('系统显示与亮度页没有可读的当前选择')


def set_mode(value):
    reply = shell('testhelper', 'set-viewmode', value)
    if 'success' not in reply.lower() and 'already' not in reply.lower():
        raise RuntimeError('系统未接受显示模式 ' + reply)


def identify():
    commands = subprocess.check_output(['ps', '-axo', 'command='], text=True).splitlines()
    emulators = [line.strip().split() for line in commands if '/tools/emulator/Emulator -start ' in line and line.lstrip().startswith('/Applications/')]
    if len(emulators) != 1 or '-hdcPort' not in emulators[0] or emulators[0][emulators[0].index('-hdcPort')+1] != '15283' or emulators[0][emulators[0].index('-start')+1] != 'Ladybird_Tablet_26':
        raise RuntimeError('请先协调模拟器任务，并仅启动 Ladybird_Tablet_26 / 15283')
    model = shell('param', 'get', 'const.product.model')
    kind = shell('param', 'get', 'const.product.devicetype')
    if (model.lower(), kind.lower()) != ('emulator', 'tablet'):
        raise RuntimeError(f'目标身份不符 {model} / {kind}')


def browser_window():
    pid = shell('pidof', BUNDLE)
    dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
    focus = re.search(r'^Focus window: ([0-9]+)', dump, re.M)
    for line in dump.splitlines():
        fields = line.split()
        if line.startswith('ladybird') and focus and fields[2:4] == [pid, focus[1]]:
            start = fields.index('[') + 1
            bar = next(row for row in dump.splitlines() if row.startswith('SCBStatusBar') and int(row.split()[7]) >= 0)
            bar_rect = list(map(int, bar.split('[')[1].split(']')[0].split()))
            return pid, focus[1], list(map(int, fields[start:start + 4])), bar_rect[1] + bar_rect[3]
    raise RuntimeError('浏览器未聚焦')


def nearest(pixel, palette):
    for key, color in palette.items():
        if max(abs(a-b) for a, b in zip(pixel, color)) <= 12:
            return key
    return None


def capture(directory, label):
    pid, window, rect, status_bottom = browser_window()
    x, y, width, height = rect
    file = directory / (label + '.jpeg')
    remote = '/data/local/tmp/appearance-' + uuid.uuid4().hex + '.jpeg'
    try:
        shell('snapshot_display', '-f', remote)
        hdc('file', 'recv', remote, file)
    finally:
        shell('rm', '-f', remote)
    with Image.open(file) as source:
        image = source.convert('RGB')
        def median(left, top, right, bottom):
            return ImageStat.Stat(image.crop((left, top, right, bottom))).median
        def marker(fraction):
            cx, cy = x + int(fraction * width), y + height // 2
            return median(cx-5, cy-5, cx+5, cy+5)
        scheme = nearest(marker(.25), SCHEME)
        events = nearest(marker(.75), dict(enumerate(EVENTS)))
        # API 26 tablet at DPR 2: sample inside the Qt address field, below the tab strip.
        top = max(y, status_bottom)
        roi = [x + width//3, top + 112, x + width*2//3, top + 130]
        tab_roi = [x + width//3, top + 32, x + width*2//3, top + 48]
        tab = median(*tab_roi)
        toolbar = median(*roi)
    return dict(pid=pid, window=window, rect=rect, matchMedia=scheme, changeCount=events,
                toolbarROI=roi, toolbarRGB=toolbar, tabStripROI=tab_roi, tabStripRGB=tab, screenshot=file.name)


@contextmanager
def serve(events):
    token = '/' + uuid.uuid4().hex
    page = Path(__file__).with_name('page.html').read_bytes()
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != token:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(page)

        def do_POST(self):
            length = int(self.headers.get('Content-Length', 0))
            if self.path != token + '/event' or not 0 < length <= 512:
                return self.send_error(400)
            events.append(json.loads(self.rfile.read(length)))
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        port = f'tcp:{server.server_port}'
        if port in hdc('fport', 'ls').split():
            raise RuntimeError('临时端口已有映射')
        hdc('rport', port, port)
        try:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            yield f'http://127.0.0.1:{server.server_port}' + token
        finally:
            server.shutdown()
            hdc('fport', 'rm', port, port)


def main(directory):
    directory.mkdir(parents=True, exist_ok=False)
    identify()
    initial = mode(directory / 'settings-original.json')
    report = {'target': TARGET, 'original': initial, 'stages': {}}
    def save():
        (directory / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    save()
    def interrupt(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupt)
    report['events'] = []
    with serve(report['events']) as url:
        return measure(directory, report, save, initial, url)


def measure(directory, report, save, initial, url):
    try:
        shell('aa', 'force-stop', BUNDLE)
        run_id = uuid.uuid4().hex
        shell('aa', 'start', '-a', 'QAbility', '-b', BUNDLE, '-m', 'entry', '--ps', 'io.qt.appArgsJson',
              json.dumps(['--diagnostic-run-id=' + run_id, '--diagnostic-snapshots', url]))
        for attempt in range(15):
            time.sleep(1)
            try:
                first = capture(directory, 'original')
            except RuntimeError:
                continue
            if first['matchMedia'] and first['changeCount'] == 0:
                break
            if attempt == 5 and report['events']:
                shell('uitest', 'uiInput', 'keyEvent', 2072, 2049)
        else:
            raise RuntimeError('页面未显示初始 matchMedia 标记')
        report['stages']['original'] = first
        first['system'] = initial
        save()
        for attempt in range(15):
            loader = directory / 'qt-loader.json'
            hdc('file', 'recv', '-b', BUNDLE, '/data/storage/el2/base/files/browser-loader-report.json', loader)
            snapshot = json.loads(loader.read_bytes())
            if snapshot.get('diagnosticRunId') == run_id and str(snapshot.get('pid')) == first['pid']:
                windows = [w for w in snapshot.get('windows', []) if w['class'] == 'Ladybird::BrowserWindow' and w['webContentViews'] > 0]
                if windows and windows[0]['devicePixelRatio'] == 2:
                    report['qtWindow'] = windows[0]
                    break
            time.sleep(.5)
        else:
            raise RuntimeError('缺少本次启动的 Qt 主窗口及 DPR 2 回执')
        for name, expected in [('opposite', 'light' if initial == 'dark' else 'dark'), ('restored', initial)]:
            set_mode(expected)
            for attempt in range(20):
                if report['events'] and report['events'][-1]['dark'] == (expected == 'dark'):
                    break
                time.sleep(.25)
            time.sleep(1)
            report['stages'][name] = capture(directory, name)
            report['stages'][name]['system'] = mode(directory / ('settings-' + name + '.json'))
            save()
            if report['stages'][name]['system'] != expected:
                raise RuntimeError('系统设置页回读与请求不一致')
            if name == 'opposite':
                shell('aa', 'start', '-a', 'QAbility', '-b', BUNDLE)
                time.sleep(1)
    finally:
        try:
            current = mode()
        except Exception:
            current = None
        if current != initial:
            set_mode(initial)
        report['restoredReadback'] = mode(directory / 'settings-final.json')
        save()
        if report['restoredReadback'] != initial:
            raise RuntimeError('系统外观未恢复原值')
    rows = list(report['stages'].values())
    report['sameWindow'] = len({(row['pid'], row['window']) for row in rows}) == 1
    events = report['events']
    report['pagePassed'] = (all(row['matchMedia'] == row['system'] and row['changeCount'] == index for index, row in enumerate(rows))
                            and [event['count'] for event in events] == [0, 1, 2]
                            and [event['dark'] for event in events] == [row['system'] == 'dark' for row in rows]
                            and len({event['documentId'] for event in events}) == 1)
    report['toolbarPassed'] = all((max(row['toolbarRGB']) < 100 if row['system'] == 'dark' else min(row['toolbarRGB']) > 160) for row in rows)
    save()
    return int(not all(report[key] for key in ('sameWindow', 'pagePassed', 'toolbarPassed')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    raise SystemExit(main(parser.parse_args().output))
