import argparse
import hashlib
import json
import re
import struct
import subprocess
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--llvm', type=Path, help='使用冻结 ELF 重建符号表')
parser.add_argument('--chains', action='store_true')
parser.add_argument('--mode', choices=('fp', 'dwarf'), default='fp')
args = parser.parse_args()
archive = zipfile.ZipFile(here / (args.mode + '.zip'))


def receipt(name):
    return json.loads(archive.read(name + '.json'))


window, result, loader = map(receipt, ['sample-window', 'result', 'loader'])
assert window['runId'] == result['runId'] == loader['diagnosticRunId']
assert result['trusted'] and loader['periodicSnapshotsEnabled'] is False
sync = re.search(r'([0-9.]+): .*realtime_ts=([0-9]+)', archive.read('sync.txt').decode())
limits = [int(Decimal(sync[1]) * 10**9) + (result[key]['wallMs'] - int(sync[2])) * 10**6 for key in ('begin', 'end')]
assert limits == [window['windowBeginNs'], window['windowEndNs']]
pid = int(loader['pid'])
assert receipt('attached')[str(pid)] == 'Browser'
dump = archive.read(f'dump-{pid}.txt').decode()
tid = int(re.search(rf'pid {pid}, tid (\d+), comm QtMainThread\b', dump)[1])
raw = archive.read(f'samples-{pid}.perf')
pos, size = struct.unpack_from('<QQ', raw, 40)
end = pos + size
records = {}
maps = defaultdict(list)
while pos < end:
    kind, misc, length = struct.unpack_from('<IHH', raw, pos)
    assert length >= 8 and pos + length <= end
    body = raw[pos + 8:pos + length]
    pos += length
    if kind == 10:
        owner, _, base, span, offset = struct.unpack_from('<IIQQQ', body)
        if owner == pid:
            module = Path(body[64:].split(bytes(1))[0].decode()).name
            maps[module].append((base, base + span, offset))
    if kind == 9:
        _, ip, owner, thread, stamp, _, _, _, period, count = struct.unpack_from('<QQII6Q', body)
        assert owner == pid and stamp not in records
        assert body[72 + count * 8:] == (bytes(16) if args.mode == 'dwarf' else b'')
        records[stamp] = (thread, ip, period, struct.unpack_from(f'<{count}Q', body, 72))

identity = json.loads((here.parent / 'hiperf-64/identity.json').read_bytes())
missing = defaultdict(set)
rows = []
for block in dump.split('record sample:')[1:]:
    block = block.split('\nrecord ')[0]
    stamp = int(re.search(r'\n  time (\d+)', block)[1])
    thread, ip, period, chain = records[stamp]
    if thread != tid or not limits[0] <= stamp < limits[1]:
        continue
    assert ('sample_type: 0x133e7' if args.mode == 'dwarf' else 'sample_type: 0x103e7') in block
    assert chain == tuple(int(value, 16) for value in re.findall(r'^    (0x[0-9a-f]+)(?: <[^>]+>)?$', block, re.M))
    frames = []
    pcs = []
    for addr, label, path in re.findall(r'^  \d+:(0x\w+) : (.+)@(.+):\d+$', block, re.M):
        pc = int(addr, 16)
        pcs.append(pc)
        module = Path(path).name
        known = re.fullmatch(r'(.+)\[0x\w+:(0x\w+)\]\[\+(0x\w+)\]', label)
        if known:
            symbol = known[1]
            vma = int(known[2], 16) + int(known[3], 16)
        else:
            symbol = None
            vma = int(label.rsplit('+', 1)[1], 16)
        ident = identity.get('normal/' + module)
        if ident:
            assert ident['hap'] == window['sha256']
            offsets = {pc - base + offset for base, stop, offset in maps[module] if base <= pc < stop}
            assert any(low <= off < low + size and off - low + addr == vma
                       for off in offsets for low, addr, size in ident['executable'])
            if not symbol:
                missing[module].add(vma)
        frames.append((module, vma, symbol))
    assert pcs[0] == ip and pcs == [pc for pc in chain if pc and pc < 0xfffffffffffff000]
    rows.append((stamp, period, frames))

assert sorted(stamp for stamp, _, _ in rows) == sorted(
    stamp for stamp, (thread, *_) in records.items() if thread == tid and limits[0] <= stamp < limits[1])
catalog_path = here / ('dwarf-symbols.json' if args.mode == 'dwarf' else 'symbols.json')
if args.llvm:
    catalog = {}
    for module, addresses in sorted(missing.items()):
        ident = identity['normal/' + module]
        if ident['source'] == 'HAP member':
            continue
        source = Path(ident['source'])
        assert re.search(r'filePath:[^\n]*/' + re.escape(module) + r'\n(?:[^\n]*\n){3}    buildId:\x27' + ident['buildId'], dump)
        with source.open('rb') as stream:
            for (offset, _, size), digest in zip(ident['executable'], ident['execSHA256']):
                stream.seek(offset)
                assert hashlib.sha256(stream.read(size)).hexdigest() == digest
        listing = subprocess.check_output([args.llvm / 'llvm-nm', '-nSC', '--defined-only', source], text=True)
        for start, size, symbol in re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [tTwW] (.+)$', listing, re.M):
            for addr in addresses:
                if int(start, 16) <= addr < int(start, 16) + int(size, 16):
                    catalog[f'{module}+{addr:#x}'] = symbol
    catalog_path.write_text(json.dumps(catalog, indent=2, sort_keys=True) + '\n')
else:
    catalog = json.loads(catalog_path.read_bytes())

counts = Counter()
weights = Counter()
for stamp, period, frames in rows:
    names = [name or catalog.get(f'{module}+{addr:#x}', f'{module}+{addr:#x}') for module, addr, name in frames]
    leaf = names[0].split('(')[0]
    if leaf not in ('memcpy', 'qt_memfill32'):
        continue
    caller = names[1].split('(')[0] if len(names) > 1 else 'unknown'
    operation = next((name.split('(')[0] for name in names if any(name.startswith(key) for key in
                      ('QOhosPlatformBackingStore::flushImmediate', 'WebContentView::paintEvent',
                       'QRasterBackingStore::beginPaint', 'Ladybird::BrowserWindow::paintEvent',
                       'Ladybird::WebContentView::paintEvent'))), 'unknown')
    key = (leaf, caller, operation, len(frames))
    counts[key] += 1
    weights[key] += period
    if args.chains:
        print(stamp, period, ' ← '.join(names))
print('Browser 全段 / 页面窗 / QtMainThread 页面窗', len(records),
      sum(limits[0] <= stamp < limits[1] for stamp in records), len(rows))
for key, count in sorted(counts.items()):
    print(*key, count, weights[key], sep='\t')
