"""Offline final HAP acceptance. See docs/ohos-performance-comparison.md."""
import argparse
import hashlib
import json
import math
import re
import runpy
from collections import Counter
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, urlsplit


BASELINE = '3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62'
LADY = 'moe.kiwi.ladybird'
SYSTEM = 'com.huawei.hmos.browser'
speedometer = runpy.run_path(str(Path(__file__).with_name('report-speedometer-rounds.py')))
parse_conditions = runpy.run_path(str(Path(__file__).parent / 'media-measure/conditions.py'))['parse_conditions']
BENCH = ('JetStream2.2', 'MotionMark1.2', 'Speedometer3.1')
CASES = ('fps', 'cold', *BENCH, *(f'video-{codec}-{mode}' for codec in ('h264', 'hevc', 'av1') for mode in ('off', 'on')),
         *(f'{kind}-{page}' for page in ('go', 'lua', 'python') for kind in ('mirror', 'pss')))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    data = json.loads(path.read_bytes())
    json.dumps(data, allow_nan=False)
    return data


def number(value, zero=False):
    require(type(value) in (int, float) and math.isfinite(value) and (value >= 0 if zero else value > 0), '无效测量值')
    return value


def check_conditions(before, after, expected):
    first = None
    for path in (before, after):
        raw = path.read_text()
        first = parse_conditions(raw, raw, raw, path, first)
        require(first['brightness'] == expected['brightness'], '亮度回读与运行记录不符')


def extract(case, entry, source, data, bundle):
    rid = entry['runId']
    if case.startswith('video-'):
        _, codec, mode = case.split('-')
        require(data['complete'] is True and data['missing'] == [], '媒体采集不完整')
        directory = source.parent / bundle
        launch = read(directory / 'launch.json')
        query = parse_qs(urlsplit(launch['url']).query)
        require(launch['bundle'] == bundle and query['run'] == [rid] and urlsplit(query['src'][0]).path == '/' + codec + '.mp4', '媒体启动与素材不符')
        if bundle == LADY:
            require('--performance-hardware-video=' + mode in json.loads(launch['argv'][-1]), '媒体模式不符')
        media = read(directory / 'media.json')
        measured = data['measurements'][bundle]
        folder = source.parent
        if (directory/'screen-rect.json').exists():
            require(read(directory/'screen-rect.json') == entry['conditions']['screenRect'], '媒体窗口与实测不符')
        check_conditions(folder.parent / (folder.name + '-conditions-before.txt'),
                         folder.parent / (folder.name + '-conditions-after.txt'), entry['conditions'])
        decoder = read(directory / 'decoder.json')
        require(decoder['producing'] == measured['producing'] and decoder['path'] == measured['decoderPath'], '实际解码器不符')
        if bundle == LADY:
            expected = {'av1', 'libdav1d', 'libaom-av1'} if codec == 'av1' else {codec + ('_ohcodec' if mode == 'on' else '')}
            require(set(decoder['producing']) <= expected, '产生输出的解码器与模式不符')
        require(read(directory / 'cpu.json')['browserCpuPercentOfDevice'] == measured['cpuPercentOfDevice'] and
                len(read(directory / 'audio-callbacks.json')['callbacks']) == measured['audioCallbacks'], 'CPU 或音频回调不符')
        require(media['runId'] == rid and media['url'] == launch['url'] and not media.get('error') and measured['producing'], '媒体回执不符')
        total, dropped = measured['totalFrames'], measured['droppedFrames']
        seek = read(directory / 'seek.json')
        require(seek['url'] == launch['url'] and query['seek'] == [seek['runId']] and abs(seek['landed'] - 16) <= .5
                and seek['steadyEnd'] >= 5 and media['visibility'][-1]['state'] == 'visible'
                and any(event['state'] == 'hidden' for event in media['visibility']) and media['end'] > media['resumedAt'], 'seek 或前后台回执不符')
        require((total, dropped) == (media['total'], media['dropped']) and read(directory / 'first-frame.json')['ms'] == measured['firstFrameMs'], '视频帧回执不符')
        require(type(total) is int and type(dropped) is int and 0 <= dropped <= total and total > 0, '视频计数无效')
        return dict(cpuPercent=number(measured['cpuPercentOfDevice'], True), droppedFrames=dropped, totalFrames=total,
                    droppedPercent=100*dropped/total, callbacks=number(measured['audioCallbacks']), firstFrameMs=number(measured['firstFrameMs']))
    if case == 'cold':
        row, = [r for r in data if urlsplit(r['url']).path == '/' + rid]
        directory = source.parent / f"{row['pair']}-{bundle}"
        check_conditions(directory / 'conditions-before.txt', directory / 'conditions-after.txt', entry['conditions'])
        require(row['bundle'] == bundle and row['passed'] is True and not row.get('error') and not row.get('frameError'), '冷启动失败')
        require(row['brightnessBefore'] == row['brightnessAfter'] == entry['conditions']['brightness'] and row['screenRect'] == entry['conditions']['screenRect'], '冷启动条件不符')
        lower, upper = row['firstInteractiveBoundsMs']
        require(lower-1 <= row['domClickMs'] <= upper+1, '点击超出计时边界')
        return dict(firstFrameMs=number(row['firstFrame']['ms']), firstClickMs=number(row['domClickMs']))
    row, = [r for r in data if r['runId'] == rid]
    browser = 'system' if bundle == SYSTEM else 'ladybird'
    require(row['browser'] == browser and not row.get('error') and row.get('valid', True) is True, '浏览器或样本状态不符')
    require(all(row[k] == entry['conditions'][k] for k in ('screenRect', 'brightness')), '实测条件与运行记录不同')
    directory = source.parent / f"{row['pair']}-{browser}"
    check_conditions(directory / 'conditions.txt', directory / 'conditions-end.txt', entry['conditions'])
    if case in BENCH:
        require(row['suite'] == case and row['completed'] is True and row['valid'] is True and not (directory / 'crash.json').exists(), '基准崩溃或未完成')
        receipt = read(source.parent / entry['webReceipt'])
        if row.get('mirrorProtocol') or entry['conditions'].get('mirrorProtocol'):
            require(case == 'Speedometer3.1' and row.get('mirrorProtocol') == entry['conditions'].get('mirrorProtocol') == 'warm-project-v1'
                    and row.get('projectReturned') is True and row['viewport'] == receipt['viewport'] == entry['conditions']['viewport']
                    and ('Ladybird/' if browser == 'ladybird' else 'HuaweiBrowser/') in receipt['userAgent'], '暖基准项目页交还或身份不符')
        require((directory / 'run-id.txt').read_text().strip() == rid and receipt['valid'] is True and
                (receipt['runId'], receipt['suite'], receipt['score']) == (rid, case, row['score']), '网页成绩不匹配')
        metrics = dict(score=number(row['score']))
        if case == 'Speedometer3.1':
            metrics.update(speedometer['full_run_readings'](receipt))
        return metrics
    if case == 'fps':
        trace = read(directory / 'scroll/summary.json')
        if row.get('mirrorProtocol') == 'warm-project-v1':
            require(row.get('projectReturned') is True and trace['pid'] == row['browserPid'] and
                    trace['projectWindow'] == row['projectWindow'] and row['projectWindow'] in row['originalWindows'],
                    '滚动项目窗口身份或交还回执缺失')
        require(row['suite'] == 'navigation' and row['scroll'] == trace and trace['valid'] is True and
                trace['matched'] >= max(10, .95*trace['acquired']), '呈现帧归属不足')
        return dict(fps=number(trace['intervalFps']), p95Ms=number(trace['p95Ms']))
    kind, page = case.split('-')
    require(row['suite'] == 'mirror' and row['page'] == page and row['valid'] is True, '镜像页不符')
    original = read(source.parent / entry['webReceipt'])
    if 'runId' in original:
        require(original['runId'] == rid, '镜像网页 runId 不符')
    if row.get('mirrorProtocol') or entry['conditions'].get('mirrorProtocol'):
        require(row.get('mirrorProtocol') == entry['conditions'].get('mirrorProtocol') == 'warm-project-v1' and
                original.get('runId') == rid and row.get('projectReturned') is True and
                entry['conditions'].get('viewport') == row['viewport'], '暖进程镜像回执或项目页交还不符')
        returned = directory/'conditions-returned.txt'
        raw = returned.read_text()
        parse_conditions(raw, raw, raw, returned, row, row['lastRefresh'])
    require(original['valid'] is True and original['api'] == 'L2' and original['pair'] == str(row['pair']) and all(
        original[key] == row[key] for key in ('browser','page','timing','api','viewport')), '镜像网页回传不符')
    if kind == 'mirror':
        return dict(responseStartMs=number(row['timing']['responseStart']), loadMs=number(row['timing']['loadEventEnd']),
                    domMs=number(row['timing']['domContentLoadedEventEnd']))
    pss = read(directory / 'pss/summary.json')
    processes = pss['processes']
    require(not pss.get('error') and pss['bundle'] == bundle and pss['device'] == entry['conditions']['device'] and
            any(p['name'] == bundle for p in processes) and len({p['pid'] for p in processes}) == len(processes) and
            sum(number(p['pssKiB'], True) for p in processes) == pss['attributedPssKiB'] == row['pssKiB'], 'PSS 进程归属或合计不符')
    return dict(pssKiB=number(row['pssKiB']))


def sample(root, case, entry, final_sha):
    side = entry['side']
    require(re.fullmatch('[a-f0-9]{32}', entry['runId']), '无效 runId')
    source = root / entry['source']
    raw = source.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == entry['sourceSha256'], '原始汇总摘要不符')
    conditions = entry['conditions']
    for key in ('device', 'power', 'fontScale', 'refreshHz', 'workloadSha256', 'screenRect', 'brightness'):
        require(conditions.get(key) not in (None, '', []), '缺少条件 ' + key)
    require(re.fullmatch('[a-f0-9]{64}', conditions['workloadSha256']), '负载摘要无效')
    require(conditions['power'] == 'AC' and type(conditions['brightness']) is int and conditions['brightness'] >= 0 and
            len(conditions['screenRect']) == 4 and all(type(v) is int for v in conditions['screenRect']) and
            min(conditions['screenRect'][2:]) > 0, '供电、亮度或窗口条件无效')
    if conditions['fontScale'] != 'system-default':
        number(conditions['fontScale'])
    number(conditions['refreshHz'])
    if side == 'system':
        info = read(root / entry['bundleInfo'])
        require(info['name'] == SYSTEM and info['versionName'] == entry['versionName'] and bool(info['versionName']), '系统包版本不符')
    else:
        install = root / entry['install']
        expected = final_sha if side == 'final' else BASELINE
        require(entry['hapSha256'] == expected == (install / 'package.sha256').read_text().split()[0] and
                'install bundle successfully' in (install / 'install.log').read_text(), 'HAP 或安装回执不符')
    bundle = SYSTEM if side == 'system' else LADY
    data = json.loads(raw)
    if 'capture' in entry:
        arm = root / entry['capture']
        before, after = read(arm/'begin.json'), read(arm/'end.json')
        require(before['observed'] == after['observed'] and before['side'] == side and before['device'] == conditions['device']
                and before['workloadSha256'] == conditions['workloadSha256'] and not after.get('error')
                and before['pair'] == entry['pair'] and before['case'] in (case, case.replace('pss-', 'mirror-'))
                and before['startNs'] == entry['startNs'] and after['endNs'] == entry['endNs']
                and (arm / after['source']).resolve() == source.resolve() and after['sourceSha256'] == entry['sourceSha256'], '原生采集日志不符')
        for stage in ('before', 'after'):
            info = read(arm/stage/'bundle.json')
            require(info['name'] == bundle and all(info[key] == before['observed'][key] for key in ('versionName', 'updateTime')),
                    '采集期间的已安装包发生变化')
        require(all(before['observed'][key] == conditions[key] for key in ('fontScale', 'refreshHz')), '显示条件不符')
        if side != 'system':
            require(before['hapSha256'] == expected and before['install'] == entry['install'] and
                    read(install/'installed.json') == dict(device=before['device'], hapSha256=expected,
                         versionName=info['versionName'], updateTime=info['updateTime']), '安装实例未绑定到本轮')
        return extract(case, entry, source, data, bundle)
    embedded = [row for row in data if isinstance(row, dict) and row.get('runId') == entry['runId']
                and 'conditions' in row and 'startNs' in row and 'endNs' in row] if isinstance(data, list) else []
    identity = embedded[0] if len(embedded) == 1 else read(source.parent / (entry['runId'] + '.identity.json'))
    require(identity['bundle'] == bundle and identity['device'] == conditions['device'] and
            all(identity[key] == entry[key] for key in ('runId', 'startNs', 'endNs',
                'versionName' if side == 'system' else 'hapSha256')) and identity['conditions'] == conditions,
            '采集时的身份、条件或时钟回执不符')
    return extract(case, entry, source, data, bundle)


INVALID = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError)


def summarize(root, case, comparator, entries, final_sha):
    require(isinstance(entries, list) and entries, '缺少逐次运行记录')
    entries = sorted(entries, key=lambda e: e['startNs'])
    seen = set()
    previous_end = 0
    pairs = {}
    for entry in entries:
        require(type(entry['pair']) is int and entry['pair'] > 0 and type(entry['startNs']) is int and type(entry['endNs']) is int and
                previous_end < entry['startNs'] < entry['endNs'], '轮次、时钟或串行顺序无效')
        previous_end = entry['endNs']
        key = entry.get('runId') or (entry.get('error') and entry.get('attemptId'))
        require(key and key not in seen, '缺少或重复 runId')
        seen.add(key)
        pairs.setdefault(entry['pair'], []).append(entry)
    require([entry for arms in pairs.values() for entry in arms] == entries, '不同对穿插运行')
    accepted, rejected = [], []
    previous_first = None
    conditions = None
    viewports_by_side = {}
    version = None
    for pair, arms in pairs.items():
        try:
            require(len(arms) == 2 and {a['side'] for a in arms} == {'final', comparator}, '配对不完整')
            readings = {}
            for arm in arms:
                require(not arm.get('error'), str(arm.get('error')))
                if arm.get('capture'):
                    require(read(root/arm['capture']/'begin.json')['against'] == comparator, '采集对照方不符')
                readings[arm['side']] = sample(root, case, arm, final_sha)
            paired = [dict(arm['conditions']) for arm in arms]
            pair_viewports = {}
            for arm, observed in zip(arms, paired):
                if observed.get('mirrorProtocol') == 'warm-project-v1':
                    observed['screenRect'] = observed['screenRect'][2:]
                    side = arm['side']
                    viewport = observed.pop('viewport')
                    require(isinstance(viewport, list) and len(viewport) == 2 and
                            all(type(size) is int and size > 0 for size in viewport), f'{side} CSS 视口尺寸无效')
                    require(side not in viewports_by_side or viewport == viewports_by_side[side],
                            f'{side} CSS 视口跨轮漂移：{viewports_by_side.get(side)} → {viewport}')
                    pair_viewports[side] = viewport
            require(paired[0] == paired[1] and conditions in (None, paired[0]), '配对条件漂移')
            require(arms[0]['side'] != previous_first, '有效对未交替先后')
            if comparator == 'system':
                current = next(a['versionName'] for a in arms if a['side'] == 'system')
                require(version in (None, current), '系统版本变化')
                version = current
            previous_first = arms[0]['side']
            conditions = paired[0]
            viewports_by_side.update(pair_viewports)
            accepted.append(dict(pair=pair, runs=arms, values=readings))
        except INVALID as error:
            rejected.append(dict(pair=pair, runs=arms, reason=str(error)))
    output = dict(validPairs=len(accepted), rejectedPairs=len(rejected), rejectedByReason=Counter(r['reason'] for r in rejected),
                  accepted=accepted, rejected=rejected)
    if viewports_by_side:
        output['cssViewportBySide'] = viewports_by_side
    if len(accepted) < 5:
        return dict(**output, complete=False, reason='有效对不足五对')
    metrics = {}
    for key in accepted[0]['values']['final']:
        values = {side: [pair['values'][side][key] for pair in accepted] for side in ('final', comparator)}
        metrics[key] = {side: dict(median=median(nums), min=min(nums), max=max(nums)) for side, nums in values.items()}
        metrics[key]['medianPairedDelta'] = median(a-b for a, b in zip(values['final'], values[comparator]))
        metrics[key]['unit'] = ('ms' if key.endswith('Ms') else {'fps': 'frames/s', 'pssKiB': 'KiB',
            'score': 'points', 'cpuPercent': '% of device', 'droppedPercent': '%', 'droppedFrames': 'frames',
            'totalFrames': 'frames', 'callbacks': 'callbacks'}[key])
    return dict(**output, complete=True, metrics=metrics)


def holder_page(folder, page, receipt, batch):
    source = folder/page/'summary.json'
    rows = read(source)
    ids = [row['runId'] for row in rows]
    require(hashlib.sha256(source.read_bytes()).hexdigest() == receipt['rowsSha256'] and ids == receipt['runIds']
            and len(set(ids)) == len(ids) and len(ids) % 2 == 0, '原始数据摘要、顺序或 runId 不符')
    previous, first, version = -1, None, None
    observed = None
    recorded = {}
    measurements = {}
    missing = set()
    for index in range(0, len(rows), 2):
        left, right = rows[index:index+2]
        require(left['pair'] == right['pair'] and {left['browser'], right['browser']} == {'ladybird','system'}
                and first != left['browser'], '同对或交替先后不符')
        first = left['browser']
        for row in (left, right):
            directory = source.parent/f"{row['pair']}-{row['browser']}"
            raw = (directory/'conditions.txt').read_text()
            power = parse_conditions(raw, raw, raw, directory)
            require(row['valid'] is True and previous < power['lastRefresh'] == row['lastRefresh'] and
                    power['lastScreenOff'] == row['lastScreenOff'] == batch['lastScreenOff'] and
                    power['brightness'] == row['brightness'] == batch['brightness'], '顺序或实测条件不符')
            previous = power['lastRefresh']
            bundle = SYSTEM if row['browser'] == 'system' else LADY
            for key in ('fontScale', 'refreshHz', 'workloadSha256'):
                if row.get(key) is None:
                    missing.add(key)
                    continue
                value = row[key]
                if key == 'workloadSha256':
                    require(re.fullmatch('[a-f0-9]{64}', value), '负载摘要无效')
                else:
                    number(value)
                require(recorded.setdefault(key, value) == value, '原始回执出现条件漂移 ' + key)
            if page == 'speed':
                case = 'Speedometer3.1'
                web = folder/'results'/(row['runId']+'.json')
                entry = dict(runId=row['runId'], conditions=row, webReceipt=str(web.resolve()))
                measurements[row['runId']] = extract(case, entry, source, rows, bundle)
            else:
                web = folder/'results'/f"{page}-{row['pair']}-{row['browser']}.json"
                device = read(directory/'pss/summary.json')['device']
                conditions = dict(device=device, screenRect=row['screenRect'], brightness=row['brightness'])
                require(observed in (None, conditions), '设备、窗口或亮度漂移')
                observed = conditions
                readings = measurements[row['runId']] = {}
                for kind in ('mirror','pss'):
                    entry = dict(runId=row['runId'], conditions=conditions, webReceipt=str(web.resolve()))
                    readings.update(extract(kind+'-'+page, entry, source, rows, bundle))
            if bundle == SYSTEM:
                ua = read(web)['userAgent']
                require('HuaweiBrowser/' in ua and version in (None, ua), '系统浏览器版本漂移')
                version = ua
    result = dict(pairs=len(rows)//2, source=str(source), rowsSha256=receipt['rowsSha256'], runIds=ids,
                  systemUserAgent=version, conditions={**(observed or {}), **recorded}, missingObservations=sorted(missing))
    if len(rows) >= 10:
        require(len({row['pair'] for row in rows}) == len(rows)//2 and all(
            all(row[key] == rows[0][key] for key in ('suite', 'screenRect', 'brightness')) for row in rows), '重复轮次或条件漂移')
        result['metrics'] = {}
        for key in measurements[ids[0]]:
            values = {side: [measurements[row['runId']][key] for row in rows if row['browser'] == side]
                      for side in ('ladybird', 'system')}
            metric = {side: dict(median=median(nums), min=min(nums), max=max(nums)) for side, nums in values.items()}
            pairs = list(zip(values['ladybird'], values['system']))
            metric.update(medianPairedDelta=median(left-right for left, right in pairs),
                          medianPairedRatioLadybirdToSystem=median(left/right for left, right in pairs))
            result['metrics'][key] = metric
    return result


def holder_sessions(path, final_sha):
    batch = read(path)
    result = {}
    for session in batch['sessions'].values():
        folder = path.parent/Path(session['directory']).name
        install = folder.with_name(folder.name+'-install')
        sha = session['packageSha256']
        require((folder/'package.sha256').read_bytes() == (install/'package.sha256').read_bytes() and
                sha == (install/'package.sha256').read_text().split()[0] and
                'install bundle successfully' in (install/'install.log').read_text(), '历史安装回执不符')
        pages = {}
        for page, receipt in session['pages'].items():
            try:
                pages[page] = holder_page(folder, page, receipt, batch)
            except INVALID as error:
                pages[page] = dict(error=str(error))
        result[sha] = dict(matchesFinal=sha == final_sha, pages=pages)
    return result


def report(root, final_sha, holder=None):
    require(final_sha != BASELINE, '最终包与 0047 相同')
    comparisons = {side: {} for side in ('system', '0047')}
    for case in CASES:
        ids = {}
        for comparator, cases in comparisons.items():
            try:
                entries = read(root / comparator / (case + '.json'))
                cases[case] = summarize(root, case, comparator, entries, final_sha)
                ids[comparator] = {arm['runId'] for pair in cases[case]['accepted'] for arm in pair['runs']}
            except INVALID as error:
                cases[case] = dict(complete=False, reason=str(error))
        if len(ids) == 2 and ids['system'] & ids['0047']:
            for cases in comparisons.values():
                cases[case] = dict(complete=False, reason='两种对照复用同一轮')
    result = dict(finalSha256=final_sha, baseline0047Sha256=BASELINE, comparisons=comparisons,
                  complete=all(case['complete'] for cases in comparisons.values() for case in cases.values()))
    if holder and not holder.is_file():
        raise ValueError('持机者报告路径不存在')
    holder = holder or root/'19-report.json'
    if holder.is_file():
        result['holderSessions'] = holder_sessions(holder, final_sha)
        native = result['holderSessions'].get(final_sha, {})
        for page, evidence in native.get('pages', {}).items():
            if evidence.get('pairs', 0) < 5 or evidence.get('missingObservations') or 'metrics' not in evidence:
                continue
            mapping = {'Speedometer3.1': ['score', *speedometer['TARGETS']]} if page == 'speed' else {
                'mirror-'+page: ['responseStartMs', 'loadMs', 'domMs'], 'pss-'+page: ['pssKiB']}
            for case, keys in mapping.items():
                if comparisons['system'][case]['complete'] or comparisons['0047'][case].get('accepted') and any(
                        arm['runId'] in evidence['runIds'] for pair in comparisons['0047'][case]['accepted'] for arm in pair['runs']):
                    continue
                metrics = {}
                for key in keys:
                    metric = evidence['metrics'][key]
                    metrics[key] = dict(final=metric['ladybird'], system=metric['system'], medianPairedDelta=metric['medianPairedDelta'],
                                        unit={'pssKiB':'KiB', 'score':'points'}.get(key, 'ms'))
                comparisons['system'][case] = dict(complete=True, validPairs=evidence['pairs'], metrics=metrics,
                                                    source=evidence['source'], rowsSha256=evidence['rowsSha256'], runIds=evidence['runIds'])
        result['complete'] = all(case['complete'] for cases in comparisons.values() for case in cases.values())
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='主机离线核对最终签名包的逐对采集记录')
    parser.add_argument('archive', type=Path)
    parser.add_argument('--final-hap', required=True, type=Path)
    parser.add_argument('--holder-report', type=Path)
    args = parser.parse_args()
    with args.final_hap.open('rb') as hap:
        result = report(args.archive, hashlib.file_digest(hap, 'sha256').hexdigest(), args.holder_report)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    raise SystemExit(0 if result['complete'] else 1)
