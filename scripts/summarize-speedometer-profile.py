#!/usr/bin/env python3
"""Summarize inclusive sample trees and compositor receive timers."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median


SUITES = ('React-Stockcharts-SVG', 'NewsSite-Next', 'TodoMVC-jQuery')
FRAME = re.compile(r'^([ +!:|]*)([0-9]+) (.*)')
RECEIVE = re.compile(r'DISPLAY_LIST_RECEIVE bytes=([0-9]+) chunks=([0-9]+) sent=([0-9]+) adopt=([0-9]+) µs install=([0-9]+) µs')


def sample_counts(path):
    frames = []
    totals = Counter()
    def finish_frame():
        _, _, remaining, js_leaf = frames.pop()
        if remaining < 0:
            raise ValueError('调用树子项大于父项')
        if js_leaf:
            totals['mainNamedJSLeaf'] += remaining

    tree = path.read_text().split('Call graph:', 1)[1].split('Total number in stack', 1)[0]
    for line in tree.splitlines():
        match = FRAME.fullmatch(line)
        if not match:
            if line.strip():
                raise ValueError(f'无法识别调用树行 {line[:80]}')
            continue
        indent, count, symbol = match.groups()
        if symbol.startswith('Thread_'):
            while frames:
                finish_frame()
            main = 'com.apple.main-thread' in symbol
            if main:
                totals['mainThreadSamples'] += int(count)
            continue
        depth = len(indent)
        while frames and frames[-1][0] >= depth:
            finish_frame()
        if frames:
            frames[-1][2] -= int(count)
        previous = frames[-1][1] if frames else set()
        labels = set(previous)
        if main and ('JS::call_impl(' in symbol or 'Vm14run_executable ' in symbol):
            labels.add('mainJS')
        if main and ('Document::update_layout' in symbol or 'Document::update_style' in symbol):
            labels.add('mainStyleLayout')
        if main and '::set_inner_html(' in symbol:
            labels.add('mainInnerHTML')
        if main and 'HTMLParser::try_parse_html_fragment_fast_into_detached_nodes(' in symbol:
            labels.add('mainDetachedFragment')
        if {'mainJS', 'mainStyleLayout'} <= labels:
            labels.add('mainJSAndStyleLayout')
        if '(in libskia.dylib)' in symbol:
            labels.add('skia')
        if 'IPC::ConnectionBase::handle_messages(' in symbol:
            labels.add('ipcDispatch')
        if {'ipcDispatch', 'skia'} <= labels:
            labels.add('skiaAndDispatch')
        if 'libjs_jit' in symbol:
            labels.add('jitCompiler')
        for label in labels - previous:
            totals[label] += int(count)
        js_leaf = main and (symbol.startswith(('JS::', 'js_')) or 'libjs_rust' in symbol.split('  (in ')[0])
        frames.append([depth, labels, int(count), js_leaf])
    while frames:
        finish_frame()
    return totals


def summarize(directory):
    report = {}
    for suite in SUITES:
        series = {}
        for process in ('WebContent', 'Compositor'):
            counts = Counter()
            paths = list(directory.glob(f'{suite}-{process}-*.sample'))
            if not paths:
                raise ValueError(f'缺少 {suite} {process} 样本')
            for path in paths:
                counts.update(sample_counts(path))
            series[process] = dict(counts)
        records = [tuple(map(int, row)) for row in RECEIVE.findall((directory / f'{suite}.log').read_text())]
        sizes, chunks, sent, adopt, install = zip(*records)
        series['displayListReceive'] = dict(count=len(records), logicalBytes=sum(sizes),
            logicalChunks=sum(chunks), sentChunks=sum(sent), adoptUs=sum(adopt), installUs=sum(install),
            medianHandlerUs=median(a + b for a, b in zip(adopt, install)))
        report[suite] = series
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    print(json.dumps(summarize(parser.parse_args().directory), indent=2))
