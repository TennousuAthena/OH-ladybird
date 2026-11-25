"""Join OHOS LB12 counter records without substituting adjacent bitmap IDs."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
import re
import statistics
from pathlib import Path


MARK = re.compile(r'(\d+\.\d+): tracing_mark_write:\s*C\|(\d+)\|(?:H:)?LB12/(\d+)/(\d+)/(\d+)\|(-?\d+)(?:\||\s|$)')


@dataclass(frozen=True)
class Event:
    time: float
    pid: int
    stage: int
    context: int
    related: int
    identity: int


def events(lines):
    for line in lines:
        match = MARK.search(line)
        if match:
            yield Event(float(match[1]), *map(int, match.groups()[1:]))


def spread(values):
    values = sorted(values)
    return dict(n=len(values), median=statistics.median(values), p95=values[math.ceil(.95 * len(values)) - 1],
                min=values[0], max=values[-1])


def analyze(lines, browser_pid, interval=None):
    frames = defaultdict(lambda: defaultdict(list))
    recordings = defaultdict(lambda: defaultdict(list))
    sent = defaultdict(list)
    received = defaultdict(list)
    clocks = defaultdict(list)
    stats = defaultdict(list)
    counts = Counter()
    rows = []
    counted_list_segments = set()
    associated = defaultdict(set)
    for event in events(lines):
        if event.stage in (20, 21):
            recordings[event.pid, event.identity][event.stage].append(event)
        elif event.stage == 22:
            sent[event.context, event.related].append(event)
        elif event.stage == 23:
            received[event.pid, event.context, event.related].append(event)
        elif event.stage in (30, 31):
            if event.pid == browser_pid:
                clocks[event.context].append(event)
        else:
            frames[event.identity][event.stage].append(event)
    requests = {}
    callbacks = {}
    for receiver, ticks in clocks.items():
        ticks.sort(key=lambda e: e.time)
        pending = []
        for tick in ticks:
            if tick.stage == 30:
                requests.setdefault((receiver, tick.identity), []).append(tick)
                pending.append(tick)
            else:
                if len(pending) == 1:
                    callbacks[receiver, pending[0].identity] = tick
                else:
                    counts['unpairedCallbacks'] += 1
                pending.clear()
    for identity, stages in frames.items():
        def one(stage):
            group = stages.get(stage, [])
            return group[0] if len(group) == 1 else None
        publish, receipt, qt = one(27), one(1), one(29)
        if stages.get(28):
            counts['cancelled'] += 1
        if not qt or qt.pid != browser_pid or not receipt or qt.related != receipt.related:
            counts['noUniqueTargetReceipt'] += 1
            continue
        if interval and not interval[0] <= receipt.time <= interval[1]:
            continue
        if not publish or (publish.context, publish.related) != (receipt.context, receipt.related):
            counts['missingOrAmbiguousPublish'] += 1
            continue
        row = dict(frameId=identity, browserPid=browser_pid, compositorPid=publish.pid,
                   context=receipt.context, bitmap=receipt.related, ms={})
        rows.append(row)
        def segment(name, start, end):
            if start and end and end.time >= start.time:
                value = round((end.time - start.time) * 1000, 6)
                row['ms'][name] = value
                if name in ('webRecord', 'displayListSendToReceive'):
                    key = (name, start.pid, start.identity, start.time, end.time)
                    if key in counted_list_segments:
                        return
                    counted_list_segments.add(key)
                stats[name].append(value)
        for stage in (24, 25, 26):
            if one(stage) and (one(stage).pid != publish.pid or one(stage).context != publish.context):
                counts['conflictingCompositor'] += 1
                break
        else:
            raster = one(24)
            segment('rasterPrepare', raster, one(25))
            segment('submit', one(25), one(26))
            segment('submittedToPublish', one(26), publish)
            if raster:
                row['displayList'] = raster.related
                dl_key = (raster.context, raster.related)
                arrivals = [e for e in received[publish.pid, *dl_key] if e.time <= raster.time]
                sends = [e for e in sent[dl_key] if e.time <= raster.time]
                if len(sends) == len(arrivals) == 1 and sends[0].time <= arrivals[0].time:
                    post, arrival = sends[0], arrivals[0]
                    row.update(webPid=post.pid, recordingId=post.identity)
                    rec = recordings[post.pid, post.identity]
                    if len(rec[20]) == len(rec[21]) == 1 and rec[21][0].time <= post.time:
                        segment('webRecord', rec[20][0], rec[21][0])
                    segment('displayListSendToReceive', post, arrival)
                else:
                    counts['listOutsideTraceOrAmbiguous'] += 1
        segment('bitmapSendToReceive', publish, receipt)
        def ui(stage):
            event = one(stage)
            return event if event and event.pid == browser_pid else None
        handoff = one(32)
        if handoff and handoff.pid == receipt.pid and handoff.related == receipt.related:
            segment('hubReceiptToAccept', receipt, handoff)
            segment('hubSendToQtReceive', handoff, qt)
        segment('receiptToPaint', qt, ui(2))
        segment('qtPaint', ui(2), ui(3))
        segment('paintToFlushQueue', ui(3), ui(4))
        segment('surfaceWork', ui(5), ui(9))
        segment('pixelCopy', ui(6), ui(7))
        if any(stages.get(stage) for stage in (10, 11, 12)):
            counts['supersededOrSkipped'] += 1
        window, serial, flushed = ui(13), ui(14), ui(9)
        if window and serial:
            associated[window.related, serial.related].add(identity)
        if not window or not serial or not flushed or flushed.context or stages.get(12):
            counts['noUniqueSuccessfulFlush'] += 1
            continue
        receiver = window.related
        row.update(receiver=receiver, requestSerial=serial.related)
        key = (receiver, serial.related)
        candidates = requests.get(key, [])
        if len(candidates) == 1:
            request = candidates[0]
            segment('nativeRequestToCallback', request, callbacks.get(key))
            segment('callbackToSurface', callbacks.get(key), ui(5))
            if ui(2):
                value = round((request.time - ui(2).time) * 1000, 6)
                row['ms']['requestMinusPaintStart'] = value
                stats['requestMinusPaintStart'].append(value)
        following = next((e for e in clocks[receiver] if e.stage == 30 and e.time >= flushed.time), None)
        segment('flushReturnToNextNativeRequest', flushed, following)
    by_request = defaultdict(list)
    for row in rows:
        if 'receiver' in row:
            by_request[row['receiver'], row['requestSerial']].append(row)
    for row in rows:
        receiver = row.get('receiver')
        stages = frames[row['frameId']]
        if receiver is None or len(stages[9]) != 1:
            continue
        start = stages[9][0].time
        following = next((tick for tick in clocks[receiver] if tick.stage == 30 and tick.time >= start), None)
        if not following:
            continue
        matches = by_request[receiver, following.identity]
        if len(matches) != 1 or len(associated[receiver, following.identity]) != 1:
            counts['nextRequestWithoutUniqueFrame'] += 1
            continue
        next_frame = matches[0]
        row['nextRequestFrameId'] = next_frame['frameId']
        next_stages = frames[next_frame['frameId']]
        pieces = []
        for name, first, last in [('raster', 24, 25), ('submit', 25, 26), ('submitToPublish', 26, 27),
                                  ('bitmapDelivery', 27, 1), ('hubDispatch', 1, 32), ('hubToQt', 32, 29),
                                  ('waitForPaint', 29, 2), ('paint', 2, 3)]:
            if len(next_stages[first]) != 1 or len(next_stages[last]) != 1:
                continue
            left = max(start, next_stages[first][0].time)
            right = min(following.time, next_stages[last][0].time)
            if right > left:
                pieces.append((left, right, name))
        covered = 0
        end = start
        for left, right, name in sorted(pieces):
            if right > max(end, left):
                duration = right - max(end, left)
                row.setdefault('gapOverlapMs', {})[name] = round(duration * 1000, 6)
                covered += duration
                end = right
        row['gapUncoveredMs'] = round(max(0, following.time - start - covered) * 1000, 6)
        stats['gapUncovered'].append(row['gapUncoveredMs'])
    return dict(browserPid=browser_pid, joined=len(rows), exclusions=dict(counts),
                segmentsMs={key: spread(values) for key, values in stats.items()}, frames=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace', type=Path)
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--interval', nargs=2, type=float)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.trace.open() as stream:
        report = analyze(stream, args.pid, args.interval)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False))
    required = {'rasterPrepare', 'bitmapSendToReceive', 'hubSendToQtReceive', 'qtPaint',
                'surfaceWork', 'nativeRequestToCallback', 'flushReturnToNextNativeRequest'}
    return 0 if required.issubset(report['segmentsMs']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
