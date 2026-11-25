#!/usr/bin/env python3
import argparse
import json
import os
import re
import runpy
import subprocess
import sys
import time
from pathlib import Path


def project_surface(tree, root_name, surface, pid):
    roots = set()
    children = {}
    rendered = set()
    for line in tree.splitlines():
        node = re.search(r'SURFACE_NODE\[(\d+)\]', line)
        if not node or int(node[1]) >> 32 != pid:
            continue
        if f'Name [{root_name}]' in line:
            roots.add(node[1])
        if f'Name [{surface}]' in line:
            instance = re.search(r'instanceRootNodeId\[(\d+)\]', line)
            if instance:
                children[node[1]] = instance[1]
            if 'hasRenderNode: 1' in line:
                rendered.add(node[1])
    selected = [node for node in rendered if children.get(node) in roots]
    if len(roots) != 1 or len(selected) != 1:
        raise RuntimeError('无法从项目窗口的渲染根唯一确认网页表面')
    return selected[0]


def main():
    parser = argparse.ArgumentParser(description='通过显示栅栏采集当前浏览器网页表面的滚动帧')
    parser.add_argument('--device', required=True)
    parser.add_argument('--browser', choices=['ladybird','system'], required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--frame-ids', action='store_true')
    parser.add_argument('--project-window')
    parser.add_argument('--project-pid', type=int)
    args = parser.parse_args()
    if bool(args.project_window) != bool(args.project_pid):
        parser.error('项目采集需要同时指定窗口 ID 和 PID')
    dest = args.output_dir
    dest.mkdir(parents=True,exist_ok=False)
    prefix = [args.hdc, '-t', args.device]
    timeline = runpy.run_path(str(Path(__file__).with_name('command_timing.py')))['Timeline'](dest, args.device)
    def hdc(*command):
        r = timeline.run([*prefix,*map(str,command)], timeout=30)
        if '[Fail]' in r.stdout+r.stderr:raise RuntimeError(r.stdout+r.stderr)
        return r.stdout
    bundle, surface = ('com.huawei.hmos.browser', 'RosenWeb') if args.browser == 'system' else ('moe.kiwi.ladybird', 'Surface')
    root_name = bundle.rsplit('.', 1)[-1] + '0'
    windows=hdc('shell','hidumper','-s','WindowManagerService','-a','-a');(dest/'windows.txt').write_text(windows)
    focused=re.search(r'^Focus window: ([0-9]+)',windows,re.M)[1]
    if args.project_window:
        def project_row(table):
            focus = re.search(r'^Focus window:\s*(\d+)\s*$', table, re.M)
            prefix = bundle.rsplit('.', 1)[-1]
            rows = [line for line in table.splitlines() if re.match(r'^'+prefix+r'\d+\s', line)
                    and line.split()[2:4] == [str(args.project_pid), args.project_window]]
            if not focus or focus[1] != args.project_window or len(rows) != 1:
                raise RuntimeError('焦点不在已绑定的项目窗口')
            return rows[0]
        window = project_row(windows)
        root_name = window.split()[0]
        def confirm_project(label):
            dump = hdc('shell','hidumper','-s','WindowManagerService','-a','-a')
            (dest / (label + '-windows.txt')).write_text(dump)
            current = project_row(dump)
            if current.split()[0] != root_name or current.split('[')[1].split(']')[0].split() != list(map(str, rect)):
                raise RuntimeError('项目窗口名称或几何变化')
    else:
        window=next(line for line in windows.splitlines() if line.startswith(root_name+' ') and line.split()[3]==focused)
    rect=[int(num) for num in window.split('[')[1].split(']')[0].split()]
    if args.project_window:
        x, y, width, height = rect
        if not (x < 1600 < x+width and y < 600 < 1640 < y+height):
            raise RuntimeError('已登记的滑动轨迹超出项目窗口')
    elif rect!=[0,0,3120,2080]:raise RuntimeError('滚动窗口几何不匹配')
    tree=hdc('shell','hidumper','-s','RenderService','-a','RSTree');(dest/'render-tree.txt').write_text(tree)
    pid=int(window.split()[2]); candidates=[line for line in tree.splitlines() if f'Name [{surface}]' in line and 'hasRenderNode: 1' in line]
    owned=[line for line in candidates if int(line.split('SURFACE_NODE[')[1].split(']')[0])>>32==pid]
    if args.project_window:
        node = project_surface(tree, root_name, surface, pid)
    else:
        if len(owned)!=1:raise RuntimeError('无法把采样表面唯一归属到前台浏览器')
        node = owned[0].split('SURFACE_NODE[')[1].split(']')[0]
    trace = dest / 'trace.txt'
    def device_time():
        return int(hdc('shell', 'date', '+%s%3N').strip()) / 1000
    check = runpy.run_path(str(Path(__file__).with_name('scroll_conditions.py')))['active_check']
    guard = runpy.run_path(str(Path(__file__).with_name('input_guard.py')))
    guard['require_measurement_guard'](hdc('shell','param','get','const.product.model'))
    swipe = ('uitest','uiInput','swipe','1600','1640','1600','600','900')
    with trace.open('w') as log, timeline.interval('hitrace', trace) as event:
        tags = 'graphic window app' if args.browser == 'ladybird' and args.frame_ids else 'graphic window'
        proc = subprocess.Popen([*prefix, 'shell', 'hitrace --text -b 65536 -t 10 ' + tags], stdout=log, stderr=log)
        try:
            time.sleep(1.5)
            check(dest / 'conditions-before-swipes.txt')
            start_wall = device_time()
            for attempt in range(4):
                if args.project_window:
                    confirm_project('swipe-' + str(attempt + 1))
                guard['guarded_input'](lambda: hdc('shell', *swipe), args.device, swipe, target=pid, defer=True)
            end_wall = device_time()
            if 'OH_LADYBIRD_INPUT_GUARD' in os.environ:
                guard['request']('settle', device=args.device)
            after_input = check(dest / 'conditions-after-swipes.txt', after_input=True)
            if proc.wait(timeout=60):
                raise RuntimeError('hitrace 采集失败')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            event['returnCode'] = proc.returncode
    sync_pattern = re.compile(r'([0-9]+[.][0-9]+): tracing_mark_write: trace_event_clock_sync: realtime_ts=([0-9]+)')
    with trace.open() as stream:
        sync = next((match for line in stream if (match := sync_pattern.search(line))), None)
    if sync is None:
        raise RuntimeError('轨迹中缺少设备实时时钟同步点')
    offset = float(sync[1]) - int(sync[2]) / 1000
    start, end = start_wall + offset, end_wall + offset
    if not start < end <= float(sync[1]):
        raise RuntimeError('滑动区间超出录制窗口')
    output = dest / 'present.json'
    subprocess.run([sys.executable, str(Path(__file__).with_name('analyze-present-fences.py')), '--node', node, '--trace', str(trace), '--output', str(output), '--interval', str(start), str(end)], check=True)
    summary = json.loads(output.read_bytes())
    frames = summary.pop('frames')
    summary.update(pid=pid, surface=surface, start=start, end=end, refreshHz=sorted({frame['refreshHz'] for frame in frames}))
    if args.project_window:
        confirm_project('end')
        summary.update(projectWindow=args.project_window, windowName=root_name)
    if after_input is not None:
        summary['conditionsAfterSwipes'] = after_input
    if args.frame_ids and args.browser == 'ladybird':
        subprocess.run([sys.executable, str(Path(__file__).parent / 'scroll-ab/frame_chain.py'), str(trace),
                        '--pid', str(pid), '--interval', str(start), str(end), '--output', str(dest/'frame-chain.json')], check=True)
    summary['intervalFps'] = sum(start <= frame['waitEndSeconds'] <= end for frame in frames) / (end - start)
    (dest/'summary.json').write_text(json.dumps(summary, indent=2))
    print(summary)
    return 0


if __name__=='__main__':raise SystemExit(main())
