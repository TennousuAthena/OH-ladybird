import csv
import gzip
import hashlib
import io
import json
import re
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from functools import cache
from bisect import bisect_right
from collections import Counter

profile, release, llvm, output = map(Path, sys.argv[1:5])
output.mkdir(parents=True, exist_ok=True)
temp = tempfile.TemporaryDirectory()
rows, identities, inputs = [], {}, {}


def read(path):
    return json.loads(path.read_bytes())


def tool(name, *args, stdin=None):
    return subprocess.check_output([llvm/name, *args], input=stdin, text=True)


def segments(path):
    with path.open('rb') as stream:
        header = stream.read(64)
        assert header[:6] == bytes.fromhex('7f454c460201')
        stream.seek(struct.unpack_from('<Q', header, 32)[0])
        loads = []
        for index in range(struct.unpack_from('<H', header, 56)[0]):
            kind, flags, offset, address, _, size, _, _ = struct.unpack('<II6Q', stream.read(56))
            if kind == 1 and flags & 1:
                loads.append((offset, address, size))
        hashes = []
        for offset, _, size in loads:
            stream.seek(offset)
            hashes.append(hashlib.sha256(stream.read(size)).hexdigest())
    return loads, hashes


@cache
def check_hap(path, digest):
    with Path(path).open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == digest


@cache
def library(variant, name):
    identity = read(profile/variant/'identity.json')
    preset = release/'pair'/identity['preset']
    with zipfile.ZipFile(identity['hap']) as archive:
        data = archive.read('libs/arm64-v8a/'+name)
    packed = Path(temp.name)/(variant+'-'+name)
    packed.write_bytes(data)
    loads, hashes = segments(packed)
    candidates = list((preset/'native').rglob(name))
    if name.startswith('libQt6') or name=='libqohos.so':
        qt = re.search(r'^Qt6Gui_DIR:PATH=(.*?)/qt-ohos-6.12.0/',(preset/'hap/CMakeCache.txt').read_text(),re.M)[1]
        qt_dir = 'plugins/platforms' if name=='libqohos.so' else 'lib'
        candidates.insert(0,Path(qt)/'build/qt-ohos'/qt_dir/name)
    if name == 'libskia.so':
        candidates.insert(0, Path('.local/build')/('skia-ohos-gles' if variant=='gpu' else 'skia-ohos')/name)
    source = next((p for p in candidates if p.is_file() and segments(p)==(loads,hashes)),packed)
    def build_id(path):
        match = re.search(r'Build ID: ([0-9a-f]+)',tool('llvm-readelf','-n',path))
        return match[1] if match else ''
    bid = build_id(packed)
    assert build_id(source)==bid
    identities[variant+'/'+name] = dict(hap=identity['sha256'], memberSHA256=hashlib.sha256(data).hexdigest(), buildId=bid, executable=loads, execSHA256=hashes, source=str(source) if source!=packed else 'HAP member')
    return loads,source,bid


def collect(folder):
    variant = folder.parent.name
    identity,case,result = [read(p) for p in (folder.parent/'identity.json',folder/'case.json',folder/'result.json')]
    suite = case['suite']
    assert folder.name==suite or (folder.name=='compare' and suite=='scroll')
    assert case['runId']==result['runId'] and case['sha256']==identity['sha256']==read(profile/variant/'identity.json')['sha256']
    check_hap(identity['hap'],identity['sha256'])
    loader=read(folder/'loader.json'); window=read(folder/'sample-window.json')
    assert loader['periodicSnapshotsEnabled'] is False and case['appArgs']==['--diagnostic-run-id='+case['runId'],case['url']]
    assert case['url']==loader['initialUrl']
    assert window['runId']==loader['diagnosticRunId']==case['runId'] and window['traceCoversWindow'] and window['clock']=='monotonic'
    attached=read(folder/'attached.json');assert attached[str(loader['pid'])]=='Browser'
    reference={(int(r['monotonic_ns']),int(r['tid']),int(r['ip'],16)) for r in csv.DictReader((folder/'window-samples.tsv').read_text().splitlines(),delimiter=chr(9))}
    if suite=='scroll':
        assert result['trusted'] and result['samples']==180 and [result[k]['frame'] for k in ('begin','end')]==[30,210]
        wall=[result[k]['wallMs'] for k in ('begin','end')]
    else:
        assert result['valid'] and len(result['details'])==8 and all(set(item['tests'])=={suite} for item in result['details'])
        wall=[result['startMs'],result['endMs']]
    monotonic, realtime = re.findall(r' ([0-9.]+): tracing_mark_write: trace_event_clock_sync: realtime_ts=([0-9]+)',(folder/'samples.trace').read_text(errors='replace'))[-1]
    assert [round(float(monotonic)*1e9)+(stamp-int(realtime))*1000000 for stamp in wall]==[window['windowBeginNs'],window['windowEndNs']]
    for item in ['attached.json','case.json','loader.json','result.json','sample-window.json','window-samples.tsv','samples.trace']:
        path=folder/item
        with path.open('rb') as stream:
            inputs[str(path)]=hashlib.file_digest(stream,'sha256').hexdigest()
    for pid,role in read(folder/'attached.json').items():
        raw,dump,report = [folder/f'{prefix}-{pid}.{ext}' for prefix,ext in [('samples','perf'),('dump','txt'),('report','txt')]]
        if not raw.exists():
            failure=folder/f'hiperf-{pid}.txt'
            assert not report.exists() and pid not in window['fullSamplesByPid'] and 'failed' in failure.read_text()
            inputs[str(failure)]=hashlib.sha256(failure.read_bytes()).hexdigest()
            continue
        for path in (raw,dump,report):
            inputs[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
        data,text = raw.read_bytes(),dump.read_text()
        attr=struct.unpack_from('<Q',data,24)[0]
        assert data[:8]==b'PERFILE2' and struct.unpack_from('<Q',data,attr+24)[0]==0x103c7
        frames = iter(re.findall(r'^  01:0x([0-9a-f]+) : (.*)@(.+):[0-9]+ *$',text,re.M))
        bids = {}
        for block in text.split('    filePath:')[1:]:
            match=re.search("buildId:'([^']+)'",block.split('fileid:')[0]); bids[block.splitlines()[0]]=match[1] if match else ''
        maps,periods,threads=[],[],{}
        per_leaf = Counter()
        pos,length=struct.unpack_from('<QQ',data,40);end=pos+length
        while pos<end:
            kind,_,size=struct.unpack_from('<IHH',data,pos); assert size>=8
            body=data[pos+8:pos+size];pos+=size
            if kind==3:
                thread=struct.unpack_from('<I',body,4)[0];threads[thread]=body[8:].split(bytes(1))[0].decode(errors='replace')
            if kind==10:
                owner,_,start,span,offset=struct.unpack_from('<IIQQQ',body)
                maps.append((owner,start,span,offset,body[64:].split(bytes(1))[0].decode(errors='replace')))
            if kind!=9:
                continue
            _,pc,pair,stamp,_,_,_,period=struct.unpack('<8Q',body)
            owner,tid=pair & 0xffffffff,pair >> 32
            ip,label,path=next(frames);assert int(ip,16)==pc and owner==int(pid)
            periods.append(period);name=Path(path).name
            per_leaf[(tid,path,label.split('[0x')[0])] += period
            inside=window['windowBeginNs']<=stamp<window['windowEndNs']
            if inside:
                reference.remove((stamp,tid,pc))
            row=dict(run=folder.parts[-3],variant=variant,suite=suite,pid=pid,tid=tid,role=role,pc=hex(pc),period=period,dso=name,mapStart='',mapOffset='',fileOffset='',vma='',device=label.split('[0x')[0],function='',status='')
            row.update(stamp=stamp,thread=threads.get(tid,''),window=int(inside))
            if '/bundle/libs/' in path:
                loads,_,bid=library(variant,name)
                assert not bids.get(path) or bids[path]==bid
                for mapped,start,span,offset,mapped_path in reversed(maps):
                    if mapped==owner and path==mapped_path and start<=pc<start+span:
                        fileoff=pc-start+offset
                        vma,=[addr+fileoff-off for off,addr,length in loads if off<=fileoff<off+length]
                        if '[0x' in label:
                            base,delta = re.findall('0x([0-9a-f]+)',label.rsplit('[0x',1)[1])
                            assert int(base,16)+int(delta,16)==vma
                        else:
                            assert int(label.rsplit('+0x',1)[1],16)==vma
                        row.update(mapStart=hex(start),mapOffset=hex(offset),fileOffset=hex(fileoff),vma=hex(vma));break
                assert row['vma'],(path,hex(pc))
            elif '[0x' in label:
                row.update(function=row['device'],status='device')
            else:
                row.update(function=name,status='unresolved')
            rows.append(row)
        summary=report.read_text()
        assert '--clockid monotonic' in summary
        reported=Counter()
        for line in summary.splitlines():
            parts=line.split()
            if not parts or not parts[0].endswith('%'):
                continue
            match=re.search(' '+pid+' +([0-9]+) +([^ ]+) +(.+)$',line)
            reported[int(match[1]),match[2],match[3].strip()] += int(parts[1])
        assert per_leaf==reported,(report,(per_leaf-reported).most_common(2),(reported-per_leaf).most_common(2))
        assert next(frames,None) is None and len(periods)==int(re.search(r'Samples Count: ([0-9]+)',summary)[1])
        assert sum(periods)==int(re.search(r'Event Count: ([0-9]+)',summary)[1])
    assert not reference


directories=sys.argv[5:]
assert directories and len({Path(d).resolve() for d in directories})==len(directories)
for directory in directories:
    collect(Path(directory))

for key in identities:
    variant,name=key.split('/')
    selected=[r for r in rows if r['variant']==variant and r['dso']==name and r['vma']]
    _,source,_=library(variant,name)
    addresses=sorted({r['vma'] for r in selected},key=lambda x:int(x,16))
    decoded=tool('llvm-symbolizer','--no-inlines','--obj='+str(source),stdin=chr(10).join(addresses)+chr(10)).strip().split(chr(10)*2)
    assert len(decoded)==len(addresses)
    names=dict(zip(addresses,[x.splitlines()[0] for x in decoded]))
    nm=tool('llvm-nm','-n','-S',source)
    symbols=[(int(a,16),int(s,16),n) for a,s,n in re.findall(r'^([0-9a-f]+) +([0-9a-f]+) +[tTWw] +(.+)$',nm,re.M)]
    spans=sorted((a,s) for a,s,n in symbols if s)
    js_start=next((a for a,s,n in symbols if n=='js_interpreter'),0)
    js_labels=[a for a,s,n in symbols if js_start and a>=js_start and n.startswith('asm_handler_')]
    js_end=next((a for a,s,n in symbols if js_start and a>js_start and s and not n.startswith('asm_handler_')),js_start)
    starts=[a for a,_ in spans]
    for row in selected:
        addr=int(row['vma'],16);index=bisect_right(starts,addr)-1
        if index>=0 and addr<starts[index]+spans[index][1] and names[row['vma']]!='??':
            row.update(function=names[row['vma']],status='elf+nm')
        elif js_labels and js_start<=addr<min(js_end,max(js_labels)) and names[row['vma']].startswith('asm_handler_'):
            row.update(function='LibJS asm interpreter / '+names[row['vma']],status='assembly-family')
        elif '+0x' not in row['device'] and row['device']:
            row.update(function=row['device'],status='device')
        else:
            row.update(function=name,status='unresolved')

with gzip.GzipFile(str(output/'samples.tsv.gz'),'wb',mtime=0) as compressed, io.TextIOWrapper(compressed) as stream:
    writer=csv.DictWriter(stream,rows[0],delimiter=chr(9));writer.writeheader();writer.writerows(rows)
(output/'identity.json').write_text(json.dumps(identities,indent=2)+chr(10))
(output/'inputs.json').write_text(json.dumps(inputs,indent=2)+chr(10))
