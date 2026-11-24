#!/usr/bin/env python3
import argparse
import functools
import http.server
import json
import re
import shlex
import subprocess
import threading
import time
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='在已完成保活核查的鸿蒙设备上验证网页触控')
    parser.add_argument('--device', required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--port', type=int, default=18861)
    args = parser.parse_args()
    dest = args.output_dir
    dest.mkdir(parents=True, exist_ok=False)
    bundle = 'moe.kiwi.ladybird'
    port = 'tcp:' + str(args.port)
    base = Path(__file__).resolve().parents[1]
    run_id = uuid.uuid4().hex
    checks = {}

    def hdc(*command):
        data = subprocess.run([args.hdc, '-t', args.device, *command], capture_output=True, text=True, check=True, timeout=30)
        if '[Fail]' in data.stdout + data.stderr:
            raise RuntimeError(data.stdout + data.stderr)
        return data.stdout

    def shell(*command):
        return hdc('shell', shlex.join(list(map(str, command))))

    def read(label, wait=5.5):
        time.sleep(wait)
        path = dest / (label + '.json')
        hdc('file', 'recv', '-b', bundle, '/data/storage/el2/base/files/browser-loader-report.json', str(path))
        report = json.loads(path.read_bytes())
        window = next(w for w in report['windows'] if w['class'] == 'Ladybird::BrowserWindow')
        if report.get('diagnosticRunId') != run_id or not window['title'].startswith('TOUCH y='):
            raise ValueError('尚未收到本次网页的状态')
        page = dict(pair.split('=', 1) for pair in window['title'].split() if '=' in pair)
        return {key:float(value) for key,value in page.items() if value != 'na'}, window['touchGestures']

    def launch(disabled=False):
        nonlocal run_id
        run_id = uuid.uuid4().hex
        shell('aa', 'force-stop', bundle)
        for attempt in range(20):
            if not shell('pidof', bundle).strip(): break
            time.sleep(.25)
        else: raise RuntimeError('旧进程仍在运行')
        flags = ['--diagnostic-run-id=' + run_id] + (['--disable-touch-gestures'] if disabled else [])
        flags.append(f'http://127.0.0.1:{args.port}/touch-acceptance.html')
        shell('aa', 'start', '-a', 'QAbility', '-b', bundle, '-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps(flags))
        for attempt in range(12):
            try: return read('disabled-start' if disabled else 'start', 2)
            except (OSError, ValueError, RuntimeError, StopIteration, KeyError): pass
        raise RuntimeError('本次网页未就绪')

    def geometry(page):
        windows = shell('hidumper','-s','WindowManagerService','-a','-a')
        (dest / ('windows-' + run_id + '.txt')).write_text(windows)
        focus = re.search(r'^Focus window: ([0-9]+)', windows, re.M)
        row = next(line for line in windows.splitlines() if line.startswith('ladybird') and focus and line.split()[3] == focus[1])
        x, y, w, h = map(int, row.split('[')[1].split(']')[0].split())
        content = round(page['ih'] * page['dpr'])
        if not 0 < content <= h or abs(page['iw'] * page['dpr'] - w) > 60: raise RuntimeError('内容尺寸与设备窗口不一致')
        return lambda fx, fy: (round(x + fx*w), round(y + h - content + fy*content))

    def snapshot(label):
        remote = '/data/local/tmp/touch-' + run_id + '.jpeg'
        try:
            shell('snapshot_display', '-f', remote)
            hdc('file', 'recv', remote, str(dest / (label + '.jpeg')))
        finally: shell('rm', '-f', remote)

    def ui(*values): return shell('uitest','uiInput',*values)
    def save(): (dest/'summary.json').write_text(json.dumps(checks, indent=2))
    if port in hdc('fport','ls').split(): raise RuntimeError('转发端口已占用')
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=base/'probes/browser')
    with http.server.ThreadingHTTPServer(('127.0.0.1',args.port),handler) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        hdc('rport',port,port)
        try:
            page, initial = launch(); point = geometry(page)
            ui('click',*point(.5,.55)); tap, count = read('tap'); checks['touchInjected'] = count['touchFrames'] > initial['touchFrames']; checks['tap'] = tap['clicks']==1 and count['taps']==1; save()
            if not checks['touchInjected']: raise RuntimeError('触摸帧未增加')
            start,end=point(.84,.70),point(.84,.42); ui('swipe',*start,*end,200); drag,slow = read('drag'); still,_ = read('settled'); distance=(start[1]-end[1])/page['dpr']; checks['drag'] = abs(drag['y']-distance)<max(15,distance*.2) and not drag['sel'] and slow['scrollUpdates']>0; checks['noSlowMomentum']=still['y']==drag['y'] and slow['momentumUpdates']==0; save()
            ui('swipe',*start,*end,3000); flick,fast = read('flick'); checks['fling'] = fast['momentumUpdates']>slow['momentumUpdates'] and flick['y']-drag['y']>1.1*distance; snapshot('flick'); save()
            ui('longClick',*point(.5,.55)); held,long = read('long-press'); checks['longPress'] = held['ctx']==1 and held['clicks']==1 and long['longPresses']==1; snapshot('long-press'); save()
            page, initial = launch(); point = geometry(page)
            ui('swipe', *point(.84,.8), *point(.84,.38), 4000)
            ui('click', *point(.5,.55))
            interrupted, count = read('interrupt'); stopped, _ = read('after-interrupt')
            checks['interrupt'] = count['momentumUpdates'] > 0 and interrupted['clicks'] == 0 and interrupted['y'] == stopped['y']; save()
            shell('uinput','-T','-m', *point(.38,.7), *point(.38,.4), *point(.62,.7), *point(.62,.4))
            pan, moved = read('two-finger-pan')
            checks['twoFingerPan'] = pan['y'] > stopped['y'] and moved['scrollUpdates'] > count['scrollUpdates'] and pan['clicks'] == 0; save()
            shell('uinput','-T','-m', *point(.4,.55), *point(.25,.55), *point(.6,.55), *point(.75,.55))
            pinch, scale = read('two-finger-pinch')
            checks['pinch'] = scale['pinchUpdates'] > moved['pinchUpdates'] and pinch.get('vv',0) > pan.get('vv',1); snapshot('pinch'); save()
            page,initial = launch(True); point=geometry(page); ui('click',*point(.5,.55)); tap,count=read('disabled-tap'); checks['qtFallback'] = tap['clicks']==1 and count['touchFrames']==0 and count['passedToQt']>initial['passedToQt']; save()
        finally:
            hdc('fport','rm',port,port)
            server.shutdown()
    print(checks)
    return 0 if all(checks.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
