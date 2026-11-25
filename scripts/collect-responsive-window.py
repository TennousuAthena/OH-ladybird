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
    parser = argparse.ArgumentParser(description='拖动当前 Ladybird 自由窗口，记录实际几何、Qt 状态与截图，最后恢复尺寸')
    parser.add_argument('--device', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    args = parser.parse_args()
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=False)
    def hdc(*command):
        r = subprocess.run([args.hdc, '-t', args.device, *map(str,command)], capture_output=True, text=True, timeout=30, check=True)
        if '[Fail]' in r.stdout + r.stderr: raise RuntimeError(r.stdout + r.stderr)
        return r.stdout
    def window(label):
        dump = hdc('shell', 'hidumper', '-s', 'WindowManagerService', '-a', '-a')
        (dest / (label + '-windows.txt')).write_text(dump)
        focus = re.search(r'^Focus window: ([0-9]+)', dump, re.M)
        fields = next(line.split() for line in dump.splitlines() if line.startswith('ladybird') and focus and line.split()[3] == focus[1]); start = fields.index('[') + 1
        return int(fields[2]), list(map(int, fields[start:start+4]))
    initial_pid, original = window('before')
    display = hdc('shell', 'hidumper', '-s', 'DisplayManagerService', '-a', '-a');(dest/'display.txt').write_text(display)
    density = float(re.search(r'DensityInCurResolution: +([0-9.]+)', display)[1])
    rows = []
    def resize(label, width, height):
        pid, (x,y,w,h) = window('from-' + label)
        if pid != initial_pid: raise RuntimeError('浏览器进程已变化')
        hdc('shell','uinput','-M','-g',x+w-2,y+h-2,x+width-2,y+height-2,700)
        time.sleep(1)
        return window(label)
    try:
        for width, height in [(360,780),(600,900),(840,950),(1280,800),(1500,950),(780,360)]:
            name = f'{width}x{height}'
            pid, rect = resize(name, round(width*density), round(height*density)); x,y,w,h=rect
            if pid != initial_pid: raise RuntimeError('浏览器进程已变化')
            time.sleep(5)
            reportpath = dest/(name+'-loader.json')
            hdc('file','recv','-b','moe.kiwi.ladybird','/data/storage/el2/base/files/browser-loader-report.json',reportpath)
            data = json.loads(reportpath.read_bytes())
            qt = next(v for v in data['windows'] if v['class']=='Ladybird::BrowserWindow')
            remote = '/data/local/tmp/ohlb-layout-'+uuid.uuid4().hex+'.jpeg'; image = dest/(name+'.jpeg')
            try:
                hdc('shell','snapshot_display','-f',remote);hdc('file','recv',remote,image)
            finally: hdc('shell','rm','-f',remote)
            with Image.open(image) as photo: photo.crop((x,y,x+w,y+h)).save(dest/(name+'-window.png'))
            rows.append(dict(requested=[width,height],rect=rect,actualVp=[round(w/density,2),round(h/density,2)],
                             qt=[qt['width'],qt['height']],dpr=qt['devicePixelRatio'],safeArea=qt['safeAreaMargins'],
                             fontHeight=qt['fontHeight'],pid=pid))
            (dest/'summary.json').write_text(json.dumps(rows,indent=2));print(rows[-1],flush=True)
    finally:
        pid, restored = resize('restore', original[2], original[3])
        if pid != initial_pid or restored!=original:raise RuntimeError('窗口几何尚未恢复 '+str(restored))


if __name__=='__main__':main()
