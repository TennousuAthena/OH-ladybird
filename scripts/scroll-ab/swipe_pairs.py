"""Blocked, counterbalanced swipe comparisons for the two independent candidates."""
import json
import math
import re
import statistics
import subprocess
import tempfile
from pathlib import Path


FLAGS = {'off': ('off', 'off'), 'refresh': ('on', 'off'), 'copy': ('off', 'on')}
FLAGS['early'] = ('off', 'off')
METRICS = ('intervalFps', 'fps', 'p50Ms', 'p95Ms')


def schedule(early=False):
    plan = {}
    for block in range(1, 7):
        comparisons = ('refresh', 'copy') if block % 2 else ('copy', 'refresh')
        if early:
            plan[f'{block:02d}-early'] = ['off', 'early'] if block % 2 else ['early', 'off']
            continue
        for position, candidate in enumerate(comparisons):
            plan[f'{block:02d}-{candidate}'] = ['off', candidate] if position == 0 else [candidate, 'off']
    return plan


def save(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False))
    temporary.replace(path)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def arm(path, state, edition, early=False):
    rows = json.loads((path / 'summary.json').read_bytes())
    require([r['browser'] for r in rows] == ['ladybird', 'system'], '缺少两浏览器完整采集')
    result = {}
    ids = set()
    for row in rows:
        browser, rid = row['browser'], row['runId']
        require(re.fullmatch('[a-f0-9]{32}', rid) and rid not in ids, 'run ID 重复或格式不符')
        ids.add(rid)
        require(row.get('valid') is not False and row['pair'] == 1 and row['suite'] == 'navigation', '无效导航轮次')
        trace = row['scroll']
        require(trace == json.loads((path / f'1-{browser}/scroll/summary.json').read_bytes()), '滚动回执不一致')
        require(trace['valid'] is True and trace['matched'] >= 10 and trace['matched'] >= .95 * trace['acquired'], '栅栏匹配不足')
        require(all(type(trace[k]) in (float, int) and math.isfinite(trace[k]) and trace[k] > 0 for k in METRICS), '无效帧指标')
        result[browser] = dict(runId=rid, refreshHz=trace['refreshHz'], **{k: trace[k] for k in METRICS})
        if browser == 'ladybird':
            evidence = row['windowRefresh0050']
            hint, copy = FLAGS[state]
            start = evidence['start']
            require(evidence['verified'] is True and evidence['runId'] == rid and evidence['requested'] == hint
                    and start == evidence['end'] and start['pid'] == trace['pid'] and start['softwareWindowVsync'] is True
                    and start['strideCopyRequested'] is (copy == 'on') and start['highRefreshWindow'] is (hint == 'on'), '有效开关、PID 或 run ID 不符')
            if early:
                require(start.get('earlyVsyncActive') is (state == 'early'), '提前 VSync 实际状态与该臂不符')
            settings = evidence['settingsBefore']
            require(settings == evidence['settingsAfter'] and evidence['changedSettings'] == []
                    and set(settings) == {'browser-experimental.json', 'browser-performance-options.json'}, '设置快照不完整或改变')
            for file in settings.values():
                require((file['present'] is False and file['sha256'] is None) or
                        (file['present'] is True and re.fullmatch('[a-f0-9]{64}', file['sha256'] or '')), '设置哈希无效')
            active = row['active']
            require(active['pageGpuPainting'] is (edition == 'gpu') and active['frameScheduling'] is False
                    and active['gpuImageSharing'] is False and active['partialRepaint'] is True
                    and active['highRefreshWindow'] is (hint == 'on'), '绘制配置不符')
            result['settings'] = settings
    return result


def read_pair(attempt, order, edition):
    arms = {state: arm(attempt / state, state, edition, early='early' in order) for state in order}
    require(arms[order[0]]['settings'] == arms[order[1]]['settings'], '配对两臂的设置不同')
    require(len(run_ids(arms)) == 4, '配对内重复使用了 run ID')
    return arms


def run_ids(arms):
    return {arm[browser]['runId'] for arm in arms.values() for browser in ('ladybird', 'system')}


def collect_pairs(root, capture, only=None):
    selection = json.loads((root / 'selection.json').read_bytes())
    edition = selection['edition']
    plan = schedule(selection.get('earlyPairs', False))
    used_ids = set()
    for key, order in plan.items():
        accepted = root / key / 'accepted.json'
        if accepted.exists():
            used_ids.update(run_ids(read_pair(accepted.parent / json.loads(accepted.read_bytes()), order, edition)))
    for key, order in plan.items():
        if only and only != key:
            continue
        slot = root / key
        slot.mkdir(exist_ok=True)
        if (slot / 'accepted.json').exists():
            continue
        attempt = Path(tempfile.mkdtemp(prefix='attempt-', dir=slot))
        try:
            for state in order:
                capture(attempt / state, *FLAGS[state])
            ids = run_ids(read_pair(attempt, order, edition))
            require(used_ids.isdisjoint(ids), '有效配对间重复使用了 run ID')
        except (subprocess.SubprocessError, OSError, KeyError, TypeError, ValueError) as error:
            save(attempt / 'failure.json', {'error': str(error)})
            print(f'{key} 失败，可独立补采：{error}', flush=True)
            continue
        save(slot / 'accepted.json', attempt.name)
        used_ids.update(ids)


def spread(values):
    return dict(median=statistics.median(values), min=min(values), max=max(values))


def summarize(root):
    selection = json.loads((root / 'selection.json').read_bytes())
    results = {'selection': selection, 'pairs': {}, 'missing': [], 'comparisons': {}}
    used_ids = set()
    for key, order in schedule(selection.get('earlyPairs', False)).items():
        slot = root / key
        accepted = slot / 'accepted.json'
        if not accepted.exists():
            results['missing'].append(key)
            continue
        attempt = slot / json.loads(accepted.read_bytes())
        arms = read_pair(attempt, order, selection['edition'])
        ids = run_ids(arms)
        require(used_ids.isdisjoint(ids), '有效配对间重复使用了 run ID')
        used_ids.update(ids)
        results['pairs'][key] = dict(attempt=str(attempt.relative_to(root)), order=order, arms=arms)
    for candidate in (('early',) if selection.get('earlyPairs') else ('refresh', 'copy')):
        pairs = [entry['arms'] for entry in results['pairs'].values() if candidate in entry['arms']]
        if len(pairs) != 6:
            continue
        comparison = {}
        for metric in METRICS:
            off = [pair['off']['ladybird'][metric] for pair in pairs]
            on = [pair[candidate]['ladybird'][metric] for pair in pairs]
            comparison[metric] = dict(n=len(pairs), off=spread(off), on=spread(on),
                pairedOnMinusOff=spread([b-a for a, b in zip(off, on)]),
                pairedOnOverOff=spread([b/a for a, b in zip(off, on)]))
        results['comparisons'][candidate] = comparison
    results['complete'] = not results['missing']
    save(root / 'swipe-summary.json', results)
    print(json.dumps({'complete': results['complete'], 'missing': results['missing'], 'comparisons': results['comparisons']}, indent=2))
    return 0 if results['complete'] else 1
