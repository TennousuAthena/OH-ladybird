"""Collect serial arms for the final performance report, or replay their native receipts offline."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import sys
import threading
import time
import uuid
from http.server import HTTPServer
from urllib.parse import parse_qs, urlsplit

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
MEDIA = SCRIPTS / 'media-measure'
sys.path.insert(0, str(MEDIA))
from serve import server
from volume import write_record

stats = runpy.run_path(str(SCRIPTS / 'summarize-final-performance.py'))
quiet = runpy.run_path(str(MEDIA / 'quiet-browserbench.py'))
input_guard = runpy.run_path(str(SCRIPTS / 'input_guard.py'))
mirror = runpy.run_path(str(ROOT / 'benchmarks/offline-navigation/serve.py'))
read, require = stats['read'], stats['require']
CASES = [case for case in stats['CASES'] if not case.startswith('pss-')]


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def workload(case, args):
    files = [ROOT / 'probes/browser/benchmark-launcher.html']
    if case in stats['BENCH']:
        source = args.source
        quiet['preflight'](source, [case])
        tree = quiet['SUPPORTED_TREES'][case]
        files = [SCRIPTS / 'browserbench-launcher.html', SCRIPTS / 'browserbench-result.js', SCRIPTS / 'prepare-browserbench-run.py']
        if case == 'Speedometer3.1' and getattr(args, 'warm_project', None):
            files.append(SCRIPTS/'warm_speedometer.py')
            if getattr(args, 'audited_no_audio', False):
                files.extend([MEDIA/'audited_speedometer.py', SCRIPTS/'renderer_guard.py'])
        return hashlib.sha256((tree + ''.join(map(digest, files))).encode()).hexdigest()
    if case.startswith('mirror-'):
        mirror['load_assets']()
        files.append(ROOT / 'benchmarks/offline-navigation/SHA256SUMS')
    elif case == 'fps':
        files.append(ROOT / 'probes/browser/navigation-comparison.html')
    elif case == 'cold':
        return hashlib.sha256(runpy.run_path(str(MEDIA / 'cold-start.py'))['PAGE']).hexdigest()
    else:
        files = [MEDIA / 'media.html', args.samples / (case.split('-')[1] + '.mp4')]
    return hashlib.sha256(''.join(map(digest, files)).encode()).hexdigest()


@contextlib.contextmanager
def serving(http):
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    try:
        yield http.server_port
    finally:
        http.shutdown()
        thread.join()
        http.server_close()


def collect(case, browser, arm, args, log):
    out = arm / 'capture'
    def invoke(script, *flags, action=None):
        command = [sys.executable, script, *([action] if action else []), '--device', args.device, *map(str, flags)]
        inherited = bool(os.environ.get('OH_LADYBIRD_INPUT_GUARD'))
        if inherited:
            input_guard['request']('checkpoint', device=args.device)
        else:
            command = [sys.executable, SCRIPTS/'run-input-guard.py', '--device', args.device, '--hdc', args.hdc,
                       '--output', arm/'input-guard', '--', *command]
        subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=True)
        if inherited:
            input_guard['request']('checkpoint', device=args.device)
    if case == 'cold':
        invoke(MEDIA/'cold-start.py', '--pairs', 1, '--browser', browser, '--output-dir', out, '--hdc', args.hdc)
        return out/'summary.json'
    if case.startswith('video-'):
        _, codec, mode = case.split('-')
        selected = mode if browser == 'ladybird' else 'system'
        invoke(MEDIA/'suite.py', '--sdk', args.sdk, '--samples', args.samples, '--volume-backend', 'service',
               '--case', codec+'-'+selected, '--output', out, *(['--codec-service', args.codec_service] if args.codec_service else []))
        row, = read(out/'results-summary.json')
        require(row['status'] == 0 and not row['missing'], '单项媒体采集失败')
        return out/row['directory']/'summary.json'
    if case in stats['BENCH']:
        warm_flags = ['--warm-project', args.warm_project] if getattr(args, 'warm_project', None) else []
        if getattr(args, 'audited_no_audio', False):
            input_guard['request']('checkpoint', device=args.device)
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                status = quiet['main'](['run','--device',args.device,'--suite',case,'--browser',browser,'--pairs','1',
                    '--sdk',str(args.sdk),'--source',str(args.source),'--ocr',str(args.ocr),'--volume-backend','service',
                    '--output',str(out),'--warm-project',str(args.warm_project)], audited_source=args.frozen_source)
            input_guard['request']('checkpoint', device=args.device)
            require(status == 0, '无音频基准回执失败')
            return out/case/'summary.json'
        invoke(MEDIA/'quiet-browserbench.py', '--suite', case, '--browser', browser, '--pairs', 1, '--sdk', args.sdk,
               '--source', args.source, '--ocr', args.ocr, '--volume-backend', 'service', '--output', out, *warm_flags, action='run')
        return out/case/'summary.json'
    pages, results = arm/'pages', arm/'results'
    pages.mkdir()
    for name in ('benchmark-launcher.html', 'navigation-comparison.html'):
        shutil.copyfile(ROOT/'probes/browser'/name, pages/name)
    with contextlib.ExitStack() as stack:
        port = stack.enter_context(serving(server(pages, results)))
        if case.startswith('mirror-'):
            http = HTTPServer(('127.0.0.1', 0), mirror['Handler'])
            http.assets, http.results = mirror['load_assets'](), results
            http.origin = f'http://127.0.0.1:{http.server_port}'
            flags = ['--suite','mirror','--mirror',case.split('-')[1],'--mirror-port',stack.enter_context(serving(http)),'--mirror-pss']
        else:
            flags = ['--scroll']
        if getattr(args, 'warm_project', None):
            flags += ['--warm-project', args.warm_project, '--first-pair', read(arm/'begin.json')['pair']]
        invoke(SCRIPTS/'collect-paired-navigation.py', '--hdc', args.hdc, '--browser', browser, '--pairs', 1,
               '--port', port, '--results', results, '--ocr', args.ocr, '--output-dir', out, *flags)
    return out/'summary.json'


def snapshot(args, directory, bundle):
    directory.mkdir()
    def obtain(name, *words):
        result = subprocess.run([args.hdc, '-t', args.device, 'shell', shlex.join(words)], capture_output=True, text=True, timeout=40, check=True)
        raw = result.stdout.strip()
        (directory/name).write_text(raw + '\n')
        require('[Fail]' not in raw + result.stderr, '读取失败 ' + name)
        return raw
    raw = obtain('bundle.txt', 'bm', 'dump', '-n', bundle)
    info = json.loads(raw[raw.index('{'):])
    require(info['name'] == bundle and info['versionName'] and info['updateTime'] > 0, '包身份不完整')
    write_record(directory/'bundle.json', info)
    font_raw = obtain('font.txt', 'param', 'get', 'persist.sys.font_scale_for_user0')
    if font_raw == 'Get parameter "persist.sys.font_scale_for_user0" fail! errNum is:1002!':
        config = obtain('ability-configuration.txt', 'hidumper', '-s', 'AbilityManagerService', '-a', '-a -c')
        scales = set(re.findall(r'"0#ohos\.system\.fontSizeScale"\s*:\s*"([^"]+)"', config))
        require(len(scales) <= 1 and 'ohos.system.' in config, 'AbilityManager 系统配置缺失或字号不唯一')
        font = float(scales.pop()) if scales else 'system-default'
    else:
        font = float(font_raw)
    display = obtain('display.txt', 'hidumper', '-s', 'DisplayManagerService', '-a', '-a')
    rates = set(re.findall(r'^RefreshRate:\s*(\d+(?:\.\d+)?)\s*$', display, re.M))
    require(len(rates) == 1 and (font == 'system-default' or font > 0), '字号或显示刷新率读数不唯一')
    return dict(versionName=info['versionName'], updateTime=info['updateTime'], fontScale=font, refreshHz=float(rates.pop()))


def benchmark_ready(arm, case, source):
    row, = read(source)
    rid = row['runId']
    require(isinstance(rid, str) and re.fullmatch('[0-9a-f]{32}', rid), '基准轮次标识无效')
    path = arm/'capture/pages'/rid/'start-state.json'
    raw = path.read_bytes()
    state = json.loads(raw)
    require(state.get('ready') is True and state.get('runId') == rid and state.get('suite') == case,
            '基准就绪文件与本轮不符')
    return hashlib.sha256(raw).hexdigest()


def derive(archive, arm):
    begin, end = read(arm/'begin.json'), read(arm/'end.json')
    case, side = begin['case'], begin['side']
    bundle = stats['SYSTEM'] if side == 'system' else stats['LADY']
    base = dict(pair=begin['pair'], side=side, startNs=begin['startNs'], endNs=end['endNs'])
    if end.get('error'):
        ids = {path.read_text().strip() for path in arm.glob('capture/**/run-id.txt')}
        for path in arm.glob('capture/**/launch.json'):
            ids.update(parse_qs(urlsplit(read(path).get('url', '')).query).get('run', []))
        source = arm/'capture/summary.json'
        if source.is_file():
            rows = read(source)
            if isinstance(rows, list):
                ids.update(row.get('runId') or urlsplit(row.get('url', '')).path.strip('/') for row in rows)
        ids = {value for value in ids if re.fullmatch('[0-9a-f]{32}', value)}
        return dict(**base, runId=next(iter(ids)) if len(ids) == 1 else None, attemptId=begin['attemptId'],
                    error=end['error'], evidence=str(arm.relative_to(archive)))
    require(begin['observed'] == end['observed'], '采集前后包或显示条件改变')
    source = arm/end['source']
    require(digest(source) == end['sourceSha256'], '原始回执摘要改变')
    data = read(source)
    if case in stats['BENCH'] and begin.get('inputGuardProtocol') == 22:
        require(benchmark_ready(arm, case, source) == end.get('readySha256'), '基准就绪文件摘要改变')
    if case.startswith('video-'):
        folder = source.parent
        directory = folder/bundle
        rid, = parse_qs(urlsplit(read(directory/'launch.json')['url']).query)['run']
        rect = read(directory/'screen-rect.json')
        power = folder.parent/(folder.name+'-conditions-before.txt')
    else:
        row, = data
        if case == 'cold':
            rid = urlsplit(row['url']).path.strip('/')
            power = source.parent/f"{row['pair']}-{bundle}"/'conditions-before.txt'
        else:
            rid = row['runId']
            power = source.parent/f"{row['pair']}-{row['browser']}"/'conditions.txt'
        rect = row['screenRect']
    raw = power.read_text()
    brightness = stats['parse_conditions'](raw, raw, raw, power)['brightness']
    observed = begin['observed']
    conditions = dict(device=begin['device'], power='AC', brightness=brightness, screenRect=rect,
                      refreshHz=observed['refreshHz'], fontScale=observed['fontScale'], workloadSha256=begin['workloadSha256'])
    if (case.startswith('mirror-') or case in ('fps','Speedometer3.1')) and row.get('mirrorProtocol'):
        conditions['mirrorProtocol'] = row['mirrorProtocol']
        conditions['viewport'] = row['viewport']
    if begin.get('audioBatch'):
        batch = archive/'audio-batches'/begin['audioBatch']
        receipt = read(batch/'six-windows.json')
        require(len(receipt['windows']) == 6 and receipt['focus'] in receipt['windows'], '缺少六窗归还凭证')
        protocol = begin.get('audioProtocol', 'audited-no-audio-v1')
        require(case == 'Speedometer3.1' and protocol in ('audited-no-audio-v1','audited-zero-hit-v2')
                and row.get('projectReturned') is True and row.get('audioProtocol') == protocol
                and digest(batch/'source-audit.json') == begin['sourceAuditSha256'], '资源审计或停载回执不符')
        if protocol == 'audited-zero-hit-v2':
            verify_speedometer_guard(batch/'admission', batch/'source-audit.json', begin['device'])
        require(audio_evidence(source, row, batch/'source-audit.json', begin['device']) == end['audioEvidence'], '本轮音频守卫或暂存资源回执有变化')
        conditions['audioProtocol'] = row['audioProtocol']
    entry = dict(**base, source=str(source.relative_to(archive)), sourceSha256=end['sourceSha256'], runId=rid, conditions=conditions,
                 capture=str(arm.relative_to(archive)))
    if side == 'system':
        entry.update(versionName=observed['versionName'], bundleInfo=str((arm/'before/bundle.json').relative_to(archive)))
    else:
        entry.update(hapSha256=begin['hapSha256'], install=begin['install'])
    if case in stats['BENCH']:
        results = arm/'capture/results'
        entry['webReceipt'] = os.path.relpath(results/(rid+'.json'), source.parent)
    elif case.startswith('mirror-'):
        filename = f"{row['page']}-{row['pair']}-{row['browser']}.json"
        entry['webReceipt'] = os.path.relpath(arm/'results'/filename, source.parent)
    return entry


def publish(root, comparator, case, entry):
    directory = root/comparator
    directory.mkdir(exist_ok=True)
    cases = [case, case.replace('mirror-', 'pss-')] if case.startswith('mirror-') else [case]
    for name in cases:
        path = directory/(name+'.json')
        rows = read(path) if path.exists() else []
        key = entry.get('runId') or entry['attemptId']
        matching = [row for row in rows if (row.get('runId') or row.get('attemptId')) == key]
        require(not matching or matching == [entry], '已有运行标识对应不同回执')
        if not matching:
            write_record(path, rows+[entry])


def verify_speedometer_guard(guard, audit, device):
    from renderer_guard import EXPRESSIONS, MARKER, epoch_ns, fast_renderer, identity, pinned_music, proc_identity, renderer, volume_tables
    from audited_speedometer import TREE
    audited = read(audit)
    summary = read(guard/'summary.json')
    require(audited.get('tree') == TREE and audited.get('hits') == [] and audited.get('files')
            and sorted(audited['expressions']) == sorted(EXPRESSIONS)
            and summary.get('ok') is True and summary.get('device') == device and summary.get('mode') == 'audited-zero-hit'
            and summary.get('workload') == 'Speedometer3.1' and summary['auditSha256'] == digest(audit) == digest(guard/'source-audit.json'),
            'Speedometer 审计或守卫身份不符')
    middle = sorted(guard.glob('during-*'))
    require(len(middle) >= 2 and all(path.name == f'during-{index:05d}' for index,path in enumerate(middle,1)), '轮内渲染采样不连续')
    previous = {}
    maximum = dict(host=0, device=0)
    for phase in [guard/'before', *middle, guard/'after']:
        sample = read(phase/'receipt.json')
        require(sample['ok'] is True and sample['phase'] == phase.name, '渲染采样回执无效')
        first, playback, policy, status, cmdline, last = (phase/'sample.bin').read_bytes().split(MARKER)
        require((epoch_ns(first),epoch_ns(last)) == (sample['deviceStartNs'], sample['deviceEndNs']), '设备原始时间戳不符')
        count, music = fast_renderer(playback.decode(), policy.decode())
        require((count,music) == (sample['playbackCount'],sample['renderer']), '原始流与采样清单不符')
        if music:
            proc_identity(str(music['pid']),str(music['uid']),status.decode(),cmdline)
        for clock in maximum:
            start, end = sample[clock+'StartNs'], sample[clock+'EndNs']
            prior_start, prior_end = previous.get(clock,(start,start))
            interval = end-prior_start
            require(prior_end <= start < end and interval == sample[clock+'IntervalNs'] and 0 < interval <= 1_000_000_000, '渲染采样超限或时间戳不符')
            maximum[clock] = max(maximum[clock],interval)
            previous[clock] = start,end
    require(max(maximum.values()) == summary['maxIntervalNs'] and
            read(middle[0]/'receipt.json')['hostEndNs'] <= summary['bodyStartNs'] < summary['bodyEndNs'] <= previous['host'][0], '守卫最大间隔或覆盖范围不符')
    baseline = None
    for name in ('before','after'):
        phase = guard/name
        full = read(phase/'full-receipt.json')
        routes = (phase/'routes.txt').read_text()
        volume_tables((phase/'volume.txt').read_text(),routes)
        require([line.split(':',1)[1].strip() for line in routes.splitlines() if line.startswith('Highest priority output device:')] == [full['priorityOutput']], '路由归档值与原件不符')
        music = renderer((phase/'AudioDistributed-full.txt').read_text(),(phase/'full-policy-streams.txt').read_text())
        require(full['ok'] is True and full['renderer'] == music, '前后全量流核验不符')
        if music:
            pinned_music(music)
            identity(music,(phase/'processes.txt').read_text(),(phase/'full-status.txt').read_text(),(phase/'full-cmdline.bin').read_bytes())
        if name == 'before':
            baseline = music
        else:
            require(music is None or baseline is None or baseline == music, '暂停流前后状态或位置不同')
    for name in ('routes.txt','volume.txt'):
        equal = (guard/'before'/name).read_bytes() == (guard/'after'/name).read_bytes()
        require(summary[name] is equal, '原表与变化记录不符')
    return maximum


def audio_evidence(source, row, audit, device):
    directory = source.parent/(str(row['pair'])+'-'+row['browser'])
    guard = directory/'renderer-guard'
    summary = read(guard/'summary.json')
    details = {}
    if row.get('audioProtocol') == 'audited-zero-hit-v2':
        details['maxIntervalsNs'] = verify_speedometer_guard(guard, audit, device)
        require(read(directory/'staged-audit.json')['hits'] == [], '本轮启动资源有音频命中')
    else:
        require(all(summary.get(key) is True for key in ('ok','routes.txt','volume.txt')), '守卫未确认前中后回执及原表')
        for phase in ('before','during-00001','after'):
            require(read(guard/phase/'receipt.json').get('ok') is True, '渲染流阶段缺少成功回执 '+phase)
    manifest = hashlib.sha256()
    for path in sorted(guard.rglob('*')):
        if path.is_file():
            manifest.update(str(path.relative_to(guard)).encode()+b'\0'+digest(path).encode()+b'\n')
    return dict(stagedSha256=digest(directory/'staged-audit.json'), rendererFilesSha256=manifest.hexdigest(), **details)


def replay(root):
    rebuilt = {}
    incomplete = []
    for journal in sorted((root/'runs').glob('*/*/*/*/begin.json')):
        arm = journal.parent
        begin = read(journal)
        names = [begin['case']]
        if names[0].startswith('mirror-'):
            names.append(names[0].replace('mirror-', 'pss-'))
        for name in names:
            rebuilt.setdefault((begin['against'], name), [])
        if not (arm/'end.json').exists():
            incomplete.append(str(arm.relative_to(root)))
            continue
        try:
            entry = derive(root, arm)
        except stats['INVALID'] as error:
            entry = dict(pair=begin['pair'], side=begin['side'], startNs=begin['startNs'], endNs=read(arm/'end.json')['endNs'],
                         runId=None, attemptId=begin['attemptId'], evidence=str(arm.relative_to(root)), error=str(error))
        for name in names:
            rebuilt[begin['against'], name].append(entry)
    for (comparator, name), entries in rebuilt.items():
        path = root/comparator/(name+'.json')
        path.parent.mkdir(exist_ok=True)
        legacy = [row for row in read(path) if not (row.get('capture') or row.get('evidence', '')).startswith('runs/')] if path.exists() else []
        write_record(path, legacy + sorted(entries, key=lambda e: e['startNs']))
    return incomplete


def acquire(args, root):
    args.hdc = args.sdk/'toolchains/hdc'
    haps = {'final': args.final_hap, '0047': args.baseline_hap}
    hashes = {'final': digest(args.final_hap)}
    haps['return'] = args.return_hap or args.final_hap
    hashes['return'] = digest(haps['return']) if args.return_hap else hashes['final']
    require(hashes['final'] != stats['BASELINE'], '最终包与 0047 相同')
    sides = ('system', '0047') if args.against == 'both' else (args.against,)
    if '0047' in sides:
        hashes['0047'] = digest(args.baseline_hap)
        require(hashes['0047'] == stats['BASELINE'], '0047 包不符')
    cases = list(dict.fromkeys(args.case or CASES))
    if getattr(args, 'warm_project', None) and 'Speedometer3.1' in cases:
        project = args.warm_project
        require(read(project/'session.json')['device'] == args.device and (project/'before-system-windows.txt').is_file(),
                '暖测项目会话或原系统窗口回执缺失')
        lookup = runpy.run_path(str(SCRIPTS/'warm_speedometer.py'))['project_url']
        for browser in ('ladybird','system'):
            lookup(project, browser)
    workloads = {case: workload(case, args) for case in cases}
    proof = read(args.conditions)
    require(proof['device'] == args.device and proof['idleForProject'] is True and proof['keepAwakeVerified'] is True, '持机者的保活记录与目标不符')
    config = dict(device=args.device, finalSha256=hashes['final'])
    if (root/'package.json').exists():
        require(read(root/'package.json') == config, '归档已绑定其他设备或最终包')
    else:
        write_record(root/'package.json', config)
    require(subprocess.check_output([args.hdc, '-t', args.device, 'shell', 'param get const.product.model'], text=True).strip() == 'HAD-W32', '设备型号不符')
    if not getattr(args, 'warm_project', None) and 'system' in sides and any(case.startswith('mirror-') or case in ('fps','Speedometer3.1') for case in cases):
        pid = subprocess.check_output([args.hdc, '-t', args.device, 'shell', 'pidof '+stats['SYSTEM']], text=True).strip()
        require(not pid, '系统浏览器已有进程，请使用双侧 --warm-project')
    if not args.ocr.is_file() and any(case == 'fps' or case.startswith('mirror-') for case in cases):
        args.ocr = root/'read-device-screenshot'
        subprocess.run(['xcrun','swiftc', SCRIPTS/'read-device-screenshot.swift','-o',args.ocr], check=True)
    installed = None
    install = None
    if getattr(args, 'warm_project', None):
        proof = read(args.warm_identity)
        latest = proof['latestInstall']
        session = read(Path(latest['session']))
        log = Path(latest['successLog'])
        obs = snapshot(args, root/('warm-identity-'+uuid.uuid4().hex), stats['LADY'])
        require(proof['installSucceeded'] and proof['updateTimeInsideInstallWindow'] and
                latest['device'] == session['device'] == args.device and
                hashes['final'] == latest['installedInputSha256'] == session['hapSha256'] and
                latest['deviceUpdateTimeMs'] == obs['updateTime'] and
                latest['sessionWrittenNs'] <= obs['updateTime']*1_000_000 <= latest['installReturnedNs'] and
                'install bundle successfully' in log.read_text(), '已安装包身份不符，暖测中止')
        installed = 'final'
        install = root/'installs'/uuid.uuid4().hex
        install.mkdir(parents=True)
        shutil.copyfile(log,install/'install.log')
        shutil.copyfile(args.warm_identity,install/'identity.json')
        (install/'package.sha256').write_text(hashes['final']+'  '+str(args.final_hap))
        write_record(install/'installed.json',dict(device=args.device,hapSha256=hashes['final'],
                     versionName=obs['versionName'],updateTime=obs['updateTime']))
    def switch(side):
        nonlocal installed, install
        install = root/'installs'/uuid.uuid4().hex
        install.parent.mkdir(exist_ok=True)
        installed = 'unknown'
        subprocess.run(['bash', SCRIPTS/'install-browser-preserving-settings.sh', args.device, haps[side], args.conditions, install],
                       env={**os.environ, 'HDC': str(args.hdc)}, check=True)
        installed = side
        require((install/'package.sha256').read_text().split()[0] == hashes[side], '安装时包摘要改变')
        obs = snapshot(args, install/'observed', stats['LADY'])
        write_record(install/'installed.json', dict(device=args.device, hapSha256=hashes[side],
                                                   versionName=obs['versionName'], updateTime=obs['updateTime']))
    try:
        for comparator in sides:
            for case in cases:
                for pair in range(args.first_pair, args.first_pair + args.pairs):
                    for side in (('final', comparator) if pair % 2 else (comparator, 'final')):
                        arm = root/'runs'/comparator/case/str(pair)/side
                        arm.mkdir(parents=True, exist_ok=False)
                        begin = dict(device=args.device, case=case, against=comparator, side=side, pair=pair, inputGuardProtocol=22,
                                     workloadSha256=workloads[case], attemptId=uuid.uuid4().hex, startNs=time.time_ns())
                        if getattr(args, 'audited_no_audio', False):
                            begin.update(audioBatch=args.audio_batch.name, audioProtocol='audited-zero-hit-v2', sourceAuditSha256=digest(args.audio_batch/'source-audit.json'))
                        write_record(arm/'begin.json', begin)
                        try:
                            bundle = stats['SYSTEM'] if side == 'system' else stats['LADY']
                            if side != 'system':
                                if installed != side:
                                    switch(side)
                                begin.update(hapSha256=hashes[side], install=str(install.relative_to(root)))
                            begin.update(observed=snapshot(args, arm/'before', bundle), startNs=time.time_ns())
                            if side != 'system':
                                require(begin['observed']['updateTime'] == read(install/'installed.json')['updateTime'], '当前安装实例发生变化')
                            write_record(arm/'begin.json', begin)
                            with (arm/'collector.log').open('x') as log:
                                source = collect(case, 'system' if side == 'system' else 'ladybird', arm, args, log)
                            require(workload(case, args) == begin['workloadSha256'], '采集期间负载发生改变')
                            end = dict(endNs=time.time_ns(), observed=snapshot(args, arm/'after', bundle),
                                       source=str(source.relative_to(arm)), sourceSha256=digest(source))
                            if case in stats['BENCH']:
                                end['readySha256'] = benchmark_ready(arm, case, source)
                            if begin.get('audioBatch'):
                                row, = read(source)
                                end['audioEvidence'] = audio_evidence(source, row, args.audio_batch/'source-audit.json', args.device)
                            write_record(arm/'end.json', end)
                            if begin.get('audioBatch'):
                                continue
                            entry = derive(root, arm)
                            publish(root, comparator, case, entry)
                        except BaseException as error:
                            write_record(arm/'end.json', dict(endNs=time.time_ns(), error=str(error) or type(error).__name__))
                            publish(root, comparator, case, derive(root, arm))
                            raise
    finally:
        if installed and hashes.get(installed) != hashes['return']:
            switch('return')


def guarded_acquire(args, root):
    from audited_speedometer import freeze
    from project_handback import browser_windows, handback, six_original
    from renderer_guard import renderer_guard

    require(callable(renderer_guard), '缺少渲染流守卫')
    quiet['preflight'](args.source.resolve(), ['Speedometer3.1'])
    args.audio_batch = root/'audio-batches'/uuid.uuid4().hex
    args.audio_batch.mkdir(parents=True)
    args.frozen_source = freeze(args.source.resolve(), args.audio_batch)
    project = args.warm_project
    require(read(project/'session.json')['device'] == args.device, '项目会话设备不符')
    owner, original, _ = six_original(project)
    input_guard['require_measurement_guard']('HAD-W32')
    input_guard['request']('checkpoint', device=args.device)
    control = quiet['Session'](args.audio_batch, dict(device=args.device, hdc=str(args.sdk/'toolchains/hdc')))

    def shell(*words):
        return control.hdc('shell', shlex.join(words))

    control.model()
    raw = shell('hidumper','-s','WindowManagerService','-a','-a')
    (args.audio_batch/'entry-windows.txt').write_text(raw)
    pid, windows, _ = browser_windows(raw)
    require(owner == pid and len(windows) == 7 and all(windows.get(k) == v for k,v in original.items()),
            '当前系统进程、原六窗或独立项目窗不符')

    def guarded_click(dispatch, command, target):
        input_guard['guarded_input'](dispatch, args.device, command, target=target,
                                     power=lambda: shell('hidumper','-s','PowerManagerService','-a','-s'))

    try:
        audit = args.audio_batch/'source-audit.json'
        admission = args.audio_batch/'admission'
        with renderer_guard(args.device, control.record['hdc'], admission, mode='audited-zero-hit', workload='Speedometer3.1', audit=audit) as guard:
            guard.checkpoint()
        verify_speedometer_guard(admission, audit, args.device)
        acquire(args, root)
    finally:
        restored = handback(project, args.audio_batch, shell, guarded_click)
        write_record(args.audio_batch/'six-windows.json', restored)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    run = modes.add_parser('run', help='持机者串行执行')
    offline = modes.add_parser('replay', help='仅使用主机文件，重建索引并汇总')
    offline.add_argument('--holder-report', type=Path, help='持机者已有的原生 19-report.json')
    for mode in (run, offline):
        mode.add_argument('--archive', type=Path, required=True)
        mode.add_argument('--final-hap', type=Path, required=True)
    run.add_argument('--device', required=True)
    run.add_argument('--conditions', required=True, type=Path)
    run.add_argument('--against', choices=('0047','system','both'), default='both')
    run.add_argument('--warm-project', type=Path, help='双侧项目标签目录，fps 另需新建窗口前的 before-system-windows.txt')
    run.add_argument('--warm-identity', type=Path, help='持机者当前已安装最终包的身份回执')
    run.add_argument('--audited-no-audio', action='store_true', help='锁定资源审计与逐臂渲染流守卫，仅暖 Speedometer')
    run.add_argument('--case', choices=CASES, action='append')
    run.add_argument('--pairs', type=int, choices=range(1,11), default=5)
    run.add_argument('--first-pair', type=int, default=1)
    run.add_argument('--baseline-hap', type=Path, default=ROOT/'build/ipc-0047/hap/entry/build/default/outputs/default/entry-default-signed.hap')
    run.add_argument('--return-hap', type=Path, help='本批结束时交还的签名包，默认最终包')
    run.add_argument('--source', type=Path, default=ROOT/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org')
    run.add_argument('--samples', type=Path)
    run.add_argument('--codec-service')
    run.add_argument('--sdk', type=Path, default=quiet['SDK'])
    run.add_argument('--ocr', type=Path, default=ROOT/'build/read-device-screenshot')
    args = parser.parse_args(argv)
    root = args.archive.resolve()
    if args.mode == 'run':
        if args.audited_no_audio and (args.case != ['Speedometer3.1'] or not args.warm_project or args.against != 'system'):
            parser.error('无音频模式仅支持暖 Speedometer3.1 双侧对照')
        if bool(args.warm_project) != bool(args.warm_identity) or (args.warm_project and
                (args.against != 'system' or args.return_hap or not args.case or any(case not in ('fps','Speedometer3.1') and not case.startswith('mirror-') for case in args.case))):
            parser.error('暖测需要项目页和安装身份，限定 system 对照的 Speedometer3.1、fps 或镜像')
        if args.first_pair < 1 or (any(case.startswith('video-') for case in args.case or CASES) and not args.samples):
            parser.error('轮次从 1 开始；媒体项目需要 --samples')
        root.mkdir(parents=True, exist_ok=True)
    elif args.holder_report:
        require(args.holder_report.is_file(), '持机者报告路径不存在')
        root.mkdir(parents=True, exist_ok=True)
    with (root/'.performance.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            if args.mode == 'run':
                if args.audited_no_audio:
                    guarded_acquire(args, root)
                else:
                    acquire(args, root)
        finally:
            incomplete = replay(root)
            result = stats['report'](root, digest(args.final_hap), getattr(args, 'holder_report', None))
            result['unfinishedCaptures'] = incomplete
            write_record(root/'final-performance.json', result)
        print(root/'final-performance.json')
        if args.mode == 'run':
            selected = list(args.case or CASES)
            selected += [case.replace('mirror-', 'pss-') for case in selected if case.startswith('mirror-')]
            return int(not all(rows[name]['complete'] for side, rows in result['comparisons'].items()
                               if args.against in ('both', side) for name in selected))
        return int(not result['complete'])


if __name__ == '__main__':
    raise SystemExit(main())
