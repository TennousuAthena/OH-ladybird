"""Verify archived perf records and print ranks within each observed role."""

import csv
import gzip
import hashlib
import io
import json
import re
import struct
import zipfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

from rank import rank


with zipfile.ZipFile(Path(__file__).with_name('compare-053222.zip')) as archive:
    case, loader, result, window, roles = [json.loads(archive.read(name + '.json')) for name in
                                         ('case', 'loader', 'result', 'sample-window', 'attached')]
    assert case['runId'] == result['runId'] == loader['diagnosticRunId'] == window['runId']
    assert loader['initialUrl'] == case['url'] and loader['periodicSnapshotsEnabled'] is False
    assert result['trusted'] and [result[k]['frame'] for k in ('begin', 'end')] == [30, 210]
    sync, wall = re.search(rb' (\d+\.\d+): .*realtime_ts=(\d+)', archive.read('clock.txt')).groups()
    bounds = [int(Decimal(sync.decode()) * 10**9) + (result[k]['wallMs'] - int(wall)) * 10**6 for k in ('begin', 'end')]
    assert bounds == [window['windowBeginNs'], window['windowEndNs']]
    for path, digest in json.loads(archive.read('inputs.json')).items():
        if Path(path).name in archive.namelist():
            assert hashlib.sha256(archive.read(Path(path).name)).hexdigest() == digest
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(archive.read('samples.tsv.gz')).decode()), delimiter='\t'))
    for pid, role in roles.items():
        records = [row for row in rows if row['pid'] == pid]
        assert all(row['role'] == role for row in records)
        ticks = []
        for stage in ('pre', 'post', 'after-solo'):
            stat = re.search(rf'^{pid} \(.*\) (.+)$', archive.read(stage + '.txt').decode(), re.M)
            ticks.append(stat[1].split()[19])
        assert len(set(ticks)) == 1
        log = archive.read(f'hiperf-{pid}.txt')
        if pid == '4316':
            assert not records and f'samples-{pid}.perf' not in archive.namelist()
            assert b'Operation not permitted' in log and b'create mmap fail' in log
            assert b'Sample records: 0, Non sample records: 1407' in archive.read('solo-4316.txt')
            print(pid, 'mmap EPERM; solo captured; starttime', *ticks)
            continue
        data = archive.read(f'samples-{pid}.perf')
        pos, size = struct.unpack_from('<QQ', data, 40)
        end = pos + size
        samples = Counter()
        while pos < end:
            kind, _, size = struct.unpack_from('<IHH', data, pos)
            assert 8 <= size <= end - pos
            if kind == 9:
                _, pc, pair, stamp, _, _, _, period = struct.unpack_from('<8Q', data, pos + 8)
                assert pair & 0xffffffff == int(pid)
                samples[pc, pair >> 32, stamp, period] += 1
            pos += size
        assert samples == Counter((int(r['pc'], 16), int(r['tid']), int(r['stamp']), int(r['period'])) for r in records)
        assert all((r['window'] == '1') == (bounds[0] <= int(r['stamp']) < bounds[1]) for r in records)
        assert len(records) == window['fullSamplesByPid'][pid] and b'Sample lost: 0, Non sample lost: 0' in log
    for role, expected in window['windowSamplesByRole'].items():
        selected = [r for r in rows if r['window'] == '1' and r['role'] == role]
        assert len(selected) == expected
        ranked = rank(selected, lambda row: row['function'])
        threshold = ranked[min(2, len(ranked) - 1)][1][1]
        print(role, len(selected), [(name, count) for name, (count, weight) in ranked if weight >= threshold])
