"""Rebuild scroll attribution from one Ladybird arm, including optional prepare_frame phases."""
import argparse
import gzip
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re

from frame_chain import MARK, analyze, spread


LINE = re.compile(r'^\s*(.+?-\d+)\s+\(\s*(\d+)\).*? (\d+\.\d+): (\w+): (.*)')
PHASES = {40: 'liveContent', 42: 'frameDamage', 44: 'acquireTarget', 46: 'rasterTiles',
          48: 'overlayAndPresentation', 50: 'compositeLayers', 52: 'rememberPaintedFrame'}


def stats(values):
    return {key: round(number, 6) for key, number in spread(values).items()} if values else None


def read(path):
    return json.loads(path.read_bytes())


def one(items):
    return items[0] if len(items) == 1 else None


def trace_reader(path):
    return gzip.open(path, 'rt') if path.suffix == '.gz' else path.open()


def index_trace(path, browser, compositors):
    events = defaultdict(list)
    requests = defaultdict(list)
    rs = defaultdict(list)
    flush_ends = defaultdict(list)
    stacks = defaultdict(list)
    types = Counter()
    compositor_markers = Counter()
    with trace_reader(path) as stream:
        for line in stream:
            match = LINE.match(line)
            if not match:
                continue
            thread, pid, timestamp, kind, payload = match.groups()
            pid, stamp = int(pid), float(timestamp)
            types[kind] += 1
            if kind != 'tracing_mark_write':
                continue
            marker = MARK.search(line)
            if pid in compositors:
                compositor_markers['LB12' if marker else payload.split('|')[0]] += 1
            if marker and int(marker[2]) == pid:
                stage, context, related, identity = map(int, marker.groups()[2:])
                events[pid, identity, stage].append((stamp, thread, context, related))
                if pid == browser and stage == 30:
                    requests[context, identity].append(stamp)
            fields = payload.split('|')
            if len(fields) < 3 or fields[1] != str(pid):
                continue
            name = fields[2].removeprefix('H:')
            if fields[0] == 'B' and name.startswith('__qt_vsync_') and name.endswith('_RequestNextVSync') and thread.startswith('OS_IPC_'):
                rs[pid, name].append(stamp)
            if pid == browser and thread.startswith('QtMainThread-'):
                if fields[0] == 'B':
                    stacks[thread].append(name)
                elif fields[0] == 'E' and stacks[thread] and stacks[thread].pop() == 'NativeWindowFlushBuffer':
                    flush_ends[thread].append(stamp)
    return events, requests, rs, flush_ends, types, compositor_markers


def prepare_phases(events, frame):
    key = frame['compositorPid'], frame['frameId']
    begin, end = (one(events[*key, stage]) for stage in (24, 25))
    if not begin or not end or begin[1:] != end[1:] or begin[2] != frame['context'] or begin[0] > end[0]:
        raise ValueError(f'Invalid prepare_frame endpoints for {key}')
    phases = {}
    previous = begin[0]
    for stage, name in PHASES.items():
        starts, ends = events[*key, stage], events[*key, stage + 1]
        if not starts and not ends:
            continue
        start, stop = one(starts), one(ends)
        if not start or not stop or start[1:] != begin[1:] or stop[1:] != begin[1:] or not previous <= start[0] <= stop[0] <= end[0]:
            raise ValueError(f'Ambiguous or out-of-order phase {name} for {key}')
        phases[name] = start[0], stop[0]
        previous = stop[0]
    return phases


def archive_events(directory, path, summary, receipt, settings, compositors, digest, chain_digest):
    directory.mkdir(parents=True, exist_ok=False)
    with path.open() as source, gzip.GzipFile(directory / 'trace.txt.gz', 'wb', mtime=0) as target:
        for line in source:
            match = LINE.match(line)
            if not match:
                continue
            thread, pid, _, kind, payload = match.groups()
            if MARK.search(line) or int(pid) in compositors:
                pass
            elif kind == 'tracing_mark_write' and thread.startswith('OS_IPC_') and '__qt_vsync_' in payload and '_RequestNextVSync|' in payload:
                pass
            elif int(pid) == summary['pid'] and thread.startswith('QtMainThread-') and payload.startswith(('B|', 'E|')):
                if payload.split('|')[2].removeprefix('H:') != 'NativeWindowFlushBuffer':
                    line = line[:match.start(5)] + '|'.join(payload.split('|')[:2]) + '|other' + chr(10)
            else:
                continue
            target.write(line.encode())
    metadata = dict(summary=summary, receipt={key: receipt[key] for key in ('browser', 'runId', 'windowRefresh0050')},
                    settings={key: settings[key] for key in ('diagnosticRunId', 'paintingBackendRequested', 'pageGpuPaintingEffective', 'frameTimelineDiagnostic')},
                    originalTraceSha256=digest, frameChainSha256=chain_digest)
    (directory / 'inputs.json').write_text(json.dumps(metadata, indent=2, sort_keys=True) + chr(10))


def report(directory, archive=None):
    packed = directory / 'inputs.json'
    if packed.exists():
        if archive:
            raise ValueError('Archive creation requires the original raw trace')
        metadata = read(packed)
        path = directory / 'trace.txt.gz'
        summary, receipt, settings = (metadata[key] for key in ('summary', 'receipt', 'settings'))
    else:
        path = directory / 'trace.txt'
        summary = read(directory / 'summary.json')
        arm = read(directory.parents[1] / 'summary.json')
        receipt = one([row for row in arm if row['browser'] == 'ladybird' and row.get('scroll') == summary])
        settings = read(directory.parent / 'settings-report.json')
    browser = summary['pid']
    if not receipt or not summary['valid']:
        raise ValueError('Missing unique valid Ladybird scroll receipt')
    window = receipt['windowRefresh0050']
    if not (window['verified'] and window['start'] == window['end'] and window['start']['pid'] == browser
            and window['runId'] == receipt['runId'] and window['settingsBefore'] == window['settingsAfter']):
        raise ValueError('Window, settings or run identity changed')
    with trace_reader(path) as stream:
        chain = analyze(stream, browser, (summary['start'], summary['end']))
    chain_digest = hashlib.sha256(json.dumps(chain, sort_keys=True).encode()).hexdigest()
    if packed.exists() and chain_digest != metadata['frameChainSha256']:
        raise ValueError('Extracted events did not reproduce the archived frame chain')
    archived = directory / 'frame-chain.json'
    if archived.exists() and read(archived) != chain:
        raise ValueError('Recomputed frames differ from archive')
    rows = {row['frameId']: row for row in chain['frames']}
    joined = [row for row in rows.values() if 'gapUncoveredMs' in row]
    if not joined:
        raise ValueError('No uniquely joined next-frame gaps')
    compositors = sorted({row['compositorPid'] for row in rows.values()})
    events, requests, streams, flush, kinds, markers = index_trace(path, browser, compositors)
    rs = sorted(next(iter(streams.values()))) if len(streams) == 1 else []
    all_requests = sorted(time for times in requests.values() for time in times)
    single_receiver = len({receiver for receiver, serial in requests}) == 1
    components = sorted({name for row in joined for name in row.get('gapOverlapMs', {})})
    gaps = [row['ms']['flushReturnToNextNativeRequest'] for row in joined]
    overlap = {}
    for name in components + ['uncovered']:
        values = [row['gapUncoveredMs'] if name == 'uncovered' else row.get('gapOverlapMs', {}).get(name, 0) for row in joined]
        overlap[name] = dict(ms=stats(values), percentOfGap=round(100 * sum(values) / sum(gaps), 3))
    for row, gap in zip(joined, gaps):
        if abs(sum(row.get('gapOverlapMs', {}).values()) + row['gapUncoveredMs'] - gap) > 0.0001:
            raise ValueError('Gap time does not balance')
    bridge = defaultdict(list)
    inner = defaultdict(list)
    clipped = defaultdict(list)
    prepare_residual = []
    clipped_residual = []
    for row in rows.values():
        if 'rasterPrepare' in row['ms']:
            accounted = 0
            for name, (start, end) in prepare_phases(events, row).items():
                duration = (end - start) * 1000
                inner[name].append(duration)
                accounted += duration
            prepare_residual.append(max(0, row['ms']['rasterPrepare'] - accounted))
    for row in joined:
        next_frame = rows[row['nextRequestFrameId']]
        source = browser, row['frameId']
        start_surface, end_surface = (one(events[*source, stage]) for stage in (5, 9))
        end = end_surface[0]
        request = one(requests[next_frame['receiver'], next_frame['requestSerial']])
        if request is None:
            raise ValueError('Ambiguous client request')
        accounted = 0
        phases = prepare_phases(events, next_frame) if 'rasterPrepare' in next_frame['ms'] else {}
        for name, (left, right) in phases.items():
            duration = 1000 * max(0, min(request, right) - max(end, left))
            clipped[name].append(duration)
            accounted += duration
        clipped_residual.append(max(0, row.get('gapOverlapMs', {}).get('raster', 0) - accounted))
        if not start_surface or start_surface[1] != end_surface[1] or not single_receiver:
            continue
        thread_ends = flush[end_surface[1]]
        finishes = thread_ends[bisect_left(thread_ends, start_surface[0]):bisect_right(thread_ends, end)]
        position = bisect_right(all_requests, request)
        if position == len(all_requests):
            continue
        arrivals = rs[bisect_left(rs, request):bisect_left(rs, all_requests[position])]
        if len(finishes) == len(arrivals) == 1:
            bridge['nativeFlushEndToRs'].append(1000 * (arrivals[0] - finishes[0]))
            bridge['clientRequestToRs'].append(1000 * (arrivals[0] - request))
            bridge['nativeFlushEndToStage9'].append(1000 * (end - finishes[0]))
    if settings['diagnosticRunId'] != receipt['runId']:
        raise ValueError('Backend settings belong to another run')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if archive:
        archive_events(archive, path, summary, receipt, settings, compositors, digest, chain_digest)
    return dict(inputSha256=digest, originalTraceSha256=metadata['originalTraceSha256'] if packed.exists() else digest,
                frameChainSha256=chain_digest, runId=receipt['runId'], interval=[summary['start'], summary['end']],
                browserPid=browser, compositorPids=compositors, webPids=sorted({r['webPid'] for r in rows.values() if 'webPid' in r}),
                window=window['start'], paintingBackend=settings['paintingBackendRequested'], pageGpu=settings['pageGpuPaintingEffective'],
                frameTimeline=settings['frameTimelineDiagnostic'], eventTypes=kinds, compositorMarkers=markers,
                joinedFrames=len(rows), exclusions=chain['exclusions'], segmentsMs=chain['segmentsMs'], pairedGapMs=stats(gaps),
                gapOverlap=overlap, rsStreams=[list(key) for key in streams], bridgeMs={k: stats(v) for k,v in bridge.items()},
                preparePhasesMs={name: stats(values) for name, values in inner.items()},
                preparePhasesInsideGapMs={name: dict(ms=stats(values), sumMs=round(sum(values), 6)) for name, values in clipped.items()},
                prepareWithoutPhaseMs=stats(prepare_residual), prepareWithoutPhaseInsideGapMs=stats(clipped_residual))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scroll_directory', type=Path)
    parser.add_argument('--archive', type=Path, help='Write a compact replay in a new directory')
    args = parser.parse_args()
    print(json.dumps(report(args.scroll_directory, args.archive), indent=2, sort_keys=True, allow_nan=False))
