#!/usr/bin/env python3
import argparse
import json
import re
import subprocess
import time
import uuid
from pathlib import Path
from PIL import Image


def main():
    parser = argparse.ArgumentParser(description='从可见 PDF 页面确认页数、正文和放大按钮的实际效果')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--device', required=True)
    parser.add_argument('--ocr', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--zoom', type=int, nargs=2, metavar=('X', 'Y'), help='本次截图中查看器放大按钮的设备像素坐标')
    parser.add_argument('--auto-zoom', action='store_true', help='根据页数所在行定位相邻的减号和加号')
    args = parser.parse_args()
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=False)

    def hdc(*command):
        reply = subprocess.run([args.hdc, '-t', args.device, *map(str, command)], capture_output=True, text=True, check=True, timeout=20)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout

    def capture(label):
        windows = hdc('shell', 'hidumper', '-s', 'WindowManagerService', '-a', '-a')
        (dest / (label + '-windows.txt')).write_text(windows)
        focus = re.search(r'^Focus window: ([0-9]+)', windows, re.M)
        row = next(line for line in windows.splitlines() if line.startswith('ladybird') and focus and line.split()[3] == focus[1])
        x, y, width, height = map(int, row.split('[')[1].split(']')[0].split())
        remote = '/data/local/tmp/oh-ladybird-' + uuid.uuid4().hex + '.jpeg'
        screenshot = dest / (label + '.jpeg')
        try:
            hdc('shell', 'snapshot_display', '-f', remote)
            hdc('file', 'recv', remote, screenshot)
        finally:
            hdc('shell', 'rm', '-f', remote)
        document = json.loads(subprocess.check_output([args.ocr, screenshot]))
        regions = [r for r in document['regions'] if x <= r['bounds'][0] and r['bounds'][2] <= x + width and y <= r['bounds'][1] and r['bounds'][3] <= y + height]
        (dest / (label + '.json')).write_text(json.dumps(regions, ensure_ascii=False, indent=2))
        return regions

    def select(regions, pattern):
        return next((r for r in regions if re.fullmatch(pattern, r['text'].strip(), re.I)), None)

    regions = capture('initial')
    dismiss = select(regions, 'Not now')
    if dismiss and select(regions, 'Ladybird quit unexpectedly'):
        left, top, right, bottom = dismiss['bounds']
        hdc('shell', 'uitest', 'uiInput', 'click', (left + right) // 2, (top + bottom) // 2)
        time.sleep(1)
    regions = capture('before')
    text = select(regions, 'Hello PDF')
    page = select(regions, r'(?:1 *)?of *1')
    result = dict(rendered=bool(text and page), zoomed=None)
    point = args.zoom
    if args.auto_zoom and text and page:
        pixels = Image.open(dest / 'before.jpeg').convert('L')
        left, top, right, bottom = page['bounds']
        radius = max(3, round((bottom - top) * .20))
        matches = []
        for y in range(top, bottom + 1):
            for x in range(max(right + 5 * radius, text['bounds'][0]), min(pixels.width - radius, text['bounds'][2])):
                at = lambda dx, dy: pixels.getpixel((x + dx, y + dy))
                corners = [at(dx, dy) for dx in (-radius, radius) for dy in (-radius, radius)]
                arm = radius + max(1, radius // 3)
                if x + arm >= pixels.width:
                    continue
                bars = [at(offset, 0) for offset in range(-arm, arm + 1)]
                bars.extend(at(0, offset) for offset in range(-arm, arm + 1))
                if min(bars) - max(corners) > 55 or min(corners) - max(bars) > 55:
                    matches.append((x, y))
        if matches:
            xs, ys = zip(*matches)
            if max(xs) - min(xs) < radius and max(ys) - min(ys) < radius:
                point = (round(sum(xs)/len(xs)), round(sum(ys)/len(ys)))
    if point and text and page:
        left, top, right, bottom = page['bounds']
        x, y = point
        if not (x > right and top - 5 <= y <= bottom + 5):
            raise RuntimeError('放大按钮坐标与当前 PDF 工具栏不一致')
        hdc('shell', 'uitest', 'uiInput', 'click', x, y)
        time.sleep(2)
        enlarged = select(capture('after'), 'Hello PDF')
        before_width = text['bounds'][2] - text['bounds'][0]
        after_width = enlarged['bounds'][2] - enlarged['bounds'][0] if enlarged else 0
        result.update(beforeTextWidth=before_width, afterTextWidth=after_width, zoomed=after_width > before_width * 1.05)
    (dest / 'summary.json').write_text(json.dumps(result, indent=2))
    print(result)
    return 0 if result['rendered'] and (not (args.zoom or args.auto_zoom) or result['zoomed']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
