#!/usr/bin/env python3
"""Match archived command intervals to candidate power log line numbers offline."""
import argparse
import bisect
import json
import re
from pathlib import Path


def replay(root, power, device):
    events = []
    for path in sorted(root.rglob('command-timing.jsonl')):
        for number, line in enumerate(path.read_text().splitlines(), 1):
            row = json.loads(line)
            if row['device'] != device:
                continue
            if 'receipt' in row and not (path.parent / row['receipt']).is_file():
                raise ValueError(f'{path}:{number} 回执缺失')
            events.append((row, str(path.relative_to(root)), number))
    if not events:
        raise ValueError('未找到指定设备的命令时序')
    anchors = [row for row, _, _ in events if 'deviceEpochMs' in row and not row['hdcFail']]
    samples = []
    with power.open(errors='replace') as stream:
        for number, line in enumerate(stream, 1):
            match = re.match(r'^([0-9]{10})[.]([0-9]{3})\s', line)
            if match:
                samples.append((int(match[1] + match[2]) * 1_000_000, number))
    if not samples:
        raise ValueError('日志缺少设备 epoch 毫秒时间戳')
    samples.sort()
    times = [timestamp for timestamp, _ in samples]
    for row, path, number in sorted(events, key=lambda entry: entry[0]['hostMonotonicStartNs']):
        start, end = row['hostMonotonicStartNs'], row['hostMonotonicEndNs']
        result = dict(timeline=path, line=number, commandType=row['commandType'], durationNs=end-start)
        if anchors:
            anchor = min(anchors, key=lambda item: abs(item['hostMonotonicStartNs'] - start))
            epoch = anchor['deviceEpochMs'] * 1_000_000
            low = epoch + start - anchor['hostMonotonicEndNs']
            high = epoch + 999_999 + end - anchor['hostMonotonicStartNs']
            first = bisect.bisect_left(times, low - 999_999)
            last = bisect.bisect_right(times, high)
            result.update(deviceEpochRangeNs=[low, high], anchorEpochMs=anchor['deviceEpochMs'],
                          anchorDistanceNs=abs(start-anchor['hostMonotonicStartNs']),
                          candidatePowerLines=[line for _, line in samples[first:last]])
        else:
            result['missing'] = 'device-clock'
        yield result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('power_log', type=Path)
    parser.add_argument('--device', required=True)
    args = parser.parse_args()
    for event in replay(args.archive, args.power_log, args.device):
        print(json.dumps(event, ensure_ascii=False))
