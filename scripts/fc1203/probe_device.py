#!/usr/bin/env python3
"""Probe the acceptance environment: device facts, bundle state, file-manager
behavior baselines. Read-only except for throwaway screenshots/layout dumps.

Usage: python3 scripts/fc1203/probe_device.py --device 127.0.0.1:5555 --output-dir build/files-clipboard-1203/probe-tablet
"""

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import Device, DeviceError, BUNDLE


def probe_file_manager(device, output):
    """Baseline evidence: how the system file manager reacts to explicit wants."""
    results = {}
    cases = [
        ('explicit-no-args', ['aa', 'start', '-b', 'com.huawei.hmos.filemanager', '-a', 'MainAbility']),
        ('explicit-dir-fileuri', ['aa', 'start', '-b', 'com.huawei.hmos.filemanager', '-a', 'MainAbility',
                                  '--ps', 'fileUri', 'file://docs/storage/media/100/local/files/Docs/Download']),
        ('explicit-download-alias', ['aa', 'start', '-b', 'com.huawei.hmos.filemanager', '-a', 'MainAbility',
                                     '--ps', 'fileUri', 'file://docs/storage/Users/currentUser/Download']),
    ]
    for name, command in cases:
        entry = {}
        try:
            entry['startOutput'] = device.shell(*command).strip()
        except DeviceError as error:
            entry['startError'] = str(error)
        time.sleep(2.5)
        try:
            shot = output / f'filemanager-{name}.png'
            device.screenshot(shot)
            entry['screenshot'] = shot.name
        except DeviceError as error:
            entry['screenshotError'] = str(error)
        try:
            layout = device.dump_layout(output / f'filemanager-{name}.json')
            rows = device.layout_rows(layout)
            texts = sorted({row['text'] for row in rows if row['text']})[:40]
            entry['visibleTexts'] = texts
            entry['scenes'] = device.foreground_bundle()['scenes']
        except DeviceError as error:
            entry['layoutError'] = str(error)
        device.force_stop('com.huawei.hmos.filemanager')
        time.sleep(0.6)
        results[name] = entry
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--skip-filemanager', action='store_true')
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    device = Device(args.device)

    report = {'device': args.device, 'capturedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
    for name in ('const.product.model', 'const.product.devicetype', 'const.ohos.apiversion',
                 'const.product.software.version', 'const.product.os.dist.fullversion'):
        try:
            report[name] = device.param(name)
        except DeviceError:
            report[name] = None
    try:
        report['abi'] = device.shell_text('uname -m').strip()
    except DeviceError:
        report['abi'] = None

    report['publicDownloadCandidates'] = {}
    for path in ('/storage/media/100/local/files/Docs/Download',
                 '/mnt/hmdfs/100/account/device_view/local/files/Docs/Download',
                 '/storage/Users/currentUser/Download'):
        report['publicDownloadCandidates'][path] = device.shell_text(
            f'ls -ld {path} 2>&1 | head -1').strip()

    try:
        dump = device.shell('bm', 'dump', '-n', BUNDLE)
        start = dump.index('{')
        bundle = json.loads(dump[start:])
        report['bundle'] = {
            'installed': True,
            'versionCode': bundle.get('versionCode'),
            'versionName': bundle.get('versionName'),
            'reqPermissions': bundle.get('reqPermissions'),
            'appDistributionType': bundle.get('applicationInfo', {}).get('appDistributionType'),
        }
    except (DeviceError, ValueError, KeyError):
        report['bundle'] = {'installed': False}

    if not args.skip_filemanager:
        report['fileManager'] = probe_file_manager(device, args.output_dir)

    output = args.output_dir / 'probe.json'
    output.write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'fileManager'}, ensure_ascii=False, indent=1))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
