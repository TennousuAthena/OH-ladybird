#!/usr/bin/env python3
import argparse
import json
import math
import statistics
from pathlib import Path


def summarize(rows):
    pairs = {}
    seen = set()
    for row in rows:
        sample = pairs.setdefault(row['pair'], {})
        browser = row['browser']
        if browser not in ('ladybird', 'system') or browser in sample or row['runId'] in seen:
            raise ValueError('浏览器或样本标识重复或无效')
        if row.get('error') or row.get('valid') is False:
            raise ValueError(f"无效样本 {row['runId']}")
        seen.add(row['runId'])
        sample[browser] = row
    if len(pairs) < 5 or any(len(pair) != 2 for pair in pairs.values()):
        raise ValueError('至少需要五对完整样本')
    for key in ('suite', 'page', 'screenRect', 'brightness'):
        if len({json.dumps(row.get(key)) for row in rows}) != 1:
            raise ValueError(f'测量条件不一致 {key}')
    metrics = {}
    for row in rows:
        metric = {key: row[key] for key in ('score', 'loadMs', 'domMs', 'pssKiB') if key in row}
        if 'timing' in row:
            metric.update(loadMs=row['timing']['loadEventEnd'], domMs=row['timing']['domContentLoadedEventEnd'])
        if 'scroll' in row:
            if not row['scroll']['valid']:
                raise ValueError('该轮呈现帧的应用归属校验失败')
            metric.update(scrollFps=row['scroll']['intervalFps'], scrollP95Ms=row['scroll']['p95Ms'])
        for key, value in metric.items():
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"缺少有效的 {key}，样本 {row['runId']}")
            metrics.setdefault(key, {}).setdefault(row['browser'], {})[row['pair']] = value
    if not metrics:
        raise ValueError('没有有效读数')
    result = {}
    for key, browsers in metrics.items():
        if any(set(browsers.get(browser, {})) != set(pairs) for browser in ('ladybird', 'system')):
            raise ValueError(f'{key} 缺少配对样本')
        result[key] = {browser: dict(median=statistics.median(values.values()), min=min(values.values()), max=max(values.values())) for browser, values in browsers.items()}
        result[key]['medianPairedRatioLadybirdToSystem'] = statistics.median(browsers['ladybird'][pair] / browsers['system'][pair] for pair in pairs)
    return dict(pairs=len(pairs), suite=rows[0].get('suite', 'navigation'), page=rows[0].get('page'), metrics=result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='按相同亮度和窗口几何汇总至少五对浏览器测量')
    parser.add_argument('summary', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.summary.read_bytes())), ensure_ascii=False, indent=2))
