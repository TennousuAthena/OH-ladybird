"""离线判读一次冷启动的宿主报告和配套日志。"""
import argparse
import json
from pathlib import Path
import re
import sys


def assess(mode, report, log, run_id=None):
    parent = report['pid']
    if type(parent) is not int or parent <= 0 or (run_id and report.get('diagnosticRunId') != run_id):
        raise ValueError('宿主 PID 或启动标识不匹配')
    marker = 'OHLadybird.NativeReady '
    children = []
    for line in re.sub(r'\x1b\[[0-9;]*m', '', log).splitlines():
        if marker not in line:
            continue
        record = json.loads(line.split(marker, 1)[1])
        if record['role'] != 'WebContent':
            continue
        pid, uid, owner, parent_uid = (record[k] for k in ('pid', 'uid', 'parentPid', 'parentUid'))
        if (any(type(value) is not int for value in (pid, uid, owner, parent_uid))
                or pid <= 0 or pid == parent or owner != parent or min(uid, parent_uid) < 0 or uid == parent_uid
                or any(record.get(k) is not True for k in ('independentUid', 'startupTokenVerified',
                                                           'uiSocketTypeVerified', 'isolationVerified'))):
            raise ValueError(f'WebContent 身份或启动校验不符，PID {pid}')
        count = record['gcMarkerThreads']
        source = record['gcMarkerConfigSource']
        if type(count) is not int or not (source == 'environment' and count == 2 if mode == 'ON'
                                          else source == 'default' and 1 <= count <= 8):
            raise ValueError(f'WebContent PID {pid}，实际配置 {source}/{count}，预期 {mode}')
        children.append({'pid': pid, 'uid': uid, 'source': source, 'threads': count})
    if not children:
        raise ValueError('缺少 WebContent 的宿主就绪回执')
    return {'mode': mode, 'parentPid': parent, 'runId': report.get('diagnosticRunId'), 'webContent': children}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('ON', 'OFF'))
    parser.add_argument('capture', type=Path, help='同次导出的 browser-loader-report.json 和 browser-startup.log 目录')
    parser.add_argument('--run-id', help='与采集时记录的 diagnosticRunId 核对')
    args = parser.parse_args()
    try:
        result = assess(args.mode, json.loads((args.capture / 'browser-loader-report.json').read_text()),
                        (args.capture / 'browser-startup.log').read_text(), args.run_id)
    except (ValueError, OSError, TypeError, KeyError) as error:
        sys.exit(f'未通过：{error}')
    print(json.dumps(result, ensure_ascii=False, indent=2))
