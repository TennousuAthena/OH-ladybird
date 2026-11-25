"""Measure the composited window perimeter in #65 endpoint screen captures."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import runpy

from PIL import Image, ImageDraw


shared = runpy.run_path(str(Path(__file__).with_name('replay-paint-pairs.py')))
EXPECTED_B = '3c6ef70ced504834a0ce712e6b0bafefc302ba82fe7c31080594fa5f69a55a17'


def regions(window, inset):
    x, y, width, height = window
    right, bottom = x + width, y + height
    if min(width, height) <= 2 * inset:
        raise ValueError('window too small for disjoint bands')
    return dict(TL=(x, y, x+inset, y+inset), TR=(right-inset, y, right, y+inset),
                BL=(x, bottom-inset, x+inset, bottom), BR=(right-inset, bottom-inset, right, bottom),
                top=(x+inset, y, right-inset, y+inset), bottom=(x+inset, bottom-inset, right-inset, bottom),
                left=(x, y+inset, x+inset, bottom-inset), right=(right-inset, y+inset, right, bottom-inset))


def capture(root, output):
    if not __debug__:
        raise ValueError('run without -O')
    read = shared['read']
    report = shared['replay_index'](root) if root.is_file() else shared['batch'](root)
    manifest = read(Path(report['pairs'][0]['source'])/'manifest.json')
    if (manifest['A']['sha256'], manifest['B']['sha256']) != (shared['BASELINE'], EXPECTED_B):
        raise ValueError('unexpected A/B HAP')
    output.mkdir(parents=True, exist_ok=False)
    pairs = []
    with (output/'perimeter.tsv').open('x', newline='') as stream:
        writer = csv.writer(stream, delimiter='	')
        writer.writerow(('pair','order','region','screenLTRB','changed','pixels','maxChannelDelta','localDiffLTRB'))
        for selected in report['pairs']:
            number, order = selected['pair'], selected['order']
            row = dict(pair=number, order=order, source=selected['source'])
            pairs.append(row)
            try:
                if 'error' in selected:
                    raise ValueError(selected['error'])
                images = {}
                geometry = selected['geometry']
                for arm in selected['originals']:
                    label = arm['variant']
                    metrics = selected[label]
                    path = Path(arm['directory'])/'endpoint.png'
                    with Image.open(path) as source:
                        images[label] = source.convert('RGBA')
                    row[label] = dict(windowId=metrics['windowId'], runId=metrics['runId'],
                                      pngSha256=hashlib.sha256(path.read_bytes()).hexdigest())
                row.update(window=geometry['window'], screen=geometry['screen'], dpr=geometry['dpr'])
                inset = math.ceil(8 * geometry['dpr'])
                boxes = regions(geometry['window'], inset)
                sheet = Image.new('RGB', (4*72, 2*88), '#808080')
                canvas = ImageDraw.Draw(sheet)
                for name, box in boxes.items():
                    if not (0 <= box[0] < box[2] <= images['A'].width and 0 <= box[1] < box[3] <= images['A'].height):
                        raise ValueError('window edge outside screenshot')
                    first, second = (images[key].crop(box) for key in 'AB')
                    diff = shared['pixel_delta'](first, second)
                    writer.writerow((number,order,name,box,diff['changed'],diff['pixels'],diff['maxChannelDelta'],diff['cropLocalDiffBox']))
                    if name in ('TL','TR','BL','BR'):
                        col = ('TL','TR','BL','BR').index(name)
                        for line,(label,tile) in enumerate(zip('AB',(first,second))):
                            sheet.paste(tile.resize((64,64), Image.Resampling.NEAREST),(72*col,88*line))
                            canvas.text((72*col,88*line+66),f'{label} {name}',fill='white')
                sheet.save(output/f'pair-{number:02d}.png')
                row['insetPixels'] = inset
                if number == 1:
                    context = images['B'].convert('RGB')
                    context.thumbnail((624, 416), Image.Resampling.LANCZOS)
                    context.save(output/'window-context.png')
            except (ValueError, OSError, AssertionError, KeyError, IndexError, TypeError) as error:
                row['error'] = str(error) or type(error).__name__
    (output/'window-shapes.json').write_text(json.dumps(pairs, indent=2, ensure_ascii=False))
    return all('error' not in row for row in pairs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    raise SystemExit(0 if capture(args.run,args.output) else 1)
