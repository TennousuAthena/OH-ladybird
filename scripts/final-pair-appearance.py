"""从已完成的正式回归记录继续两包的 HAD-W32 系统外观验收。"""
import argparse
import fcntl
import ipaddress
import json
from pathlib import Path
import runpy
import subprocess
import sys
import uuid


pair = runpy.run_path(str(Path(__file__).with_name('final-pair-regression.py')))
read, require, digest = (pair[key] for key in ('read', 'require', 'digest'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    parser.add_argument('--device', required=True)
    parser.add_argument('--ocr', type=Path, default=pair['ROOT']/'build/read-device-screenshot')
    args = parser.parse_args()
    host, _, port = args.device.rpartition(':')
    ipaddress.ip_address(host.strip('[]'))
    require(port.isdecimal() and 0 < int(port) < 65536, '需要明确的无线端口')
    path = args.run.resolve()/'summary.json'
    with (path.parent/'appearance.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        summary = read(path)
        require(summary['mode'] == 'run' and 'counts' in summary and summary['device'] == args.device,
                '需要同一无线目标已结束的正式回归')
        inputs = []
        for edition in ('normal','gpu'):
            package = summary['packages'][edition]
            sha = package['hapSha256']
            directory = path.parent/edition
            hap = directory/'entry-default-signed.hap'
            require(digest(hap) == read(directory/'qt-plugin.json')['hapSha256'] == sha, '实包与原回归不符')
            require(package['steps']['install']['status'] == '通过' and
                    pair['installed'](directory/'install', sha) == package['steps']['install']['settings'], '缺少安装与设置基准')
            inputs.append((package, directory, hap))
        for package, directory, hap in inputs:
            row = package['steps']['appearance']
            if row['status'] == '通过':
                continue
            out = directory/('appearance-' + uuid.uuid4().hex)
            command = [sys.executable, pair['SCRIPTS']/'tablet-appearance/had.py', '--had', args.device, '--ocr', args.ocr,
                       '--output', out, '--install-hap', hap, '--baseline', directory/'install/before']
            row.update(evidence=str(out), hapSha256=package['hapSha256'])
            try:
                with out.with_suffix('.log').open('x') as log:
                    code = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT).returncode
                row['exitCode'] = code
                if code == 3:
                    row.update(status='待专项', reason='请先保存退出浏览器，并将系统设置置于前台')
                    return 2
                require(code == 0, '外观采集或恢复失败，见本次日志')
                receipt = read(out/'result.json')
                require(receipt['target'] == args.device and receipt['model'] == 'HAD-W32' and
                        receipt['hapSha256'] == package['hapSha256'] and
                        all(receipt[key+'Passed'] is True for key in ('page','toolbar','menu','settings')) and
                        receipt['browserExited'] is True and receipt['changeArmed'] is False and receipt['original'] == receipt['finalMode'] and
                        all(receipt['originalFocus'][key] == receipt['finalFocus'][key] for key in ('pid','window')),
                        '包、外观、页面事件或前台恢复回执不完整')
                for label in ('before-appearance','after-appearance'):
                    require(pair['settings'](out/label) == package['steps']['install']['settings'], '设置原字节不符')
                row.update(status='通过', reason='外观、前台和两份设置均已回读')
            except Exception as error:
                row.update(status='失败', reason=str(error))
                return 1
            finally:
                states = [item['status'] for pkg in summary['packages'].values() for item in pkg['steps'].values()]
                summary['counts'] = {state: states.count(state) for state in sorted(set(states))}
                temp = path.with_suffix('.tmp')
                temp.write_text(json.dumps(summary, ensure_ascii=False, indent=2))
                temp.replace(path)
                print(directory.name, row['status'], row['reason'], out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
