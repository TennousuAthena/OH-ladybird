import json
from pathlib import Path
import sys

from PIL import Image


def intersection(first, second):
    left, top, width, height = first
    other_left, other_top, other_width, other_height = second
    return (max(0, min(left + width, other_left + other_width) - max(left, other_left)),
            max(0, min(top + height, other_top + other_height) - max(top, other_top)))


def measure(path):
    row = json.loads(path.read_text())
    widgets = row['widgets']
    toolbar = widgets['LadybirdToolbarContainer']
    address = widgets['LadybirdLocationEdit']
    page = widgets['Ladybird::WebContentView']
    if toolbar['class'] != 'Ladybird::WindowToolbar' or not all(item['visible'] for item in (toolbar, address, page)):
        raise ValueError(f'{path.name} 缺少可见主窗口控件')
    width, height = row['actual'][2:]
    with Image.open(path.with_suffix('.png')) as image:
        if image.size != (round(width * row['dpr']), round(height * row['dpr'])):
            raise ValueError(f'{path.name} 原生截图尺寸与窗口不符')
        if '主窗口响应式实测' not in row['title'] or image.convert('RGB').getpixel((image.width // 2, image.height // 2)) != (39, 97, 88):
            raise ValueError(f'{path.name} 本地网页标题或像素不符')
    labels = []
    observations = []
    for button in row['buttons']:
        if not button['visible']:
            continue
        labels.append(button['label'])
        overlap = intersection(address['rect'], button['rect'])
        if all(overlap):
            observations.append(f"地址栏与 {button['label']} 相交 {overlap[0]}×{overlap[1]}")
        overlap = intersection(page['rect'], button['rect'])
        if all(overlap):
            observations.append(f"页面与 {button['label']} 相交 {overlap[0]}×{overlap[1]}")
    safe_left, safe_top, safe_right, safe_bottom = row['systemSafeLTRB']
    x, y, w, h = address['rect']
    if x < safe_left or y < safe_top or x+w > width-safe_right or y+h > height-safe_bottom:
        observations.append('地址栏进入系统避让区')
    requested = '×'.join(map(str, row['requested']))
    return (f"| [{requested}]({path.stem}.png) · [数据]({path.name}) | {width}×{height} | {row['fontPt']:g} pt / {address['fontPx']} px | "
            f"{w}×{h} | {safe_top} / {row['controlledToolbarInsetPerSide']} | {', '.join(labels)} | "
            f"{'，'.join(observations) or '无'} |")


def main(directory):
    records = sorted(directory.glob('*.json'), key=lambda path: int(path.name.split('-')[0]))
    if len(records) != 11 or len(list(directory.glob('*.png'))) != len(records):
        raise ValueError('矩阵需要 11 对原生截图与几何记录')
    measurements = [json.loads(path.read_text()) for path in records]
    if len({(row['pid'], row['windowNumber']) for row in measurements}) != 1:
        raise ValueError('样本来自不同主窗口')
    lines = ['| 请求窗口 | 实际窗口 | 主窗口字号 / 地址栏字号 | 地址栏尺寸 | 系统顶部 / 工具栏单侧注入 | 可见导航按钮 | 几何异常 |',
             '|---|---|---|---|---|---|---|']
    lines.extend(measure(path) for path in records)
    report = chr(10).join(lines) + chr(10)
    (directory / 'matrix.md').write_text(report)
    print(report)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
