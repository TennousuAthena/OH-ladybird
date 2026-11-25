#!/usr/bin/env python3
import argparse
import json
import re
import shlex
import subprocess
import time
import uuid
from pathlib import Path
from PIL import Image


BUNDLE = 'moe.kiwi.ladybird'
SDK_HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'


def main():
    parser = argparse.ArgumentParser(description='从已聚焦的 Ladybird 自由窗口验证标题按钮，最后恢复原窗口')
    parser.add_argument('--device', required=True)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--hdc', default=SDK_HDC)
    parser.add_argument('--wake', choices=('positioned', 'plain'), default='positioned',
                        help='最小化后的 aa start 是否传入原矩形')
    parser.add_argument('--system-settings', action='store_true', help='对照系统设置自由窗口的最小化和唤回')
    args = parser.parse_args()
    bundle, ability = ('com.huawei.hmos.settings','com.huawei.hmos.settings.MainAbility') if args.system_settings else (BUNDLE,'QAbility')
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=False)
    remote = '/data/local/tmp/ladybird-title-' + uuid.uuid4().hex

    def hdc(*command):
        result = subprocess.run([args.hdc, '-t', args.device, *map(str, command)],
                                check=True, capture_output=True, text=True, timeout=30)
        if '[Fail]' in result.stdout + result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def shell(*command):
        return hdc('shell', shlex.join(list(map(str, command))))

    def sample():
        for _ in range(6):
            pid = shell('pidof', bundle)
            dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
            focus = re.search(r'^Focus window: (\d+)', dump, re.M)
            if pid.isdecimal() and focus:
                break
            time.sleep(.2)
        else:
            raise RuntimeError('无法确定浏览器 PID 或焦点窗口')
        rows = re.findall(r'^\S+\s+\d+\s+' + pid + r'\s+(\d+)\s+1\s+(\d+)\s+\d+\s+(-?\d+)\s+\d+\s+\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)', dump, re.M)
        return pid, focus[1], rows, dump

    pid, window, rows, _ = sample()
    initial = next((row for row in rows if row[0] == window), None)
    if shell('param', 'get', 'const.product.devicetype') != '2in1' or not initial or initial[1] != '102':
        raise RuntimeError('请先将已安装的 Ladybird 自由窗口置于前台')
    original = list(map(int, initial[3:]))
    report = dict(device=args.device, model=shell('param', 'get', 'const.product.model'), bundle=bundle, wake=args.wake, stages={})

    def state():
        current, focus, rows, dump = sample()
        if current != pid:
            raise RuntimeError('应用 PID 发生变化')
        row = next((item for item in rows if item[0] == window), None)
        return dict(pid=pid, window=window, focus=focus, mode=int(row[1]) if row else None,
                    z=int(row[2]) if row else None, rect=list(map(int, row[3:])) if row else None), dump

    def hidden(info):
        return info['focus'] != window and (info['z'] is None or info['z'] < 0)

    def original_state(info):
        return info['focus'] == window and info['rect'] == original and info['mode'] == 102

    def capture(label, predicate):
        deadline = time.monotonic() + 15
        while True:
            info, dump = state()
            if predicate(info):
                time.sleep(.5)
                info, dump = state()
                if predicate(info):
                    break
            if time.monotonic() >= deadline:
                raise RuntimeError(f'{label} 未达到预期 {info}')
            time.sleep(.3)
        (dest / (label + '.txt')).write_text(dump)
        image = dest / (label + '.jpeg')
        for attempt in range(3):
            shell('rm', '-f', remote + '.jpeg')
            reply = shell('snapshot_display', '-f', remote + '.jpeg')
            if 'success: snapshot display' in reply:
                hdc('file', 'recv', remote + '.jpeg', image)
                break
            if attempt==2:
                raise RuntimeError('截图失败：' + reply)
        if image.read_bytes()[:2] != b'\xff\xd8' or state()[0] != info:
            raise RuntimeError(f'{label} 截图或窗口一致性检查失败')
        report['stages'][label] = info
        (dest / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')

    def press(label, action):
        info = report['stages'][label]
        if state()[0] != info or info['focus'] != window:
            raise RuntimeError('窗口在输入前发生变化')
        left, top, width, height = info['rect']
        with Image.open(dest / (label + '.jpeg')) as shot:
            gray = shot.convert('L')
        candidates = []
        for scale in range(12, 55):
            unit = scale / 20
            cy = top + round(20 * unit)
            centers = [left + width - round(offset * unit) for offset in (84, 54, 22)]
            def mask(cx):
                radius = max(4, round(6 * unit))
                background = gray.getpixel((cx, cy - radius))
                return [(x, y) for y in range(-radius, radius + 1) for x in range(-radius, radius + 1)
                        if abs(gray.getpixel((cx + x, cy + y)) - background) > 58]
            shapes = [mask(cx) for cx in centers]
            if not all(shapes):
                continue
            boxes = [(min(x for x,y in points), min(y for x,y in points), max(x for x,y in points), max(y for x,y in points)) for points in shapes]
            sizes = [(right-left+1, bottom-top+1) for left,top,right,bottom in boxes]
            if sizes[0][0] < 4*unit or sizes[0][1] > 3*unit or any(min(size) < 5*unit for size in sizes[1:]):
                continue
            if any(abs(lo+hi) > 5*unit for lo,hi in ((box[0],box[2]) for box in boxes)):
                continue
            idx = 0 if action == 'minimize' else 1
            box = boxes[idx]
            candidates.append((centers[idx]+(box[0]+box[2])//2, cy+(box[1]+box[3])//2))
        if not candidates or max(x for x,y in candidates)-min(x for x,y in candidates)>6:
            raise RuntimeError('截图中无法唯一识别 Qt 标题栏的横线、方框与关闭图标')
        point = candidates[len(candidates)//2]
        report.setdefault('clicks', {})[label] = point
        shell('uitest', 'uiInput', 'click', *point)

    def expanded(info):
        rect = info['rect']
        return info['focus'] == window and info['mode'] == 1 and rect and rect[2] >= original[2] and rect[3] >= original[3] and rect[2:] != original[2:]

    def position_original():
        left, top, width, height = original
        reply = shell('aa', 'start', '-b', bundle, '-a', ability, '--wl', left, '--wt', top,
                      '--ww', width, '--wh', height)
        (dest / 'position.txt').write_text(reply + '\n')
        if 'start ability successfully' not in reply:
            raise RuntimeError('系统拒绝窗口定位：' + reply)

    try:
        capture('baseline', original_state)
        if args.system_settings:
            shell('uitest','dumpLayout','-w',window,'-p',remote+'.json')
            def buttons(node):
                attr = node['attributes']
                if attr.get('id')=='EnhanceMinimizeBtn' and attr.get('type')=='Button' and attr.get('enabled')=='true':
                    yield list(map(int,re.findall(r'-?\d+',attr['bounds'])))
                for child in node['children']:
                    yield from buttons(child)
            bounds, = buttons(json.loads(shell('cat',remote+'.json')))
            left,top,right,bottom = bounds
            if state()[0] != report['stages']['baseline'] or not (original[0]<=left<right<=original[0]+original[2] and original[1]<=top<bottom<=original[1]+original[3]):
                raise RuntimeError('系统设置前台或按钮边界发生变化')
            point = [(left+right)//2,(top+bottom)//2]
            report['clicks']={'baseline':point}
            shell('uitest','uiInput','click',*point)
        else:
            press('baseline', 'maximize')
            capture('maximized', expanded)
            press('maximized', 'restore')
            capture('restored', original_state)
            press('restored', 'minimize')
        capture('minimized', hidden)
        if args.wake == 'plain':
            reply = shell('aa','start','-b',bundle,'-a',ability)
            (dest/'wake.txt').write_text(reply+'\n')
            if 'start ability successfully' not in reply:
                raise RuntimeError('系统拒绝唤回：'+reply)
        else:
            position_original()
        capture('reactivated', lambda current: current['focus'] == window and current['mode'] == 102)
    finally:
        try:
            info, _ = state()
            if hidden(info):
                position_original()
            elif expanded(info):
                capture('cleanup-expanded', expanded)
                press('cleanup-expanded', 'restore')
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                info, dump = state()
                if info['focus'] == window and info['mode'] == 102:
                    break
                time.sleep(.2)
            if info['focus'] == window and info['mode'] == 102 and info['rect'] != original:
                (dest / 'position-before.txt').write_text(dump)
                if info['rect'][2:] != original[2:]:
                    position_original()
                else:
                    capture('offset', lambda current: current == info)
                    left, top, width, height = info['rect']
                    button_x, button_y = report['clicks']['baseline']
                    drag_y = top + button_y - original[1]
                    with Image.open(dest / 'offset.jpeg') as shot:
                        gray = shot.convert('L')
                        for drag_x in range(left + width * 2 // 3, left + width * 4 // 5, 8):
                            low, high = gray.crop((drag_x-20, drag_y-6, drag_x+21, drag_y+7)).getextrema()
                            if high-low < 15:
                                break
                        else:
                            raise RuntimeError('无法识别可拖动的标题栏空白区')
                    if state()[0] != info:
                        raise RuntimeError('定位前窗口已变化')
                    shell('uinput', '-M', '-g', drag_x, drag_y, drag_x + original[0] - left,
                          drag_y + original[1] - top, 650)
            capture('final', original_state)
        finally:
            shell('rm', '-f', remote + '.jpeg', remote + '.json')


if __name__ == '__main__':
    main()
