"""Join Ladybird-only device receipts from the matched ordinary packages."""
import argparse
import json
import math
import re
import runpy
from collections import Counter
from pathlib import Path

speedometer = runpy.run_path(str(Path(__file__).with_name('report-speedometer-rounds.py')))


def read(path):
    return json.loads(path.read_bytes())


def values(row, case, directory, devices):
    if case == 'speedometer':
        if row.get('suite') != 'Speedometer3.1' or row.get('completed') is not True:
            raise ValueError('Speedometer 未完成')
        raw = read(directory.parent / 'results' / (row['runId'] + '.json'))
        if any(raw[key] != row[key] for key in ('runId', 'suite', 'score', 'valid', 'viewport')) or len(raw['details']) != 10:
            raise ValueError('Speedometer 与网页原始十迭代回执不匹配')
        return {'score': row['score'], **speedometer['full_run_readings'](raw)}
    if (row.get('suite'), row.get('page'), row.get('api')) != ('mirror', case, 'L2'):
        raise ValueError('镜像页或 Navigation Timing 层级不匹配')
    raw = read(directory.parent / 'mirror-results' / f"{case}-{row['pair']}-ladybird.json")
    if raw['pair'] != str(row['pair']) or any(raw[key] != row[key] for key in ('page', 'browser', 'api', 'valid', 'timing', 'viewport')):
        raise ValueError('镜像原始回执不匹配')
    pss = read(directory / f"{row['pair']}-ladybird/pss/summary.json")
    devices.add(pss['device'])
    pids = [process['pid'] for process in pss['processes']]
    if (pss.get('bundle') != 'moe.kiwi.ladybird' or pss.get('error') or
            not pss['device'] or len(pids) != len(set(pids)) or
            not any(proc['name'] == pss['bundle'] for proc in pss['processes']) or
            pss['attributedPssKiB'] != row['pssKiB'] or not pss['processes'] or
            sum(process['pssKiB'] for process in pss['processes']) != row['pssKiB']):
        raise ValueError('页面 PSS 与同轮进程回执不一致')
    return {**{key: row['timing'][key] for key in ('responseStart', 'domContentLoadedEventEnd', 'loadEventEnd')},
            'pssKiB': row['pssKiB']}


def report(packages, without, with_patch):
    if packages.get('matchedForMeasurement') is not True:
        raise ValueError('普通包尚未绑定为可比对照')
    digests = [packages[key]['sha256'] for key in ('without', 'with0054')]
    if len(set(digests)) != 2 or not all(re.fullmatch('[0-9a-f]{64}', digest) for digest in digests):
        raise ValueError('两包哈希无效或相同')
    runs = set()
    arms = []
    settings = []
    devices = set()
    skipped = {}
    for directory, digest in zip((without, with_patch), digests):
        install = directory / 'install'
        if (install / 'package.sha256').read_text().split()[0] != digest or 'install bundle successfully' not in (install / 'install.log').read_text():
            raise ValueError(f'{directory} 安装回执不匹配')
        for when in ('before', 'after'):
            settings.append(tuple((install / when / name).read_bytes() for name in ('browser-performance-options.json', 'browser-experimental.json')))
        arm = {}
        for case in ('go', 'lua', 'python', 'speedometer'):
            skip = directory / 'speed-skipped.txt'
            if case == 'speedometer' and not (directory / case / 'summary.json').exists() and skip.exists():
                reason = skip.read_text().strip()
                if not reason:
                    raise ValueError('缺少 Speedometer 跳过原因')
                skipped[digest] = reason
                continue
            for row in read(directory / case / 'summary.json'):
                key = (case, row['pair'])
                if (row['browser'] != 'ladybird' or row.get('valid') is not True or row.get('error') or key in arm
                        or not re.fullmatch('[0-9a-f]{32}', row['runId']) or row['runId'] in runs):
                    raise ValueError(f'无效或重复的样本 {key}')
                runs.add(row['runId'])
                metrics = values(row, case, directory / case, devices)
                if not all(type(v) in (float, int) and math.isfinite(v) and v > 0 for v in metrics.values()):
                    raise ValueError(f'缺少有效读数 {key}')
                arm[key] = (row, metrics)
            if not any(key[0] == case for key in arm):
                raise ValueError('缺少 ' + case)
        arms.append(arm)
    if skipped:
        arms = [{key: value for key, value in arm.items() if key[0] != 'speedometer'} for arm in arms]
    if len(devices) != 1 or len(set(settings)) != 1 or arms[0].keys() != arms[1].keys():
        raise ValueError('设置或配对轮次不一致')
    pairs = []
    for key, (before, baseline) in arms[0].items():
        after, candidate = arms[1][key]
        if any(before[k] != after[k] for k in ('screenRect', 'viewport', 'brightness')):
            raise ValueError(f'窗口、视口或亮度不同 {key}')
        pairs.append(dict(case=key[0], pair=key[1], runIds=[before['runId'], after['runId']],
                          temperatureTenthsC=[before['temperatureTenthsC'], after['temperatureTenthsC']],
                          without=baseline, with0054=candidate,
                          deltaAfterMinusBefore={name: candidate[name] - value for name, value in baseline.items()}))
    counts = Counter(pair['case'] for pair in pairs)
    required = {'go': 5, 'lua': 5, 'python': 5, 'speedometer': 1}
    missing = {case: minimum - counts[case] for case, minimum in required.items() if counts[case] < minimum}
    return dict(sha256=digests, device=devices.pop(), speedometerSkipped=skipped, pairs=pairs,
                validPairs=counts, missingPairs=missing, complete=not missing)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ('packages', 'without', 'with0054'):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    result = report(read(args.packages), args.without, args.with0054)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit(0 if result['complete'] else 2)
