"""Profile the two frozen d8ecca134 scroll captures without accessing a device."""
import argparse
import collections
import importlib.util
import json
import re
import statistics
from pathlib import Path


def summary(values):
    ordered = sorted(values)
    return dict(n=len(values), medianMs=round(statistics.median(ordered), 3),
                p95Ms=round(ordered[int(.95 * (len(ordered) - 1))], 3))


def profile(path, node, producer, receiver_prefix, queue_id):
    spec = importlib.util.spec_from_file_location('fences', Path(__file__).with_name('analyze-present-fences.py'))
    fences = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fences)
    present = fences.analyze(path, node)
    if not present['valid']:
        raise ValueError(f'Insufficient matched present fences for {node}')
    frames = present.pop('frames')
    stacks = collections.defaultdict(list)
    samples = collections.defaultdict(list)
    owners = collections.defaultdict(collections.Counter)
    pending = {}
    received = {}
    half_period_comparisons = []
    flush_end = None
    release = {}
    qt_callback = None
    event = re.compile(r'^\s*(.+?-\d+)\s+\(\s*(\d+)\).*? (\d+\.\d+): tracing_mark_write: ([BE])\|\d+\|([^|]*)')
    for line in path.open():
        match = event.match(line)
        if not match:
            continue
        thread, pid, stamp, kind, name = match.groups()
        stamp = float(stamp) * 1000
        if kind == 'E':
            if stacks[thread]:
                start, metric = stacks[thread].pop()
                if metric:
                    samples[metric].append(stamp - start)
                    owners[metric][pid + '/' + thread] += 1
                if metric == 'producerFlush':
                    flush_end = stamp
            continue
        name = name.removeprefix('H:')
        metric = None
        if pid == '1952' and thread.startswith('OS_IPC_'):
            if name.startswith(receiver_prefix) and name.endswith('_RequestNextVSync'):
                stream = name.removesuffix('_RequestNextVSync')
                if stream in received and stream not in pending:
                    samples['receiveToNextRequest'].append(stamp - received[stream])
                    if flush_end is not None and received[stream] <= flush_end <= stamp:
                        samples['flushEndToNextRequest'].append(stamp - flush_end)
                pending[stream] = stamp if stream not in pending else None
                metric = 'requestVsyncIpcHandler'
            elif name.startswith('FlushBuffer name:') and f' queueId: {queue_id} ' in name:
                metric = 'flushIpcHandler'
        if pid == producer:
            if name.startswith('ReceiveVsync name:' + receiver_prefix):
                stream = name.split('name:', 1)[1].split()[0]
                start = pending.pop(stream, None)
                if start is not None:
                    wait = stamp - start
                    samples['requestToReceive'].append(wait)
                    deadline = re.search(r' now:(\d+) expectedEnd: (\d+)', name)
                    if deadline:
                        half_period_ms = (int(deadline[2]) - int(deadline[1])) / 2_000_000
                        if half_period_ms > 0:
                            half_period_comparisons.append(wait > half_period_ms)
                if stream in received:
                    samples['callbackPeriod'].append(stamp - received[stream])
                received[stream] = stamp
                if receiver_prefix == '__qt_vsync_':
                    qt_callback = stamp
            elif name.startswith('Release Fence ') and name.endswith(' has signaled'):
                release[thread] = stamp
            elif name == 'NativeWindowFlushBuffer':
                metric = 'producerFlush'
                if thread in release:
                    signaled = release.pop(thread)
                    samples['releaseToFlushStart'].append(stamp - signaled)
                    if qt_callback is not None and qt_callback <= signaled and thread.startswith('QtMainThread-'):
                        samples['qtCallbackToReleaseSignaled'].append(signaled - qt_callback)
                        qt_callback = None
            elif name.startswith('vkQueueSubmit'):
                metric = 'vkSubmit'
        if pid == '1952' and name in ('RenderFrame', 'DoDirectComposition'):
            metric = name
        stacks[thread].append((stamp, metric))
    return dict(present=present, vsyncSteps=dict(collections.Counter(b['vsync'] - a['vsync'] for a, b in zip(frames, frames[1:]))),
                refreshHz=dict(collections.Counter(frame['refreshHz'] for frame in frames)),
                waitsOverHalfAdvertisedPeriod=sum(half_period_comparisons), comparedWaits=len(half_period_comparisons),
                stages={key: summary(values) for key, values in sorted(samples.items())},
                completedScopesByPidThread=dict(owners))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture_root', type=Path)
    root = parser.parse_args().capture_root
    captures = [('scroll-ladybird-trace', 265931490066467, '61917', '__qt_vsync_', 8383776162162),
                ('scroll-system-probe', 253102422753652, '59052', 'NWeb_59052', 8383776162159)]
    print(json.dumps({name: profile(root / name / 'trace.txt', node, pid, receiver, queue_id)
                      for name, node, pid, receiver, queue_id in captures}, indent=2))
