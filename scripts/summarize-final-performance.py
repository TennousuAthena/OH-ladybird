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
        require((directory / 'run-id.txt').read_text().strip() == rid and receipt['valid'] is True and
                (receipt['runId'], receipt['suite'], receipt['score']) == (rid, case, row['score']), '网页成绩不匹配')
        return dict(score=number(row['score']))
    if case == 'fps':
        trace = read(directory / 'scroll/summary.json')
        require(row['suite'] == 'navigation' and row['scroll'] == trace and trace['valid'] is True and
                trace['matched'] >= max(10, .95*trace['acquired']), '呈现帧归属不足')
        return dict(fps=number(trace['intervalFps']), p95Ms=number(trace['p95Ms']))
    kind, page = case.split('-')
    require(row['suite'] == 'mirror' and row['page'] == page and row['valid'] is True, '镜像页不符')
    if kind == 'mirror':
        return dict(loadMs=number(row['timing']['loadEventEnd']), domMs=number(row['timing']['domContentLoadedEventEnd']))
    pss = read(directory / 'pss/summary.json')
    processes = pss['processes']
    require(not pss.get('error') and pss['bundle'] == bundle and pss['device'] == entry['conditions']['device'] and
            len({p['pid'] for p in processes}) == len(processes) and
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
    identity = read(source.parent / (entry['runId'] + '.identity.json'))
    bundle = SYSTEM if side == 'system' else LADY
    require(identity['bundle'] == bundle and identity['device'] == conditions['device'] and
            all(identity[key] == entry[key] for key in ('runId', 'startNs', 'endNs',
                'versionName' if side == 'system' else 'hapSha256')) and identity['conditions'] == conditions,
            '采集时的身份、条件或时钟回执不符')
    return extract(case, entry, source, json.loads(raw), bundle)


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
        require(entry['runId'] not in seen, '重复 runId')
        seen.add(entry['runId'])
        pairs.setdefault(entry['pair'], []).append(entry)
    require([entry for arms in pairs.values() for entry in arms] == entries, '不同对穿插运行')
    accepted, rejected = [], []
    previous_first = None
    conditions = None
    version = None
    for pair, arms in pairs.items():
        try:
            require(len(arms) == 2 and {a['side'] for a in arms} == {'final', comparator}, '配对不完整')
            readings = {}
            for arm in arms:
                require(not arm.get('error'), str(arm.get('error')))
                readings[arm['side']] = sample(root, case, arm, final_sha)
            require(arms[0]['conditions'] == arms[1]['conditions'] and conditions in (None, arms[0]['conditions']), '配对条件漂移')
            require(arms[0]['side'] != previous_first, '有效对未交替先后')
            if comparator == 'system':
                current = next(a['versionName'] for a in arms if a['side'] == 'system')
                require(version in (None, current), '系统版本变化')
                version = current
            previous_first = arms[0]['side']
            conditions = arms[0]['conditions']
            accepted.append(dict(pair=pair, runs=arms, values=readings))
        except INVALID as error:
            rejected.append(dict(pair=pair, runs=arms, reason=str(error)))
    output = dict(validPairs=len(accepted), rejectedPairs=len(rejected), rejectedByReason=Counter(r['reason'] for r in rejected),
                  accepted=accepted, rejected=rejected)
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


def report(root, final_sha):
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
    return dict(finalSha256=final_sha, baseline0047Sha256=BASELINE, comparisons=comparisons,
                complete=all(case['complete'] for cases in comparisons.values() for case in cases.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='主机离线核对最终签名包的逐对采集记录')
    parser.add_argument('archive', type=Path)
    parser.add_argument('--final-hap', required=True, type=Path)
    args = parser.parse_args()
    with args.final_hap.open('rb') as hap:
        result = report(args.archive, hashlib.file_digest(hap, 'sha256').hexdigest())
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    raise SystemExit(0 if result['complete'] else 1)
