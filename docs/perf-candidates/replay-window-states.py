"""Offline #67 replay. Coordinates are physical pixels with exclusive right/bottom."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw


def sha(data):
    return hashlib.sha256(data).hexdigest()


def compare(first, second, example):
    if first.size != second.size or first.mode != 'RGBA' or second.mode != 'RGBA':
        raise ValueError('expected equal-sized RGBA windows')
    red, green, blue, alpha = ImageChops.difference(first, second).split()
    rgb = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    delta = ImageChops.lighter(rgb, alpha)
    count = first.width * first.height - delta.histogram()[0]
    mask = delta.point(lambda value: 255 if value else 0)
    panels = []
    for panel in (first, second, mask):
        panel = panel.convert('RGB')
        panel.thumbnail((360, 270), Image.Resampling.LANCZOS)
        panels.append(panel)
    if count:
        left, top, right, bottom = delta.getbbox()
        scale_x = panels[2].width / first.width
        scale_y = panels[2].height / first.height
        ImageDraw.Draw(panels[2]).rectangle((int(left * scale_x), int(top * scale_y),
                                            int((right - 1) * scale_x), int((bottom - 1) * scale_y)),
                                           outline='red')
    preview = Image.new('RGB', (3 * panels[0].width, panels[0].height))
    for index, panel in enumerate(panels):
        preview.paste(panel, (index * panel.width, 0))
    preview.save(example)
    bands = {}
    for name, top, bottom in [('top100', 0, min(100, first.height)), ('below100', 100, first.height)]:
        if bottom <= top:
            continue
        band = delta.crop((0, top, first.width, bottom))
        bounds = band.getbbox()
        bands[name] = dict(changed=band.width * band.height - band.histogram()[0],
                           bbox=[bounds[0], bounds[1] + top, bounds[2], bounds[3] + top] if bounds else None)
    return dict(changed=count, pixels=first.width * first.height, bbox=delta.getbbox(),
                bands=bands,
                maxChannelDelta=delta.getextrema()[1], rgbaSha256=[sha(i.tobytes()) for i in (first, second)],
                exampleSha256=sha(example.read_bytes()))


def read(path):
    return json.loads(path.read_bytes())


def check(ok, description):
    if not ok:
        raise ValueError(description)


def replay(root, output):
    from runpy import run_path
    focus = run_path(str(Path(__file__).resolve().parents[2] / 'scripts/ladybird_focus.py'))['focused_window']
    output.mkdir(parents=True, exist_ok=True)
    events = [json.loads(line) for line in (root / 'events.jsonl').read_text().splitlines()]
    manifest = read(root / 'manifest.json')
    index = read(root / 'index.json')['variants']
    results = {}
    keys = ('first-gated post-release-early prepare-0 prepare-1 first resize-early resize maximize-early '
            'maximize restore-early restore overlay-open-early overlayOpen overlay-close-early overlayClose').split()
    for key in keys:
        images, contexts, reasons, sources = [], [], [], {}
        for arm in ('A', 'B'):
            base = root / arm
            ident, loader = read(base / 'identity.json'), read(base / 'loader.json')
            tag = read(base / 'stages.json').get(key, key)
            directory = base / tag
            stage = read(directory / 'stage.json')
            check((stage['variant'], stage['stage'], stage['runId'], stage['pid']) ==
                  (arm, tag, ident['runId'], str(loader['pid'])), 'stage identity')
            check(manifest[arm]['sha256'] == ident['sha256'] and loader['diagnosticRunId'] == ident['runId']
                  and loader['initialUrl'] == ident['url'] and 'install bundle successfully' in
                  (base / 'install.txt').read_text(), 'installed identity')
            sources[arm] = dict(stage=tag, pngSha256=stage['sha256'])
            for phase in ('Before', 'After'):
                dump = (directory / f'wm-{phase.lower()}.txt').read_text()
                found = focus(lambda *_: dump, stage['pid'])
                check(json.loads(json.dumps(found)) == stage['window' + phase], 'WM receipt')
            window = stage['windowBefore']
            pages = [stage['pageBefore'], stage['pageAfter']]
            fields = ('width', 'height', 'dpr', 'url', 'visible', 'focus', 'rafs', 'y')
            state = [tuple(page[field] for field in fields) if page else None for page in pages]
            if key == 'first-gated':
                times = {e['event']: e['hostNs'] for e in events if e['variant'] == arm and
                         e['event'] in ('document-get', 'release-gate', 'response-start')}
                check(not stage['gateReleased'] and state == [None, None] and times['document-get'] <=
                      stage['captureStartNs'] <= stage['captureEndNs'] <= times['release-gate'] <=
                      times['response-start'], 'gate chronology')
            elif not all(pages) or state[0] != state[1] or pages[0]['doc'] != pages[1]['doc']:
                reasons.append(f'{arm}: viewport/page state changed or missing')
            frame = index[arm]['frames'][tag]
            target = frame['target']
            check(frame['sha256'] == stage['sha256'] and frame['focus']['wid'] == target['wid'] and
                  target['pid'] == int(stage['pid']), 'target identity')
            contexts.append((stage['screen'], window and window[1], state, ident['url'], target['mode']))
            raw = directory / 'capture.png'
            if raw.exists():
                check(sha(raw.read_bytes()) == stage['sha256'], f'{raw} hash')
            if window is None or window != stage['windowAfter']:
                reasons.append(f'{arm}: window changed or missing')
                continue
            left, top, width, height = window[1]
            sw, sh = stage['screen']
            check(0 <= left < left + width <= sw and 0 <= top < top + height <= sh, 'clipped window')
            if raw.exists():
                with Image.open(raw) as screen:
                    check(screen.format == 'PNG' and list(screen.size) == stage['screen'], 'invalid screen')
                    img = screen.crop((left, top, left + width, top + height)).convert('RGBA')
            else:
                crop = read(directory / 'crop.json')
                path = root / 'windows' / (crop['pngSha256'] + '.png')
                check(sha(path.read_bytes()) == crop['pngSha256'] and crop['source'] == stage['sha256'] and
                      crop['rect'] == window[1], 'archive crop binding')
                with Image.open(path) as saved:
                    check(saved.format == 'PNG' and saved.size == (width, height), 'invalid crop')
                    img = saved.convert('RGBA')
            check(sha(img.tobytes()) == frame['regionsUsingAfterRect']['window']['rgbaSha256'], 'window pixels')
            images.append(img)
        if contexts[0] != contexts[1]:
            reasons.append('A/B screen, window or page state mismatch')
        row = results[key] = dict(sources=sources)
        if reasons:
            row.update(status='unmatched', reasons=reasons)
        else:
            row.update(compare(*images, output / (key + '.png')))
            row['status'] = 'different' if row['changed'] else 'identical'
    (output / 'results.json').write_text(json.dumps(results, indent=2) + chr(10))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    replay(args.root, args.output)
