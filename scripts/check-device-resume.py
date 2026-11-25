#!/usr/bin/env python3
import argparse
import json
import re
import shlex
import subprocess
import time
from pathlib import Path


def field(dump, name, pattern):
    match = re.search('^' + name + ': *(' + pattern + ')', dump, re.MULTILINE)
    if not match:
        raise ValueError('缺少系统字段 ' + name)
    return match[1]


def main():
    args = argparse.ArgumentParser(description='只读核对接电与无人操作时长，并保存两次原始回执')
    args.add_argument('--device', required=True)
    args.add_argument('--scroll', action='store_true', help='两次观察均需交流供电、自动亮度关闭且亮度相同')
    args.add_argument('--current', action='store_true', help='主代理确认设备已交回项目后，读取本次滚动条件')
    args.add_argument('--output-dir', required=True, type=Path)
    args.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    options = args.parse_args()
    if options.current and not options.scroll:
        args.error('--current 仅用于 --scroll')
    options.output_dir.mkdir(parents=True, exist_ok=True)
    prior_dirs = sorted(options.output_dir.glob('[0-9]*'), key=lambda directory: int(directory.name))
    now = time.time()
    previous = None
    if prior_dirs:
        prior_dir = prior_dirs[-1]
        prior = prior_dir / 'result.json'
        if prior.is_file():
            previous = json.loads(prior.read_text())
            if previous['device'] != options.device:
                raise ValueError('证据目录包含其他设备')
        interval = 300 if previous and previous['plugged'] else 600
        if not options.current and now - int(prior_dir.name) / 1000 < interval:
            print(f'距上次采样不足 {interval} 秒，保留原回执')
            return 2
    folder = options.output_dir / str(int(now * 1000))
    folder.mkdir()

    def dump(service, argument):
        command = shlex.join(['hidumper', '-s', service, '-a', argument])
        run = subprocess.run([options.hdc, '-t', options.device, 'shell', command], capture_output=True, text=True, timeout=30)
        (folder / (service + '.txt')).write_text(run.stdout + run.stderr)
        run.check_returncode()
        return run.stdout

    power = dump('PowerManagerService', '-a')
    battery = dump('BatteryService', '-i')
    sample = dict(device=options.device, time=time.time(), plugged=int(field(battery, 'pluggedType', '[0-9]+')),
                  state=field(power, 'Current State', '[A-Z]+'), timeout=field(power, 'ScreenOffTime', 'Timeout=-?[0-9]+ms'),
                  refresh=int(field(power, 'Last Refresh', '[0-9]+')), lastOff=int(field(power, 'Last Screen Off', '[0-9]+')))
    ready = bool(previous and previous['plugged'] and sample['plugged'] and sample['state'] == 'AWAKE'
                 and previous['state'] == 'AWAKE' and previous['timeout'] == sample['timeout'] == 'Timeout=-1ms'
                 and sample['refresh'] == previous['refresh'] and sample['lastOff'] == previous['lastOff']
                 and sample['time'] - previous['time'] >= 300)
    if options.scroll:
        display = dump('DisplayPowerManagerService', '-a')
        brightness = re.search(r'^DeviceBrightness=([0-9]+) *$', display, re.M)
        sample.update(autoBrightnessOff='Auto Adjust Brightness: OFF' in display.splitlines(),
                      brightness=int(brightness[1]) if brightness else None)
        ready = bool(ready and previous['plugged'] == sample['plugged'] == 1
                     and previous.get('autoBrightnessOff') is True and sample['autoBrightnessOff']
                     and sample['brightness'] is not None and previous.get('brightness') == sample['brightness'])
        sample['scrollReady'] = ready
        reconnect = sample['plugged'] != 1 or bool(previous and (previous['plugged'] != 1 or previous.get('powerRecoveryPending')))
        sample['powerRecoveryPending'] = reconnect and not ready
        if options.current and not reconnect:
            ready = (sample['plugged'] == 1 and sample['state'] == 'AWAKE' and sample['timeout'] == 'Timeout=-1ms'
                     and sample['autoBrightnessOff'] and sample['brightness'] is not None)
            sample.update(scrollCurrent=ready, scrollReady=False)
    sample.update(ready=ready, keepAwakeVerified=ready, idleForProject=ready, lastScreenOff=sample['lastOff'])
    if previous:
        sample['previousTime'] = previous['time']
    (folder / 'result.json').write_text(json.dumps(sample, indent=2) + chr(10))
    print(json.dumps(sample))
    return 0 if ready else 2


if __name__ == '__main__':
    raise SystemExit(main())
