#!/usr/bin/env python3
"""Read the original paired phone JSON or the archived one-suite Qt results."""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
import re
from statistics import median


SUITES = ('React-Stockcharts-SVG', 'NewsSite-Next', 'TodoMVC-jQuery')
ROOT = Path(__file__).resolve().parents[1]
TARGETS = {'svgMs': (SUITES[0], ('Render', 'PanTheChart', 'ZoomTheChart')),
           'newsSiteMs': (SUITES[1], ('NavigateToUS', 'NavigateToWorld', 'NavigateToPolitics')),
           'jqueryMs': (SUITES[2], ('Adding100Items', 'CompletingAllItems', 'DeletingAllItems'))}


def full_run_readings(payload):
    details = payload['details']
    if payload['valid'] is not True or payload['suite'] != 'Speedometer3.1' or len(details) != 10:
        raise ValueError('Speedometer 需要完整十次迭代')
    totals = defaultdict(list)
    for iteration in details:
        suites = iteration['tests']
        if len(suites) != 20 or sum(len(suite['tests']) for suite in suites.values()) != 58:
            raise ValueError('Speedometer 默认二十项、五十八步不完整')
        for key, (name, steps) in TARGETS.items():
            suite = suites[name]
            total = suite['total']
            if type(total) not in (float, int) or not math.isfinite(total) or total <= 0 or set(suite['tests']) != set(steps):
                raise ValueError(f'{name} 总耗时或步骤不完整')
            for step in steps:
                for phase in ('Sync', 'Async'):
                    value = suite['tests'][step]['tests'][phase]
                    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
                        raise ValueError(f'{name}/{step}/{phase} 耗时无效')
            totals[key].append(total)
    return {key: median(values) for key, values in totals.items()}


def summarize_run(payload, suite):
    assert payload['valid'] and len(payload['details']) == 10
    output = defaultdict(list)
    for iteration in payload['details']:
        data = iteration['tests'][suite]
        output['total'].append(data['total'])
        for name, step in data['tests'].items():
            for phase in ('Sync', 'Async'):
                output[f'{name}.{phase}'].append(step['tests'][phase])
            for field, value in step.get('geometryProbe', {}).items():
                output[f'{name}.geometry.{field}'].append(value)
    return {key: median(values) for key, values in output.items()}


def device():
    runs = json.loads((ROOT / 'build/speedometer-ipc0047-five/summary.json').read_text())
    rows = defaultdict(list)
    for run in runs:
        path = ROOT / 'build/accept-final-d8ecca134-device/results' / (run['runId'] + '.json')
        payload = json.loads(path.read_text())
        assert payload['runId'] == run['runId'] and run['valid'] and run['completed']
        for suite in SUITES:
            rows[run['browser'], suite].append(summarize_run(payload, suite))
    result = {}
    for (browser, suite), values in rows.items():
        assert len(values) == 5
        result.setdefault(suite, {})[browser] = {key: median(row[key] for row in values) for key in values[0]}
    return result


def host(directory):
    result = {}
    for path in sorted(directory.glob('*.json')):
        if path.name == 'options.json':
            continue
        payload = json.loads(path.read_text())
        suite, = payload['details'][0]['tests']
        assert suite not in result and path.stem == payload['runId']
        result[suite] = summarize_run(payload, suite)
    assert set(result) == set(SUITES)
    for suite in SUITES:
        file = directory / (suite + '.log')
        if not file.exists():
            continue
        rows = re.findall(r'IPC_SEND process=([a-zA-Z0-9_]+) pid=[0-9]+ kind=([a-f0-9]+) bytes=([0-9]+) '
            r'payload=(-?[0-9]+) result=(-?[0-9]+) wall_ns=([0-9]+) cpu_ns=([0-9]+)', file.read_text())
        if rows:
            successes = [row for row in rows if row[4] == '0']
            assert all(int(row[3]) >= 0 for row in successes)
            result[suite]['machSend'] = dict(count=len(successes), failed=len(rows)-len(successes),
                senders=sorted({row[0] for row in successes}), outOfLine=sum(row[1]=='4950c001' for row in successes),
                envelopeBytes=sum(int(row[2]) for row in successes), payloadBytes=sum(int(row[3]) for row in successes),
                wallNs=sum(int(row[5]) for row in successes), threadCpuNs=sum(int(row[6]) for row in successes))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('round', nargs='*', type=Path)
    args = parser.parse_args()
    data = {folder.name: host(folder) for folder in args.round} if args.round else device()
    print(json.dumps(data, ensure_ascii=False, indent=2))
