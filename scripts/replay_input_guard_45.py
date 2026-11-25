"""Offline comparison on the 32 indexed event pairs. No device or scoring entry point."""
import hashlib
import json
from pathlib import Path
import subprocess

from input_guard import Ledger


ROOT = Path(__file__).resolve().parents[1]
REVISION = '05c265e7459d75e865d8ca092bc7be9187abf207'


class CandidateLedger(Ledger):
    @staticmethod
    def delayed_in_window(row, stamp):
        if row['args'][0] != 'click':
            return Ledger.delayed_in_window(row, stamp)
        if not row['inject'] or row['inject'][0][0] != 'down':
            return False
        return (999 <= stamp - row['inject'][0][2] <= 1010 and
                986 <= stamp - row['pulses'][0][2] <= 1005)


def fields(record):
    timestamp, pid, tid, _, tag, message = record['line'].split(maxsplit=5)
    seconds, millis = timestamp.split('.')
    assert len(millis) == 3
    return int(seconds)*1000 + int(millis), pid, tid, tag.removesuffix(':'), message


def match(ledger_type, records, packet, start, end, down, first, second):
    ledger = ledger_type(lambda: record['hostNs'])
    ledger.begin(packet['command'], packet['target'], start)
    for record in records:
        if record.get('packet', {}).get('action') == 'end':
            ledger.end(end)
        if record['kind'] != 'system':
            continue
        event = fields(record)
        try:
            ledger.event(*event)
        except InterruptedError as error:
            if record is not second or 'USER_ACTIVITY' not in str(error):
                raise
            return False
        ledger.check_first_pulses(event[0])
    row, = ledger.pending
    assert row['inject'][0][:3] == ['down', fields(down)[1], fields(down)[0]]
    assert row['pulses'] == [[pid, tid, stamp] for stamp, pid, tid, _, _ in map(fields, (first, second))]
    return True


def main():
    index = subprocess.check_output(['git', 'show', REVISION+':docs/had-input-guard.md'], cwd=ROOT, text=True)
    seen = set()
    hashes = {}
    print('| # | 原件目录 | 按下/首播/迟发（行） | 登记输入 | 首播−按下 | A | B | 旧 | 候选 | 历史 settled |')
    print('|---:|---|---|---|---:|---:|---:|---|---|---|')
    for line in index.split('**逐输入索引。**')[1].splitlines():
        if not line.startswith(('| H/', '| build/')):
            continue
        path, lines, kind, expected_a, expected_b, settled = [cell.strip() for cell in line.strip('|').split('|')]
        raw = (ROOT / path.replace('H/', 'build/acceptance-24-holder/', 1) / 'events.jsonl').read_bytes()
        hashes[path] = hashlib.sha256(raw).hexdigest()
        records = [json.loads(item) for item in raw.splitlines()]
        indices = [int(number)-1 for number in lines.split(',')]
        down, first, second = [records[index] for index in indices]
        down_ms, first_ms, second_ms = [fields(item)[0] for item in (down, first, second)]
        begin = max(i for i in range(min(indices)) if records[i].get('packet', {}).get('action') == 'begin')
        packet = records[begin]['packet']
        segment = records[begin+1:indices[-1]+1]
        assert not any(item.get('packet', {}).get('action') == 'begin' for item in segment)
        clock, = [item for item in records[:begin] if item['kind'] == 'clock']
        receipts = [row for item in records if item['kind'] == 'settled' for row in item['inputs']
                    if row['inject'][0][2] == down_ms]
        assert len(receipts) == int(settled == '有')
        registered = [item for item in segment if item['kind'] == 'registered']
        if registered:
            registration, = registered
            assert (registration['command'], registration['target']) == (packet['command'], packet['target'])
            start = registration['deviceStartMs']
        elif receipts:
            start = receipts[0]['start']
        else:
            start = records[begin]['hostNs']//1_000_000 + clock['low']
        ends = [item for item in segment if item.get('packet', {}).get('action') == 'end']
        end = None
        if receipts:
            end = receipts[0]['end']
        elif ends:
            end = ends[0]['hostNs']//1_000_000 + clock['high']
        identity = (packet['device'], fields(down)[:3], fields(first)[:3], fields(second)[:3])
        assert identity not in seen
        seen.add(identity)
        lag, delay_a, delay_b = first_ms-down_ms, second_ms-down_ms, second_ms-first_ms
        assert (delay_a, delay_b, packet['command'][2]) == (int(expected_a), int(expected_b), kind)
        old, candidate = ['合' if match(policy, segment, packet, start, end, down, first, second) else '拒'
                          for policy in (Ledger, CandidateLedger)]
        label = ' '.join(packet['command'][2:]) if kind == 'keyEvent' else kind
        print(f'| {len(seen)} | {path} | {lines} | {label} | {lag} | {delay_a} | {delay_b} | {old} | {candidate} | {settled} |')
    assert len(seen) == 32
    manifest = ''.join(f'{digest}  {path}/events.jsonl\n' for path, digest in sorted(hashes.items()))
    fingerprint = hashlib.sha256(manifest.encode()).hexdigest()
    assert fingerprint == 'a8dba307e661af58adaca00b0aae51d6da80a52ab7f979bcec7a268865e41f86'
    print(f'\n{len(hashes)} 份原件指纹（按表内目录排序，SHA-256） {fingerprint}')


if __name__ == '__main__':
    main()
