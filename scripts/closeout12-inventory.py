"""只读取既有验收回执和本机进程表，向 stdout 打印恢复核查记录。"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import runpy
import shlex
import subprocess


root = Path(__file__).resolve().parents[1]
build = root / 'build'
helpers = runpy.run_path(str(root / 'scripts/collect-settings-restore.py'))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--tmp-list', type=Path, help='持有人导出的完整 tmp 列表，末行为 READ_OK')
parser.add_argument('--forward-list', type=Path, help='持有人导出的完整转发表，末行为 READ_OK')
args = parser.parse_args()
refs = {}


def ref(path):
    key = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    refs[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return key


def load(path):
    return json.loads(path.read_text())


def baseline(path, parse):
    return dict(value=parse(path), source=ref(path))


def listeners():
    raw = subprocess.check_output(['lsof', '-nP', '-iTCP', '-sTCP:LISTEN', '-Fpn'], text=True)
    ports = {}
    for line in raw.splitlines():
        if line.startswith('p'):
            pid = line[1:]
        elif line.startswith('n'):
            ports.setdefault(pid, []).append(line[1:])
    items = []
    for pid, names in ports.items():
        process = subprocess.run(['ps', '-ww', '-p', pid, '-o', 'args='], capture_output=True, text=True)
        if process.returncode or not any(name in process.stdout for name in
                ('scripts/', 'http.server', 'serve-browser-acceptance.py')):
            continue
        files = subprocess.run(['lsof', '-nP', '-a', '-p', pid, '-d', 'cwd,1,2', '-Ffn'],
                               text=True, capture_output=True)
        paths = dict(re.findall(r'^f([^\n]+)\nn([^\n]+)', files.stdout, re.M))
        cwd = Path(paths.get('cwd', '/')).resolve()
        if not cwd.is_relative_to(root):
            continue
        argv = shlex.split(process.stdout.strip())
        entry = next((a for a in argv[1:] if a.endswith('.py') and (cwd / a).resolve().is_relative_to(root / 'scripts')), None)
        if not entry and ('-m' not in argv or 'http.server' not in argv):
            continue
        evidence = {fd: value for fd, value in paths.items() if value.startswith(str(root) + '/')}
        items.append(dict(pid=int(pid), endpoints=names, cwd=str(cwd), argv=argv, files=evidence,
                          disposition='本机采样时在监听，保留并由该轮负责人交接'))
    return items


final = build / 'accept-final-d8ecca134-device'
close = build / 'accept-closeout-11'
device = load(final / 'conditions.json')['device']
if load(final / 'conditions.json')['model'] != 'HAD-W32':
    raise ValueError('型号回执不匹配')
record = dict(asOf=datetime.now().astimezone().isoformat(), device=device, identity=ref(final / 'conditions.json'),
              scope='主机历史及本机瞬时监听；当前设备状态待持有人独立回读')
record['original'] = dict(foreground=baseline(build / 'accept-foreground-original.txt', helpers['focus']),
    power=baseline(build / 'accept-power-settings-before.json', helpers['policy']),
    volume=baseline(close / '0047-bench/volume/original.json', helpers['audio']),
    volumeCorroboration=[ref(final / 'audio-before-readonly.txt'), ref(final / 'audio-routes-readonly.txt')])
record['protected'] = dict(installedBefore=ref(build / 'accept-d8ecca134-device/installed-before.txt'),
    systemBrowser=ref(build / 'accept-d8ecca134-device/system-browser-bundle.txt'),
    originalWindows=ref(build / 'accept-foreground-original.txt'), imeForwardBefore=ref(final / 'ime/forward-before.txt'))
tmp = helpers['inventory'](args.tmp_list) if args.tmp_list else None
forward = helpers['inventory'](args.forward_list) if args.forward_list else None
record['operatorCaptures'] = [ref(path.resolve()) for path in (args.tmp_list, args.forward_list) if path]
sessions = []
for path in [build / 'device-batch-media-normal-1/recovery.json', *sorted(close.glob('*/recovery.json'))]:
    value = load(path)
    if value.get('device') != device:
        continue
    row = {k: value[k] for k in ('reader', 'forward', 'active', 'finished', 'volume_restored') if k in value}
    row['journal'] = ref(path)
    reader = value.get('reader')
    if reader:
        if not re.fullmatch('/data/local/tmp/media-read-[0-9a-f]{32}', reader):
            row['readerDisposition'] = '未识别命名，保护'
        else:
            row['readerPresentInExport'] = None if tmp is None else Path(reader).name in tmp
            if (path.parent / 'audio-read').is_file():
                row['hostReader'] = ref(path.parent / 'audio-read')
    address = value.get('forward')
    if address and re.fullmatch(r'tcp:\d+', address):
        row['exactReverseInExport'] = None if forward is None else any(line.split() ==
            [device, address, address, '[Reverse]'] for line in forward)
    audio = path.parent / 'volume'
    for field in ('original', 'restored'):
        if (audio / (field + '.json')).exists():
            row[field] = baseline(audio / (field + '.json'), helpers['audio'])
    sessions.append(row)
record['sessions'] = sessions
record['observedWindows'] = []
for who in ('1-ladybird', '1-system'):
    folder = final / 'navigation-0045-same-window' / who
    shot = folder / 'windows.txt'
    window = helpers['focus'](shot)
    row = next(line.split() for line in shot.read_text().splitlines() if line.startswith(window['name'] + ' ')
               and line.split()[3] == str(window['windowId']))
    record['observedWindows'].append(dict(**window, pid=int(row[2]), observed=ref(shot),
        start=ref(folder / 'start.txt'), page=ref(folder / 'screen-gate-1.json')))
record['localPagePorts'] = {}
folders = [final, build / 'accept-0045-device', build / 'speedometer-ipc0047-five',
           build / 'cold-start-2in1-verified', build / 'device-batch-mirror-python-pair5',
           build / 'device-batch-normal-regression', *(Path(root / s['journal']).parent for s in sessions)]
for folder in folders:
    for path in sorted(folder.rglob('*.json')):
        if path.stat().st_size > 500000:
            continue
        for port in re.findall(r'127\.0\.0\.1:(\d{4,5})/', path.read_text(errors='replace')):
            if port not in record['localPagePorts']:
                record['localPagePorts'][port] = ref(path)
record['priorUsbSession'] = {name: ref(build / 'pc-20261117-0206' / name) for name in
    ('ports-before.txt', 'ports-owned.txt', 'ports-final.txt', 'cleanup-correction.json', 'host-cleanup-final.json')}
record['hostListeners'] = listeners()
record['sourceSHA256'] = refs
print(json.dumps(record, ensure_ascii=False, indent=2))
