import argparse
import json
import math
import statistics
from pathlib import Path


def summarize(rows):
    bundles = ('moe.kiwi.ladybird', 'com.huawei.hmos.browser')
    order = [(pair, bundle) for pair in range(1, 6)
             for bundle in (bundles if pair % 2 else reversed(bundles))]
    if [(row['pair'], row['bundle']) for row in rows] != order:
        raise ValueError('需要按交替顺序取得两款浏览器的完整五对样本')
    if len({row['url'] for row in rows}) != len(rows):
        raise ValueError('运行 URL 重复')
    if any('brightnessBefore' in row for row in rows):
        levels = {row.get(key) for row in rows for key in ('brightnessBefore', 'brightnessAfter')}
        rectangles = {tuple(row.get('screenRect', [])) for row in rows}
        if any('expectedRect' in row for row in rows):
            signatures = set()
            for row in rows:
                rect = row['screenRect']
                desktop = row.get('desktopRect', [])
                dom = row.get('http', {}).get('receipt', {}).get('dom', {})
                viewport, ratio = dom.get('viewport'), dom.get('pixelRatio')
                if (len(desktop) != 4 or len(rect) != 4 or row.get('fullyVisible') is not True or row.get('windowMode') != 102
                        or not isinstance(viewport, list) or len(viewport) != 2 or not all(type(n) is int and n > 0 for n in viewport)
                        or not isinstance(ratio, (float, int)) or not math.isfinite(ratio) or ratio <= 0
                        or any(rect[i] < desktop[i] or rect[i]+rect[i+2] > desktop[i]+desktop[i+2] for i in (0,1))):
                    raise ValueError('自由窗口缺少完整可见区域、密度或内容视口证据')
                signatures.add((tuple(desktop), tuple(rect[2:]), tuple(viewport), round(ratio, 6)))
            if len(signatures) != 1:
                raise ValueError('自由窗口显示尺寸、密度或内容视口不一致')
            rectangles = {rect[2:] for rect in rectangles}
        if None in levels or len(levels) != 1 or () in rectangles or len(rectangles) != 1:
            raise ValueError('冷启动样本的亮度或外窗几何存在差异或缺失')
    samples = {bundle: {'firstPresentedFrameMs': [], 'firstHandledClickMs': []} for bundle in bundles}
    for row in rows:
        if row.get('passed') is not True:
            raise ValueError(f"第 {row['pair']} 对 {row['bundle']} 缺失有效回执")
        frame = row['firstFrame']['ms']
        click = row['domClickMs']
        lower, upper = row['firstInteractiveBoundsMs']
        if not all(math.isfinite(value) for value in (frame, click, lower, upper)) or min(frame, click) <= 0 or not lower - 1 <= click <= upper + 1:
            raise ValueError('计时无效或点击不在启动与回传的时间范围内')
        samples[row['bundle']]['firstPresentedFrameMs'].append(frame)
        samples[row['bundle']]['firstHandledClickMs'].append(click)
    return {bundle: {metric: dict(count=len(values), median=statistics.median(values), min=min(values), max=max(values))
                     for metric, values in metrics.items()} for bundle, metrics in samples.items()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='汇总五对冷启动的首个呈现栅栏和首次真实 DOM 点击')
    parser.add_argument('summary', type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(json.loads(args.summary.read_text())), ensure_ascii=False, indent=2))
