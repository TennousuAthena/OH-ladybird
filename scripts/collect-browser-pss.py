#!/usr/bin/env python3
import argparse
import json
import re
import runpy
import subprocess
import time
from pathlib import Path


def processes(table, bundle):
    rows = {}
    for line in table.splitlines():
        fields = line.split(None, 3)
        if len(fields) == 4 and all(field.isdecimal() for field in fields[:3]):
            pid, parent, uid = map(int, fields[:3])
            rows[pid] = (parent, uid, fields[3].strip())
    app_uids = {uid for _, uid, name in rows.values() if name == bundle}
    if len(app_uids) != 1:
        raise ValueError('无法确定唯一的应用 UID')
    selected = {pid for pid, (_, uid, name) in rows.items()
                if uid in app_uids or name.startswith(bundle + ':')}
    while True:
        children = {pid for pid, (parent, _, _) in rows.items() if parent in selected}
        if children <= selected:
            return {pid: rows[pid] for pid in sorted(selected)}
        selected.update(children)


def main():
    parser = argparse.ArgumentParser(description='采集可按应用 UID、进程名称和父子关系归属的 PSS')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--device', required=True)
    parser.add_argument('--bundle', choices=['moe.kiwi.ladybird', 'com.huawei.hmos.browser'], required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    timeline = runpy.run_path(str(Path(__file__).with_name('command_timing.py')))['Timeline'](out, args.device)

    def capture(filename, *command):
        result = timeline.run([args.hdc, '-t', args.device, 'shell', *command], timeout=30, check=False)
        (out / filename).write_text(result.stdout + result.stderr)
        result.check_returncode()
        return result.stdout

    def snapshot(label):
        return processes(capture('processes-' + label + '.txt', 'ps', '-A', '-o', 'PID,PPID,UID,NAME'), args.bundle)

    summary = {'bundle': args.bundle, 'device': args.device, 'processes': [], 'attributedPssKiB': None}
    started = time.monotonic()
    try:
        before = snapshot('before')
        for pid, (parent, uid, name) in before.items():
            dump = capture(f'mem-{pid}.txt', 'hidumper', '--mem', str(pid))
            column = re.search(r'^[ 	]*Total[ 	]+([0-9]+)[ 	]+', dump, re.MULTILINE)
            if not column or 'Pss' not in dump:
                raise ValueError(f'缺少进程 {pid} 的 PSS 总计')
            summary['processes'].append(dict(pid=pid, ppid=parent, uid=uid, name=name, pssKiB=int(column[1])))
        if snapshot('after') != before:
            raise ValueError('采样期间应用进程集合发生变化')
        summary['attributedPssKiB'] = sum(row['pssKiB'] for row in summary['processes'])
    except (ValueError, subprocess.SubprocessError) as error:
        summary['error'] = str(error)
    summary['samplingMs'] = round(1000 * (time.monotonic() - started))
    (out / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    print(json.dumps(summary, ensure_ascii=False))
    return int('error' in summary)


if __name__ == '__main__':
    raise SystemExit(main())
