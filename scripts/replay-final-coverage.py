"""主机复核 #11/#19 的原始证据；参数为全新输出目录。"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile


SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--holder', type=Path, default=ROOT/'build/had-fixed16.qkvvEaA5/19-report.json')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True)
    stats = runpy.run_path(str(SCRIPTS/'summarize-final-performance.py'))
    rounds = stats['speedometer']
    read, require = stats['read'], stats['require']
    archive = ROOT/'docs/evidence/speedometer-three/rounds.tar.gz'
    with tempfile.TemporaryDirectory() as temp, tarfile.open(archive) as tar, archive.open('rb') as stream:
        selected = [entry for entry in tar if entry.isfile() and Path(entry.name).parent.name in ('guesttrace', 'mach-final')]
        tar.extractall(temp, members=selected, filter='data')
        profile = runpy.run_path(str(SCRIPTS/'summarize-speedometer-profile.py'))['summarize'](Path(temp)/'guesttrace')
        mach = rounds['host'](Path(temp)/'mach-final')
        for suite in rounds['SUITES']:
            require(mach[suite]['machSend']['count'] > 0 and profile[suite]['displayListReceive']['count'] > 0,
                    f'{suite} 缺少 IPC 收发记录')
        save(out/'sanitizer-diagnostics.json', dict(archiveSha256=hashlib.file_digest(stream, 'sha256').hexdigest(), sampling=profile, mach=mach))
    rows = read(ROOT/'build/speedometer-ipc0047-five/summary.json')
    readings = []
    for row in rows:
        raw = read(ROOT/'build/accept-final-d8ecca134-device/results'/(row['runId']+'.json'))
        require(row['completed'] and all(raw[k] == row[k] for k in ('score','suite','runId','valid')), '0047 网页回传不符')
        readings.append(dict(browser=row['browser'], pair=row['pair'], runId=row['runId'], score=row['score'], **rounds['full_run_readings'](raw)))
    require(len(rows) == 10 and len({row['runId'] for row in rows}) == 10 and all(
        {row['browser'] for row in rows if row['pair'] == pair} == {'ladybird','system'} for pair in range(1,6)), '0047 五对不完整')
    save(out/'0047-five-pairs.json', readings)
    for mutation in ('scoreOnly','nineIterations','missingPhase'):
        damaged = copy.deepcopy(raw)
        if mutation == 'scoreOnly':
            del damaged['details']
        elif mutation == 'nineIterations':
            damaged['details'].pop()
        else:
            del damaged['details'][5]['tests']['TodoMVC-jQuery']['tests']['Adding100Items']['tests']['Async']
        try:
            rounds['full_run_readings'](damaged)
        except (ValueError, KeyError):
            continue
        raise ValueError('误收损坏的 Speedometer 回执 ' + mutation)
    sessions = stats['holder_sessions'](args.holder.resolve(), None)
    require(len(sessions) == 2, '缺少 #19 前后批次')
    inventory = read(ROOT/'docs/evidence/jetstream-0047/parser-0054-device-mirrors.json')
    require(hashlib.sha256(args.holder.read_bytes()).hexdigest() == inventory['mirrorOnlyReportSha256'], '#19 报告摘要不同')
    for relative, expected in inventory['sha256'].items():
        with (args.holder.parent/relative).open('rb') as stream:
            require(hashlib.file_digest(stream, 'sha256').hexdigest() == expected, f'#19 原件摘要不同 {relative}')
    for session in sessions.values():
        for site in ('go','lua','python'):
            page = session['pages'][site]
            require(page.get('pairs') == 5 and set(page.get('metrics', {})) == {'responseStartMs','domMs','loadMs','pssKiB'},
                    f'{site} 五对原件复核失败 {page.get("error", "")}')
    save(out/'0054-diagnostic-sessions.json', sessions)
    for name in ('test-final-performance.py','test-summarize-final-performance.py','test-final-pair-regression.py',
                 'test-final-mobile-regression.py','gc-hap-pair/test-report.py','window-acceptance/test_evidence.py',
                 'test-parser-0054-report.py'):
        with (out/(Path(name).stem+'.log')).open('x') as log:
            subprocess.run([sys.executable, SCRIPTS/name], stdout=log, stderr=subprocess.STDOUT, check=True)
    subprocess.run([sys.executable, SCRIPTS/'final-pair-regression.py', 'replay', '--pair', ROOT/'build/device-batch-release',
                    '--history', ROOT/'build', '--output', out/'historical-pair'], check=True)
    print(out)


if __name__ == '__main__':
    main()
