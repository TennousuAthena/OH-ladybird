#!/usr/bin/env python3
"""Join sampled frames through compositor, Qt raster paint and native window submission."""
import argparse
import json
import math
from pathlib import Path


def distribution(values):
    if not values:
        return {'samples': 0}
    ordered = sorted(values)
    return {'samples': len(values), 'meanMs': sum(values) / len(values) / 1e6,
            'p50Ms': ordered[math.ceil(len(values) * .50) - 1] / 1e6,
            'p95Ms': ordered[math.ceil(len(values) * .95) - 1] / 1e6,
            'maxMs': ordered[-1] / 1e6}


def analyze(data, pid, compositor_pids):
    errors = []
    def require(condition, message):
        if not condition:
            errors.append(message)
    require(data.get('schemaVersion') == 1 and data.get('pid') == pid, 'Wrong schema or browser PID')
    require(data.get('enabled') is True and data.get('clock') == 'CLOCK_MONOTONIC', 'Wrong clock or disabled trace')
    require(data.get('warmupEndNs', 0) > 0 and data.get('sampleStride') == 30
            and data.get('sampleLimit') == 24, 'Unexpected sampling policy')
    require(data.get('capacityDrops') == 0, 'Trace capacity exceeded')
    frames, receipts, events = data.get('compositorFrames', []), data.get('receipts', []), data.get('events', [])
    require(len(frames) <= 256 and len(receipts) <= 24 and len(events) <= 4096, 'Unbounded records')
    def key(item):
        return (item['compositorPid'], item['context'], item['bitmap'], item['occurrence'])
    by_key, by_token = {}, {}
    for frame in frames:
        identity = key(frame)
        require(identity not in by_key, 'Duplicate compositor sample')
        require(frame['compositorPid'] in compositor_pids, 'Unverified compositor generation')
        times = [frame[n] for n in ('beginNs', 'preparedNs', 'submittedNs', 'publishNs')]
        require(times[0] > 0 and times == sorted(times), 'Non-monotonic compositor timestamps')
        require(frame['publishNs'] >= data['warmupEndNs'] and frame['occurrence'] % 30 == 0,
                'Compositor sample outside policy')
        by_key[identity] = frame
    for receipt in receipts:
        require(receipt['token'] not in by_token and receipt['token'] > 0, 'Duplicate receipt token')
        require(receipt['compositorPid'] in compositor_pids and receipt['receiptNs'] >= data['warmupEndNs']
                and receipt['occurrence'] % 30 == 0, 'Receipt outside policy')
        by_token[receipt['token']] = []
    for event in events:
        require(event['token'] in by_token and 1 <= event['stage'] <= 12 and event['ns'] > 0,
                'Invalid event token or stage')
        if event['token'] in by_token:
            by_token[event['token']].append(event)
    rows, complete = [], []
    segments = {n: [] for n in ('prepare', 'synchronousSubmit', 'completionQueue', 'ipc', 'qtPaintQueue',
        'qtPaint', 'qtFlushQueue', 'windowRefreshWait', 'nativeBufferAcquire', 'nativeCopy', 'nativeSubmit', 'total')}
    for receipt in receipts:
        row = dict(receipt)
        frame = by_key.get(key(receipt))
        if frame is None:
            # Receipt and publication can straddle warmup. Keep it visible.
            row['result'] = 'unmatched'; rows.append(row); continue
        row.update(frame)
        require(receipt['receiptNs'] >= frame['publishNs'], 'Receipt predates matching publication')
        token_events = sorted(by_token[receipt['token']], key=lambda e: e['ns'])
        require(any(e['stage'] == 1 and e['ns'] == receipt['receiptNs'] for e in token_events), 'Missing receipt event')
        chain, cursor = {}, receipt['receiptNs']
        for stage in range(2, 10):
            found = next((e for e in token_events if e['stage'] == stage and e['ns'] >= cursor), None)
            if found is None:
                break
            chain[stage] = found; cursor = found['ns']
        if len(chain) != 8:
            superseded = [e['stage'] for e in token_events if e['stage'] in (10, 11, 12)]
            row['result'] = 'superseded' if superseded else 'incomplete'
            row['terminalStages'] = superseded
            row['observedStages'] = [e['stage'] for e in token_events]
            rows.append(row); continue
        # A newer accepted frame may have replaced this one before copying.
        require(not any(e['stage'] in (10, 11, 12) and e['ns'] < chain[8]['ns']
                        for e in token_events), 'Submitted sample superseded before submission')
        require(chain[7]['aux'] > 0 and chain[8]['status'] == 0, 'No successful native copy/submission')
        points = [frame['beginNs'], frame['preparedNs'], frame['submittedNs'], frame['publishNs'],
                  receipt['receiptNs']] + [chain[s]['ns'] for s in range(2, 9)]
        names = list(segments)[:-1]
        values = dict(zip(names, (b - a for a, b in zip(points, points[1:]))))
        values['total'] = points[-1] - points[0]
        for name, value in values.items():
            require(value >= 0, 'Negative segment duration'); segments[name].append(value)
        row.update({'result': 'submitted', 'segmentsNs': values, 'copiedBytes': chain[7]['aux'],
                    'usedContiguousCopy': chain[7]['status'] == 1,
                    'nativeSubmissionNs': chain[8]['ns'], 'nativeOperationStartNs': chain[5]['ns']})
        rows.append(row); complete.append(row)
    counts = {n: sum(r['result'] == n for r in rows) for n in ('submitted', 'unmatched', 'superseded', 'incomplete')}
    require(counts['submitted'] >= 12, 'Fewer than twelve joined native submissions')
    require(counts['unmatched'] <= 2 and counts['incomplete'] == 0, 'Unexplained missing samples')
    operations = {r['nativeOperationStartNs']: r['copiedBytes'] for r in complete}
    return {'passed': not errors, 'errors': errors, 'counts': counts, 'segments': {n: distribution(v) for n, v in segments.items()},
            'sampledNativeOperations': len(operations), 'sampledCopiedBytes': sum(operations.values()), 'frames': rows,
            'scope': 'Every 30th publication per context/bitmap after warmup, at most 24 samples; joined by verified compositor PID, context, bitmap and publication occurrence. CLOCK_MONOTONIC CPU wall time through successful NativeWindowFlushBuffer; not physical display, input-to-photon, JS/layout time, GPU timestamps or screen FPS. Segment distributions use submitted samples only; superseded samples remain separate.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--compositor-pid', type=int, action='append', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = analyze(json.loads(args.input.read_text()), args.pid, set(args.compositor_pid))
    args.output.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('passed', 'errors', 'counts', 'segments')}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
