"""Choose a tested scroll default for both editions before packaging."""
import argparse
import contextlib
import io
import json
import hashlib
import os
import sys
import tempfile
from pathlib import Path

from swipe_pairs import schedule, summarize


HAPS = {'normal': '7db16d7b2840c6c450f52050318bf22d7d7236e40d4e165c5efea81a3643faae',
        'gpu': 'b4d514d2d7659f283e9b270e232020773f1a8a896c1d7dd185ff796a04b56bda'}


TRACE_HAPS = {'normal': 'cbf316773a15dd01a5fe4d75989ec85a8455b83274ebe4ac59fc6b85445dba08',
              'gpu': '970b2fa711bc8400466023fabfd97c7b852057a2445cd73fbe625bae7351a634'}


def header(choice):
    return ('#pragma once\n\n'
            f'static constexpr bool default_high_refresh_window = {str(choice == "refresh").lower()};\n'
            f'static constexpr bool default_stride_copy = {str(choice == "copy").lower()};\n'
            f'static constexpr bool default_early_vsync = {str(choice == "early").lower()};\n')


def choose(reports, early=False):
    scores = {}
    for name in (('early',) if early else ('refresh', 'copy')):
        rows = [report['comparisons'][name] for report in reports]
        if all(row['intervalFps']['pairedOnMinusOff']['min'] > 0 and
               row['p95Ms']['pairedOnMinusOff']['median'] <= 0 for row in rows):
            scores[name] = min(row['intervalFps']['pairedOnOverOff']['median'] for row in rows)
    leaders = [name for name, score in scores.items() if score == max(scores.values())]
    return leaders[0] if len(leaders) == 1 else 'off'


def load_session(path, edition, fixtures, early):
    selection = json.loads((path / 'selection.json').read_bytes())
    legacy = selection['schema'] == 2 and selection['sha256'] == HAPS[edition] and not early
    current = (selection['schema'] == 3 and selection['sha256'] == TRACE_HAPS[edition]
               and selection['earlyPairs'] is early and selection['frameIds'] is False)
    if (not (legacy or current) or selection['pairs'] != schedule(early) or selection['edition'] != edition
            or selection['fixtureSha256'] != fixtures):
        raise ValueError(f'{edition} 的会话计划、包或测试页不匹配')
    with contextlib.redirect_stdout(io.StringIO()):
        if summarize(path):
            raise ValueError(f'{edition} 配对不完整')
    return json.loads((path / 'swipe-summary.json').read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('select', 'rollback'))
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--normal', type=Path)
    parser.add_argument('--gpu', type=Path)
    parser.add_argument('--early-pairs', action='store_true')
    args = parser.parse_args()
    base = args.source / 'probes/browser'
    target = base / 'ScrollReleaseDefaults.h'
    if not target.is_file() or target.read_text() not in {header(name) for name in ('refresh', 'copy', 'early', 'off')}:
        parser.error('目标源码缺少已集成的默认值头文件，或头文件含其他修改')
    choice = 'off'
    error = None
    if args.action == 'select':
        if not args.normal or not args.gpu:
            parser.error('select 需要 --normal 和 --gpu 两个会话')
        try:
            fixtures = {name: hashlib.sha256((base/name).read_bytes()).hexdigest()
                        for name in ('benchmark-launcher.html', 'navigation-comparison.html')}
            reports = [load_session(path, edition, fixtures, args.early_pairs) for edition, path in [('normal', args.normal), ('gpu', args.gpu)]]
            if reports[0]['selection']['device'] != reports[1]['selection']['device']:
                raise ValueError('两包采集设备不一致')
            choice = choose(reports, args.early_pairs)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            error = str(exc)
    content = header(choice)
    if content != target.read_text():
        with tempfile.NamedTemporaryFile(dir=base, mode='w', delete=False) as tmp:
            tmp.write(content)
        os.chmod(tmp.name, target.stat().st_mode & 0o777)
        os.replace(tmp.name, target)
    print(json.dumps(dict(selected=choice, source=str(target), error=error), ensure_ascii=False))
    return 2 if error else 0


if __name__ == '__main__':
    sys.exit(main())
