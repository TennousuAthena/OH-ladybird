"""离线重放 #64 默认态模拟器的应用 Surface 呈现链。"""

import json
from pathlib import Path
import re
import runpy
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
analyze = runpy.run_path(str(ROOT / 'scripts/analyze-present-fences.py'))['analyze']


def replay(directory):
    def read(name):
        return json.loads((directory / name).read_bytes())

    case = read('case.json')
    loader = read('loader.json')
    result = read('result.json')
    assert case['runId'] == result['runId'] == loader['diagnosticRunId']
    assert case['url'] == loader['initialUrl'] and loader['periodicSnapshotsEnabled'] is False
    assert result['trusted'] and result['fixture'] == 'scroll-frames-v1' and result['samples'] == 180
    begin, end = result['begin'], result['end']
    assert (begin['frame'], begin['y'], end['frame'], end['y']) == (30, 480, 210, 3360)
    assert abs((end['wallMs'] - begin['wallMs']) - (end['monotonicMs'] - begin['monotonicMs'])) <= 4
    window = read('button.json')['window'][0]
    trace = (directory / 'samples.trace').read_text()
    ((anchor, wall),) = re.findall(r' ([0-9.]+): tracing_mark_write: trace_event_clock_sync: realtime_ts=([0-9]+)', trace)
    lower, upper = [float(anchor) + (point['wallMs'] - int(wall)) / 1000 for point in (begin, end)]
    stamps = re.findall(r' ([0-9.]+): sched_switch:', trace)
    assert float(stamps[0]) <= lower < upper <= float(stamps[-1])

    groups = {}
    pattern = r'UpdateUifirstNodes: Id\[([0-9]+)\] name\[([^]]+)\] FLId\[([0-9]+)\]'
    for node, name, group in re.findall(pattern, trace):
        groups.setdefault(group, set()).add((int(node), name))
    nodes = {node for members in groups.values()
             if any(name == f'WindowScene_ladybird{window}' for _, name in members)
             for node, name in members if name == 'Surface' and node >> 32 == loader['pid']}
    (surface,) = nodes

    names = {}
    for tid, tgid, comm, previous in re.findall(r'-([0-9]+) +[(] *([0-9]+)[)] +.*?sched_switch: prev_comm=(.*?) prev_pid=([0-9]+)', trace):
        if tid == previous:
            names.setdefault((tid, tgid), set()).add(comm)

    def recover_name(match):
        tid, tgid = match.groups()
        seen = names.get((tid, tgid), set())
        if len(seen) == 1 and seen <= {'CompThread_0', 'PresentFence_0'}:
            return f'{next(iter(seen))}-{tid} ({tgid})'
        return match[0]

    normalized = re.sub(r'<[.][.][.]>-([0-9]+) +[(] *([0-9]+)[)]', recover_name, trace)
    with tempfile.TemporaryDirectory() as temporary:
        copy = Path(temporary) / 'named.trace'
        copy.write_text(normalized)
        receipt = analyze(copy, surface, lower, upper)
    assert receipt['valid'] and receipt['acquired'] == receipt['matched']
    count = sum(lower <= frame['waitEndSeconds'] < upper for frame in receipt['frames'])
    return dict(runId=case['runId'], window=window, presentedInWindow=count,
                intervalFps=count / (upper - lower), **receipt)


if __name__ == '__main__':
    print(json.dumps([replay(Path(directory)) for directory in sys.argv[1:]], indent=2))
