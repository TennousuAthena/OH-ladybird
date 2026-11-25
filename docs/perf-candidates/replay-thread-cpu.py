"""Read the archived pair decisions and integrate QtMainThread on-CPU intervals."""

import argparse
import json
import re
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import median


SWITCH = re.compile(rb'-(\d+)\s+\(\s*([\d-]+)\)\s+\[(\d+)\]\s+\S+\s+(\d+\.\d+): sched_switch: prev_comm=(.*?) prev_pid=(\d+) .*? next_pid=(\d+) ')
SYNC = re.compile(rb' (\d+\.\d+): tracing_mark_write: trace_event_clock_sync: realtime_ts=(\d+)')


def read(path):
    return json.loads(path.read_bytes())


def arm_cpu(folder, run_id, hap):
    case, loader, result, roles = [read(folder / (key + '.json')) for key in ('case', 'loader', 'result', 'roles')]
    browser, = [int(pid) for pid, role in roles.items() if role == 'Browser']
    assert browser == int(loader['pid']) and loader['periodicSnapshotsEnabled'] is False
    assert case['sha256'] == hap and case['url'] == loader['initialUrl']
    assert run_id == case['runId'] == loader['diagnosticRunId'] == result['runId']
    assert result['trusted'] and [result[key]['frame'] for key in ('begin', 'end')] == [30, 210]
    trace = (folder / 'samples.trace').read_bytes()
    clock, wall = SYNC.findall(trace)[-1]
    begin, end = [int(Decimal(clock.decode()) * 10**9) + (result[key]['wallMs'] - int(wall)) * 10**6 for key in ('begin', 'end')]
    assert end > begin
    previous, coverage, qt = {}, Counter(), Counter()
    for line in trace.splitlines():
        if b': sched_switch:' not in line:
            continue
        task, group, core, clock, name, prev, nxt = SWITCH.search(line).groups()
        stamp = int(Decimal(clock.decode()) * 10**9)
        if core in previous:
            start, running = previous[core]
            assert stamp >= start
            span = min(end, stamp) - max(begin, start)
            if span > 0:
                assert running == prev == task
                coverage[core] += span
                if prev != b'0':
                    assert group.isdigit()
                    if int(group) == browser and name == b'QtMainThread':
                        qt[int(prev)] += span
        previous[core] = stamp, nxt
    assert len(coverage) == 4 and set(coverage.values()) == {end - begin}
    (tid, elapsed), = qt.items()
    return elapsed / 10**6, elapsed * 1000 / (end - begin), browser, tid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=Path, help='build/paint65-ab/pair-sources.json')
    args = parser.parse_args()
    if not __debug__:
        parser.error('requires assertion checks')
    index = read(args.index)
    roots = [(args.index.parent / path).resolve() for path in (index['original'], *index['retries'])]
    with zipfile.ZipFile(Path(__file__).with_name('65-window-edge-evidence.zip')) as archive:
        report = json.loads(archive.read('pair-replay.json'))
    assert report['complete'] and report['validPairs'] == 10
    selected = {(row['pair'], Path(row['source']).name) for row in report['pairs']}
    attempts = report['attempts']
    assert len(selected) == 10 and len(attempts) == 12
    groups, seen = [], set()
    print('| 对 | 顺序 | 批次 | 入选 | A CPU-ms | B CPU-ms | B−A CPU-ms | A / B CPU-ms/s | B−A CPU-ms/s |')
    print('|---:|:---:|---|---|---:|---:|---:|---:|---:|')
    for row in attempts:
        number, order = row['pair'], row['order']
        root, = [root for root in roots if root.name == Path(row['source']).name]
        valid = (number, root.name) in selected
        assert valid == ('error' not in row)
        assert ''.join(item['variant'] for item in row['originals']) == order
        metrics = {}
        for item in row['originals']:
            variant = item['variant']
            assert item['runId'] not in seen
            seen.add(item['runId'])
            folder = root / Path(item['directory']).parent.name / 'scroll'
            metrics[variant] = arm_cpu(folder, item['runId'], read(root / 'manifest.json')[variant]['sha256'])
        first, second = metrics['A'], metrics['B']
        delta, rate = second[0] - first[0], second[1] - first[1]
        if valid:
            groups.append((order, delta, rate))
        print(f'| {number:02} | {order} | {root.name[4:]} | {"是" if valid else "否"} | {first[0]:.3f} | {second[0]:.3f} | {delta:+.3f} | {first[1]:.3f} / {second[1]:.3f} | {rate:+.3f} |')
    assert Counter(order for order, _, _ in groups) == {'AB': 5, 'BA': 5} and len(seen) == 24
    print('\n| 入选组 | B 较低 / 对数 | 配对差 CPU-ms 中位 [最小, 最大] | 配对差 CPU-ms/s 中位 [最小, 最大] |')
    print('|---|---:|---:|---:|')
    for order in ('AB', 'BA', '全部'):
        rows = [r for r in groups if order in (r[0], '全部')]
        stats = []
        for field in (1, 2):
            values = [r[field] for r in rows]
            stats.append(f'{median(values):+.3f} [{min(values):+.3f}, {max(values):+.3f}]')
        print(f'| {order} | {sum(r[1] < 0 for r in rows)} / {len(rows)} | {stats[0]} | {stats[1]} |')


if __name__ == '__main__':
    main()
