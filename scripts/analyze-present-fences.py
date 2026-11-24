#!/usr/bin/env python3
import argparse
import json
import re
import statistics
from pathlib import Path


def analyze(path, node, start=None, end=None):
    target = 'surfaceHandler(id: ' + str(node) + ') AcquireBuffer success'
    acquired = {}
    commits = {}
    compositor = {}
    fences = {}
    waiting = {}
    signals = {}
    event = re.compile(r'^\s*(\S+)\s+\([^)]*\)\s+\[\d+\]\s+\S+\s+([0-9.]+): tracing_mark_write: (.*)')
    for line in path.open(errors='replace'):
        if target not in line and 'CompThread_0-' not in line and 'PresentFence_0-' not in line:
            continue
        match = event.match(line)
        if not match: continue
        thread, stamp, mark = match.groups()
        if target in mark:
            acquire = re.search(r'acquireTimeStamp = (\d+).*seq = (\d+)', mark)
            if acquire and (start is None or start <= float(stamp) <= end):
                acquired[int(acquire[1])] = int(acquire[2])
        elif thread.startswith('CompThread_0-'):
            if 'H:CommitLayers rate:' in mark:
                commit = re.search(r'rate:(\d+),now:(\d+),vsyncId:(\d+)',mark)
                if commit:
                    rate, timestamp, vsync = map(int, commit.groups())
                    compositor[thread] = [vsync, None]
                    commits[timestamp] = (rate, vsync)
            elif 'H:PresentFence_0 ' in mark and thread in compositor:
                compositor[thread][1] = int(mark.split('H:PresentFence_0 ')[1].split('|')[0])
            elif 'H:RecordPresentFd vsyncId:' in mark and thread in compositor:
                current, fence = compositor[thread]
                if current == int(mark.split('vsyncId:')[1].split(',')[0]) and fence is not None:
                    fences[current] = fence
        elif thread.startswith('PresentFence_0-'):
            if 'H:Waiting for PresentFence_0 ' in mark:
                waiting[thread] = [int(mark.split('H:Waiting for PresentFence_0 ')[1].split('|')[0]), 1]
            elif thread in waiting:
                if mark.startswith('B|'): waiting[thread][1] += 1
                elif mark.startswith('E|'):
                    waiting[thread][1] -= 1
                    if waiting[thread][1] == 0:
                        signals[waiting.pop(thread)[0]] = float(stamp)
    frames = []
    for timestamp, buffer in sorted(acquired.items()):
        if timestamp not in commits: continue
        rate, vsync = commits[timestamp]
        fence = fences.get(vsync)
        if fence in signals:
            frames.append(dict(acquireNs=timestamp, buffer=buffer, vsync=vsync, refreshHz=rate, fence=fence, waitEndSeconds=signals[fence]))
    result = dict(node=node, acquired=len(acquired), matched=len(frames), frames=frames)
    if len(frames) > 1:
        intervals = [(b['waitEndSeconds']-a['waitEndSeconds'])*1000 for a,b in zip(frames,frames[1:])]
        if min(intervals) <= 0: raise ValueError('呈现栅栏时间未单调递增')
        result.update(fps=1000/statistics.mean(intervals),p50Ms=statistics.median(intervals),p95Ms=sorted(intervals)[int(.95*(len(intervals)-1))],over33ms=sum(t>33.33 for t in intervals),over66ms=sum(t>66.67 for t in intervals))
    result['valid'] = len(frames) >= 10 and len(frames) >= .95 * len(acquired)
    return result


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description='按表面节点、缓冲区取得时间、合成 vsync 和栅栏编号关联真实显示提交')
    parser.add_argument('--trace',type=Path,required=True)
    parser.add_argument('--node',type=int,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--interval', nargs=2, type=float, metavar=('START', 'END'))
    args=parser.parse_args()
    result=analyze(args.trace,args.node,*(args.interval or ()))
    args.output.write_text(json.dumps(result,indent=2))
    print({k:v for k,v in result.items() if k!='frames'})
    raise SystemExit(0 if result['valid'] else 1)
