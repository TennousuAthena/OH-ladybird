"""Offline comparison of the #65 paired scrolling captures."""
import argparse
import hashlib
import json
import math
import re
import statistics
from pathlib import Path
import runpy

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[2]
BASELINE = 'a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc'
replay_fences = runpy.run_path(str(ROOT / 'docs/evidence/profile64-scroll-fences.py'))['replay']


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def image_crop(path, rect):
    left, top, right, bottom = rect
    with Image.open(path) as image:
        require(image.format == 'PNG', f'{path}: lossless PNG required')
        require(all(type(value) is int for value in rect) and 0 <= left < right <= image.width
                and 0 <= top < bottom <= image.height, f'{path}: crop outside screenshot')
        return image.size, image.crop(rect).convert('RGBA')


def compare_pixels(path_a, path_b, rect):
    size_a, first = image_crop(path_a, rect)
    size_b, second = image_crop(path_b, rect)
    require(size_a == size_b, 'different screenshot dimensions')
    return pixel_delta(first, second)


def pixel_delta(first, second):
    difference = ImageChops.difference(first, second)
    red, green, blue, alpha = difference.split()
    maximum = ImageChops.lighter(ImageChops.lighter(red, green), ImageChops.lighter(blue, alpha))
    total = first.width * first.height
    changed = total - maximum.histogram()[0]
    return dict(pixels=total, changed=changed, fraction=changed / total,
                maxChannelDelta=maximum.getextrema()[1], cropLocalDiffBox=maximum.getbbox(),
                rgbaSha256A=hashlib.sha256(first.tobytes()).hexdigest(),
                rgbaSha256B=hashlib.sha256(second.tobytes()).hexdigest())


def distribution(values):
    return dict(n=len(values), median=statistics.median(values), min=min(values), max=max(values))


def summarize(pairs):
    output = {}
    for metric in ('intervalFps', 'presentedInWindow', 'p50Ms', 'p95Ms'):
        a = [row['A'][metric] for row in pairs]
        b = [row['B'][metric] for row in pairs]
        output[metric] = dict(A=distribution(a), B=distribution(b),
                              pairedBminusA=distribution([right - left for left, right in zip(a, b)]))
    return output


def read_arm(root, arm, identity):
    parent = root / arm['name']
    directory = parent / 'scroll'
    require(not (directory / 'failure.txt').exists(), f'{directory}: collector recorded failure')
    require(read(parent / 'identity.json')['sha256'] == identity['sha256']
            and 'install bundle successfully' in (parent / 'install.txt').read_text().lower(), 'install identity')
    case = read(directory / 'case.json')
    rid = case['runId']
    require(re.fullmatch('[0-9a-f]{32}', rid) and case['sha256'] == identity['sha256'], 'case identity')
    before, after = [read(directory / f'endpoint-{phase}.json') for phase in ('before', 'after')]
    result = read(directory / 'result.json')
    require(before['runId'] == rid and before['y'] == result['end']['y'] == 3360
            and before['focus'] is True and before['visible'] is True, 'endpoint or page focus')
    require(result['end']['wallMs'] <= before['wallMs'] <= after['wallMs']
            and {k:v for k,v in before.items() if k != 'wallMs'} ==
                {k:v for k,v in after.items() if k != 'wallMs'}, 'endpoint changed during screenshot')
    geo = read(directory / 'pixel-geometry.json')
    window_id, window = geo['window']
    require(geo['window'] == read(directory / 'button.json')['window'], 'focus window geometry')
    left, top, width, height = window
    ratio = before['dpr']
    rows = before['rows']
    require(math.isfinite(ratio) and ratio > 0 and ratio == geo['dpr'] == result['dpr']
            and [before['width'], before['height']] == result['viewport'], 'viewport geometry')
    bottom = top + height
    viewport = [left, bottom - round(before['height'] * ratio), left + round(before['width'] * ratio), bottom]
    require(geo['viewport'] == viewport and viewport[1] >= top and viewport[2] <= left + width
            and geo['bodyRows'] == rows and len(rows) >= 3, 'viewport or visible rows')
    body = [left, viewport[1] + round(rows[0]['y'] * ratio), viewport[2], bottom - 10]
    require(geo['bodyCrop'] == body and viewport[1] <= body[1] < body[3], 'body crop geometry')
    png = directory / 'endpoint.png'
    size, crop = image_crop(png, body)
    require(list(size) == geo['size'], 'screenshot dimensions')
    levels = crop.convert('L').histogram()
    require(min(sum(levels[:128]), sum(levels[128:])) > 1000, 'blank or insufficient body content')
    with Image.open(directory / 'endpoint-body.png') as archived:
        require(archived.size == crop.size and archived.convert('RGBA').tobytes() == crop.tobytes(), 'body crop receipt')
    fence = replay_fences(directory)
    require(fence['runId'] == rid and fence['window'] == window_id
            and fence == read(directory / 'fence.json'), 'trace identity or archived fence mismatch')
    metrics = {k:fence[k] for k in ('node','matched','acquired','presentedInWindow','intervalFps','p50Ms','p95Ms')}
    metrics.update(runId=rid, windowId=window_id, sha256=identity['sha256'],
                   beginWallMs=result['begin']['wallMs'], endWallMs=after['wallMs'])
    geometry = dict(window=window, viewport=viewport, body=body, rows=rows, screen=size,
                    cssViewport=result['viewport'], dpr=ratio, endpointY=before['y'])
    return metrics, geometry, png


def batch(root, *, retry=False):
    require(__debug__, 'run without -O: the existing trace replayer uses assertions')
    plan = read(root / 'plan.json')
    manifest = read(root / 'manifest.json')
    fixture = read(root / 'scroll-fixture.json')
    served = (root / 'www/scroll-comparison.html').read_bytes()
    require(hashlib.sha256(served).hexdigest() == fixture['served'], 'served fixture digest')
    require(set(manifest) == {'A', 'B'} and 0 < len(plan) <= 20 and len(plan) % 2 == 0
            and (retry or len(plan) == 20), 'invalid arm count or variants')
    require(manifest['A']['sha256'] == BASELINE and manifest['B']['sha256'] != BASELINE
            and re.fullmatch('[0-9a-f]{64}', manifest['B']['sha256']), 'HAP identities')
    names = [arm['name'] for arm in plan]
    require(len(set(names)) == len(plan) and all(Path(n).name == n and n not in ('.','..','') for n in names), 'arm paths')
    pairs, seen, orders = [], set(), []
    last_end = 0
    for index in range(0, len(plan), 2):
        arms = plan[index:index+2]
        order = ''.join(arm['variant'] for arm in arms)
        number = arms[0]['pair']
        require(type(number) is int and 1 <= number <= 10 and (retry or number == index // 2 + 1)
                and all(row['pair'] != number for row in pairs), 'invalid pair number')
        expected_order = 'AB' if number % 2 else 'BA'
        require(order == expected_order and all(arm['order'] == order and arm['pair'] == number
                                               for arm in arms), 'plan pair number or order mismatch')
        orders.append(order)
        row = dict(pair=number, order=order, arms=[a['name'] for a in arms], source=str(root.resolve()))
        row['originals'] = []
        for arm in arms:
            directory = root / arm['name'] / 'scroll'
            evidence = dict(variant=arm['variant'], directory=str(directory.resolve()))
            for filename, key, field in [('result.json','begin','beginWallMs'),('endpoint-after.json',None,'endWallMs')]:
                if (directory / filename).is_file():
                    data = read(directory / filename)
                    evidence[field] = (data.get(key,{}) if key else data).get('wallMs')
                    evidence['runId'] = data.get('runId')
            if (directory / 'failure.txt').is_file():
                evidence['failure'] = (directory / 'failure.txt').read_text().strip()
            row['originals'].append(evidence)
        pairs.append(row)
        try:
            captures = {}
            for arm in arms:
                variant = arm['variant']
                metrics, geometry, png = read_arm(root, arm, manifest[variant])
                require(metrics['runId'] not in seen and metrics['beginWallMs'] > last_end, 'duplicate run or actual order conflict')
                seen.add(metrics['runId'])
                last_end = metrics['endWallMs']
                row[variant] = metrics
                captures[variant] = (geometry, png)
            geometry_a, png_a = captures['A']
            geometry_b, png_b = captures['B']
            require(geometry_a == geometry_b, 'pair differs in endpoint rows, DPR, screen, window or crop geometry')
            row['geometry'] = geometry_a
            row['viewportPixels'] = compare_pixels(png_a, png_b, geometry_a['viewport'])
            row['bodyPixels'] = compare_pixels(png_a, png_b, geometry_a['body'])
        except (OSError, KeyError, ValueError, TypeError, IndexError, AssertionError) as error:
            row['error'] = str(error) or type(error).__name__
    if retry:
        return pairs
    require(orders.count('AB') == orders.count('BA') == 5, 'five AB and five BA required')
    return pair_report(fixture['served'], pairs)


def pair_report(fixture_hash, pairs):
    complete = all('error' not in row for row in pairs)
    report = dict(fixtureSha256=fixture_hash, pairs=pairs, complete=complete,
                  validPairs=sum('error' not in row for row in pairs))
    if complete:
        report['allBodyPixelsIdentical'] = all(row['bodyPixels']['changed'] == 0 for row in pairs)
        report['fences'] = {order:summarize([r for r in pairs if order == 'all' or r['order'] == order])
                            for order in ('AB','BA','all')}
    return report


def replay_index(index):
    sources = read(index)
    original = (index.parent / sources['original']).resolve()
    first = batch(original)
    selected = {row['pair']:row for row in first['pairs']}
    attempts = list(first['pairs'])
    roots = {original}
    for value in sources['retries']:
        retry = (index.parent / value).resolve()
        require(retry not in roots, 'duplicate retry root')
        roots.add(retry)
        require(read(retry/'scroll-fixture.json')['served'] == first['fixtureSha256'] and
                read(retry/'manifest.json') == read(original/'manifest.json'), 'retry identity or fixture differs')
        for row in batch(retry, retry=True):
            require('error' in selected[row['pair']], 'attempt to replace a valid complete pair')
            selected[row['pair']] = row
            attempts.append(row)
    timed = []
    seen = set()
    for row in attempts:
        for proof in row['originals']:
            rid = proof.get('runId')
            if rid:
                require(rid not in seen, 'reused arm runId across attempts')
                seen.add(rid)
            if proof.get('beginWallMs') is not None and proof.get('endWallMs') is not None:
                timed.append(dict(pair=row['pair'], **proof))
    timed.sort(key=lambda arm: arm['beginWallMs'])
    for left,right in zip(timed,timed[1:]):
        require(left['endWallMs'] < right['beginWallMs'], 'overlapping arm times across attempts')
    positions = {arm['runId']:i for i,arm in enumerate(timed)}
    for number in selected:
        end = None
        for attempt in (row for row in attempts if row['pair'] == number):
            arms = attempt['originals']
            if all(a.get('runId') in positions for a in arms):
                require(positions[arms[1]['runId']] == positions[arms[0]['runId']] + 1,
                        'pair arms not consecutive in actual capture time')
            starts = [arm['beginWallMs'] for arm in arms if arm.get('beginWallMs') is not None]
            ends = [arm['endWallMs'] for arm in arms if arm.get('endWallMs') is not None]
            if starts and end is not None:
                require(min(starts) > end, 'retry predates its original attempt')
            if ends:
                end = max(ends)
    report = pair_report(first['fixtureSha256'], list(selected.values()))
    report.update(attempts=attempts, chronologicalArms=timed)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    try:
        report = replay_index(args.run) if args.run.is_file() else batch(args.run)
    except (ValueError, KeyError, TypeError, OSError) as error:
        report = dict(complete=False, error=str(error))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    raise SystemExit(0 if report['complete'] and report['allBodyPixelsIdentical'] else 1)
