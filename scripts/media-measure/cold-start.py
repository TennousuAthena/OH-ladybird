#!/usr/bin/env python3
import argparse
import json
import re
import runpy
import shlex
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from conditions import read_conditions, stop_and_settle
from measure import BROWSERS, first_frame, save

guarded_input = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'input_guard.py'))['guarded_input']


PAGE = b'''<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<style>html,body,button{width:100%;height:100%;margin:0}button{font-size:2em}</style>
<button id="target">Cold start input test</button><script>
target.addEventListener('click',event=>{
 if(!event.isTrusted || event.detail<1) return;
 target.textContent='Input received';
 fetch(location.pathname,{method:'POST',body:JSON.stringify({path:location.pathname,
 type:event.type,trusted:event.isTrusted,target:event.target.id,detail:event.detail,
 clientX:event.clientX,clientY:event.clientY,epochMs:Date.now(),viewport:[innerWidth,innerHeight],
 pixelRatio:devicePixelRatio})});
},{once:true});</script>'''


def main():
    parser = argparse.ArgumentParser(description='两浏览器交替五对冷启动，采集显示栅栏及真实 DOM 点击')
    parser.add_argument('--device', required=True)
    parser.add_argument('--pairs', type=int, choices=range(1, 11), default=5)
    parser.add_argument('--browser', choices=('ladybird', 'system'))
    parser.add_argument('--floating-rect', nargs=4, type=int, metavar=('X', 'Y', 'WIDTH', 'HEIGHT'),
                        help='两端按同一自由窗口矩形启动，输入前核对窗口模式和矩形，失配即终止整批')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    args = parser.parse_args()
    if args.floating_rect and min(args.floating_rect[2:]) <= 0:
        parser.error('自由窗口宽高须为正数')
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    prefix = [args.hdc, '-t', args.device]

    def hdc(*words):
        reply = subprocess.run([*prefix, *words], capture_output=True, text=True, timeout=30, check=True)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout.strip()

    def shell(*words):
        return hdc('shell', shlex.join(list(map(str, words))))

    sessions = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path not in sessions:
                return self.send_error(404)
            sessions[self.path].setdefault('getNs', time.monotonic_ns())
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(PAGE)

        def do_POST(self):
            received = time.monotonic_ns()
            if self.path not in sessions:
                return self.send_error(404)
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 2048:
                return self.send_error(400)
            value = json.loads(self.rfile.read(size))
            if (value.get('path'), value.get('type'), value.get('target'), value.get('trusted')) != (self.path, 'click', 'target', True) or value['detail'] < 1:
                return self.send_error(400)
            sessions[self.path].setdefault('receipt', dict(hostNs=received, dom=value))
            self.send_response(204)
            self.end_headers()

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    port = server.server_port
    endpoint = 'tcp:' + str(port)
    results = []
    initial_conditions = None

    def run_one(pair, bundle, ability):
        dest = out / f'{pair}-{bundle}'
        dest.mkdir()
        route = '/' + uuid.uuid4().hex
        url = f'http://127.0.0.1:{port}{route}'
        session = sessions[route] = {}
        result = dict(pair=pair, bundle=bundle, url=url, inputs=[])
        results.append(result)
        def record_conditions(stage):
            nonlocal initial_conditions
            try:
                values = read_conditions(shell, dest / f'conditions-{stage}.txt', initial_conditions)
            except (InterruptedError, RuntimeError, subprocess.SubprocessError) as error:
                result.update(passed=False, error=str(error))
                save(out / 'summary.json', results)
                raise InterruptedError(str(error)) from error
            if initial_conditions is None:
                initial_conditions = values
            result['brightness' + stage.capitalize()] = values['brightness']
            return values

        before_conditions = record_conditions('before')
        start = ['aa', 'start', '-b', bundle, '-a', ability]
        if ability == 'QAbility':
            start += ['-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([url])]
        else:
            start += ['-A', 'ohos.want.action.viewData', '-U', url]
        if args.floating_rect:
            start += ['-s', '102']
            for option, value in zip(('--wl', '--wt', '--ww', '--wh'), args.floating_rect):
                start.extend((option, str(value)))
        settled = stop_and_settle(shell, bundle, dest / 'prior-exit', initial_conditions,
                                  lambda: shell('aa', 'force-stop', bundle), idle_since=before_conditions['lastRefresh'])
        trace = dest / 'startup.trace'
        with trace.open('w') as log:
            proc = subprocess.Popen([*prefix, 'shell', 'hitrace --text -b 65536 -t 15 graphic window'], stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 15
                while trace.stat().st_size == 0:
                    if proc.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('HiTrace 未确认开始采集')
                    time.sleep(.05)
                time.sleep(.4)
                read_conditions(shell, dest / 'conditions-pre-launch.txt', initial_conditions, idle_since=settled)
                before = time.monotonic_ns()
                launch = hdc('shell', 'date +%s%3N && ' + shlex.join(start))
                after = time.monotonic_ns()
                (dest / 'launch.txt').write_text(launch)
                if 'start ability successfully' not in launch:
                    raise RuntimeError(launch)
                epoch = int(launch.splitlines()[0])
                result.update(startEpochMs=epoch, launchHostNs=[before, after])
                deadline = time.monotonic() + 35
                while 'getNs' not in session and time.monotonic() < deadline:
                    time.sleep(.05)
                pid = shell('pidof', bundle)
                if not pid.isdecimal():
                    raise RuntimeError('缺少目标主进程')
                result['pid'] = int(pid)
                while 'getNs' in session and 'receipt' not in session and time.monotonic() < deadline:
                    windows = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
                    focus = re.search(r'^Focus window: (\d+)', windows, re.M)
                    row = focus and re.search(r'^\S+\s+\d+\s+' + pid + r'\s+' + focus[1] + r'\s+1\s+[^\n\[]+\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)', windows, re.M)
                    if row:
                        left, top, width, height = map(int, row.groups())
                        result['screenRect'] = [left, top, width, height]
                        if args.floating_rect:
                            (dest / 'pre-input-windows.txt').write_text(windows)
                            result.update(expectedRect=args.floating_rect, focusWindow=int(focus[1]),
                                          windowMode=int(row.group(0).split()[5]))
                            if result['windowMode'] != 102 or [width,height] != args.floating_rect[2:]:
                                result.update(passed=False, error='焦点主窗口模式或矩形与预检不一致')
                                save(out / 'summary.json', results)
                                raise InterruptedError(result['error'])
                            result['windowName'] = row.group(0).split()[0]
                            display_id = row.group(0).split()[1]
                            desktops = [line.split('[')[1].split(']')[0].split() for line in windows.splitlines()
                                        if line.startswith('SCBWallpaper') and line.split()[1] == display_id]
                            desktop = list(map(int, desktops[0])) if len(desktops) == 1 else []
                            result['desktopRect'] = desktop
                            if (len(desktop) != 4 or left < desktop[0] or top < desktop[1]
                                    or left+width > desktop[0]+desktop[2] or top+height > desktop[1]+desktop[3]):
                                result.update(passed=False, error='焦点窗口越出桌面或桌面边界缺失')
                                save(out / 'summary.json', results)
                                raise InterruptedError(result['error'])
                        point = [left+width//2, top+height//2]
                        words = ('uitest', 'uiInput', 'click', *point)
                        def click():
                            result['inputs'].append(dict(hostNs=time.monotonic_ns(), window=focus[1], point=point))
                            return shell(*words)
                        guarded_input(click, args.device, words, target=pid,
                                      power=lambda: shell('hidumper','-s','PowerManagerService','-a','-s'))
                    time.sleep(.15)
            finally:
                proc.wait(timeout=35)
        if shell('pidof', bundle) != pid:
            raise RuntimeError('浏览器主进程已变化')
        record_conditions('after')
        tree = shell('hidumper', '-s', 'RenderService', '-a', 'RSTree')
        (dest / 'tree.txt').write_text(tree)
        if args.floating_rect and 'windowName' in result:
            after_windows = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
            (dest / 'post-input-windows.txt').write_text(after_windows)
            visible = 'VisibleRegion 1: [' + ', '.join(map(str, result['screenRect'])) + ']'
            owner_rows = [line for line in tree.splitlines() if 'Name [' + result['windowName'] + ']' in line
                          and 'SURFACE_NODE[' in line and int(line.split('SURFACE_NODE[')[1].split(']')[0]) >> 32 == int(pid)]
            result['fullyVisible'] = (bool(owner_rows) and all(visible in line and 'Visible: 1,' in line for line in owner_rows)
                                      and ('Focus window: ' + str(result['focusWindow'])) in after_windows.splitlines())
        names = bundle.rsplit('.', 1)[-1] + '0|' + ('Surface' if ability == 'QAbility' else 'RosenWeb')
        nodes = {int(node) for node in re.findall(r'SURFACE_NODE\[(\d+)\], hasRenderNode: 1, [^\n]*?Name \[(?:'+names+r')\], hasConsumer: 1', tree) if int(node) >> 32 == int(pid)}
        try:
            if not nodes or proc.returncode:
                raise ValueError('缺少可归属表面或 HiTrace 失败')
            data = trace.read_text(errors='replace')
            owner = shell('pidof', 'render_service')
            substitutions = {}
            for label, marker in [('CompThread_0', 'CommitLayers rate:'), ('PresentFence_0', 'Waiting for PresentFence_0 ')]:
                tids = set(re.findall(r'^\s*<\.\.\.>-(\d+)\s+[^\n]+?: tracing_mark_write: B\|' + re.escape(owner) + r'\|H:' + marker, data, re.M))
                for tid in tids:
                    if not owner.isdecimal() or shell('cat', f'/proc/{owner}/task/{tid}/comm') != label:
                        raise ValueError('无法核实匿名轨迹线程身份')
                    substitutions[tid] = label
            if substitutions:
                save(dest / 'trace-threads.json', dict(renderServicePid=owner, threads=substitutions))
                for tid, label in substitutions.items():
                    data = re.sub(r'^(\s*)<\.\.\.>-' + tid + r'(?=\s)', r'\g<1>' + label + '-' + tid, data, flags=re.M)
                trace = dest / 'named.trace'
                trace.write_text(data)
            result['firstFrame'] = first_frame(trace, nodes, epoch)
        except ValueError as error:
            result['frameError'] = str(error)
        result['http'] = session.copy()
        if 'receipt' in session and result['inputs']:
            received = session['receipt']['hostNs']
            event = session['receipt']['dom']['epochMs'] - epoch
            lower = max(0, (session['getNs']-after)/1e6)
            upper = (received-before)/1e6
            if lower-1 <= event <= upper+1 and before <= result['inputs'][0]['hostNs'] <= received:
                result.update(domClickMs=event, firstInteractiveBoundsMs=[lower,upper])
        result['passed'] = 'firstFrame' in result and 'domClickMs' in result
        if args.floating_rect and not result.get('fullyVisible'):
            result.update(passed=False, error='未核实焦点外窗完整可见')

    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        if endpoint in hdc('fport', 'ls').split():
            raise RuntimeError('转发端口已占用')
        hdc('rport', endpoint, endpoint)
        try:
            for pair in range(1, args.pairs + 1):
                for bundle, ability in (BROWSERS if pair % 2 else reversed(BROWSERS)):
                    if args.browser and (args.browser == 'ladybird') != (ability == 'QAbility'):
                        continue
                    try:
                        run_one(pair, bundle, ability)
                    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
                        results[-1].update(passed=False, error=str(error))
                    save(out / 'summary.json', results)
        finally:
            hdc('fport', 'rm', endpoint, endpoint)
    finally:
        server.shutdown()
        server.server_close()
    return int(not all(item['passed'] for item in results))


if __name__ == '__main__':
    raise SystemExit(main())
