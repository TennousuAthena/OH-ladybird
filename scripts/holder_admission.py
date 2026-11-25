"""HAD-W32 持机轮询、主机回执核对与交机准入。"""
import argparse
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from zoneinfo import ZoneInfo


HOLDER = Path(__file__).resolve().parents[1] / 'build/acceptance-24-holder/resume40'
SERVICES = {'battery': ('BatteryService', '-i'), 'power': ('PowerManagerService', '-a'),
            'windows': ('WindowManagerService', '-a'), 'display': ('DisplayPowerManagerService', '-a'),
            'routes': ('AudioPolicyService', '-d')}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def single(raw, pattern):
    matches = re.findall(pattern, raw, re.M)
    require(len(matches) == 1, '字段缺失或不唯一 ' + pattern)
    return matches[0]


def power_state(battery, power):
    require(single(battery, r'^pluggedType: *(\d+) *$') == '1', '未接 AC')
    require(single(power, r'^Current State: *(\w+)\b.*$') == 'AWAKE', '未保持 AWAKE')
    require(single(power, r'^ScreenOffTime: *(\S+) *$') == 'Timeout=-1ms', 'ScreenOffTime 未保持 -1ms')
    return tuple(single(power, '^' + name + r': *(\d+) *$') for name in ('Last Refresh', 'Last Screen Off'))


def focus(raw):
    wid = single(raw, r'^Focus window: *(\d+) *$')
    rows = [line.split() for line in raw.splitlines() if line.split()[3:4] == [wid] and '[' in line]
    require(len(rows) == 1 and 'lock' not in rows[0][0].lower(), '焦点锁屏或无法唯一确认')
    return wid


def app_rows(raw):
    return [line.split() for line in raw.splitlines() if line.split()[4:5] == ['1'] and '[' in line]


def originals(raw, project=None):
    require(focus(raw) == '605', '原焦点不是 605')
    rows = [row[:7] + row[8:] for row in app_rows(raw) if tuple(row[:6]) != project and
            (row[0].startswith('browser') or row[2] == '22533')]
    require(sorted(row[3] for row in rows) == list(map(str, range(605, 611))), '六窗不齐或存在陌生浏览器窗口')
    return sorted(rows)


def reference_windows(root):
    raw = (root/'before-project-windows.txt').read_text()
    inspector = (root/'return44/system-project-inspector.txt').read_text()
    project = tuple(single(inspector, '^'+field+r': *(\S+) *$') for field in
                    ('WindowName', 'DisplayId', 'Pid', 'WinId', 'Type', 'Mode'))
    require(project == ('browser10', '0', '22533', '682', '1', '102') and
            re.search(r'\| accessibilityText: Mirror project\s+第 1 项 共 1 项\s*$', inspector, re.M), '缺归档项目窗身份')
    return originals(raw), {tuple(row[:6]) for row in app_rows(raw)}, project


def split_snapshot(raw, keys):
    parts = re.split(r'^__holder_(\w+)__ *$', raw, flags=re.M)
    require('[Fail]' not in raw and parts[1::2] == keys, '现场 HDC 回执缺失')
    return dict(zip(keys, parts[2::2]))


class TargetMissing(ValueError):
    pass


def missing(raw):
    return re.fullmatch(r'\[Fail\]\[E001005\][^\r\n]*', raw.strip()) is not None


def snapshot(hdc, device, admission, archive=None):
    keys = list(SERVICES) if admission else ['battery', 'power', 'windows']
    command = ' && '.join('echo __holder_' + k + '__ && hidumper -s %s -a %s' % SERVICES[k] for k in keys)
    proc = subprocess.run([hdc, '-t', device, 'shell', command], capture_output=True, text=True,
                          timeout=25 if admission else 4)
    raw = proc.stdout + proc.stderr
    if archive is not None:
        (archive/'hidumper.txt').write_text(raw)
    if missing(raw):
        raise TargetMissing('E001005：指定目标未连接')
    proc.check_returncode()
    return split_snapshot(raw, keys)


def admission_sample(raw, reference):
    times = power_state(raw['battery'], raw['power'])
    require(single(raw['display'], r'^Auto Adjust Brightness: *(ON|OFF) *$') == 'ON', '交机自动亮度不是 ON')
    six, known, project = reference
    actual = [tuple(row[:6]) for row in app_rows(raw['windows'])]
    require(len(actual) == len(set(actual)) and set(actual) <= known | {project}, '重复或陌生应用窗')
    require(originals(raw['windows'], project) == six, '六窗身份、几何或状态与交还基线不同')
    route = single(raw['routes'], r'^Highest priority output device: *(\w+) *$')
    require(route in ('SPEAKER', 'BLUETOOTH_A2DP'), '未知最高优先输出 '+route)
    return dict(times=times, priorityOutput=route, project682=project in actual)


def check_pair(first, second, elapsed):
    require(elapsed >= 600 and first == second, '两次交流供电及 Last Refresh/Last Screen Off 未稳定满 600 秒')


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    temp.replace(path)


PERIOD = 1800
TARGET = '192.168.2.121:40679'
STATE = HOLDER / 'power64'

TRUSTED_ID = ('ohos.boot.sn', '0ff5d3482c0aa0ca4aee26c8aa470ebb225a4f50d98486c81c4c83a96e4159fc')


def missing_phase(streak):
    first = datetime.fromtimestamp(streak[1], ZoneInfo('Asia/Hong_Kong')).isoformat()
    return f'设备不可达 E001005；连续 {streak[0]} 轮，首次 {first}'


def sole_target(raw):
    lines = raw.strip().splitlines()
    require(len(lines) == 1 and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}', lines[0]),
            '已连接目标不是唯一有效标识')
    return lines[0]


def identity(hdc, device, folder):
    key, digest = TRUSTED_ID
    for prop, name, expected in [('const.product.model', 'model', 'HAD-W32'), (key, 'stableIdSha256', digest)]:
        result = subprocess.run([hdc, '-t', device, 'shell', 'param', 'get', prop],
                                capture_output=True, text=True, timeout=4)
        value = result.stdout.strip()
        require(result.returncode == 0 and not result.stderr.strip() and value and len(value.splitlines()) == 1
                and '[Fail]' not in value, '身份字段读取失败 '+prop)
        actual = hashlib.sha256(value.encode()).hexdigest() if name == 'stableIdSha256' else value
        (folder/(name+'.txt')).write_text(actual+'\n')
        require(actual == expected, '归档身份不符 '+prop)


def verified_target(folder, device):
    if device == TARGET:
        require(not (folder/'original-hidumper.txt').exists(), '备用回执被标记为原地址')
        return
    require(missing((folder/'original-hidumper.txt').read_text())
            and sole_target((folder/'targets.txt').read_text()) == device
            and (folder/'model.txt').read_text().strip() == 'HAD-W32'
            and (folder/'stableIdSha256.txt').read_text().strip() == TRUSTED_ID[1], '备用目标身份回执不符')


def offline_streak(next_tick):
    """Walk contiguous scheduled attempts backwards; never reuse an admission sample."""
    end = int(next_tick)
    found = []
    legacy = HOLDER/'power47'
    older = {}
    for directory in legacy.glob('????????-??????'):
        stamp = datetime.strptime(directory.name, '%Y%m%d-%H%M%S').replace(tzinfo=ZoneInfo('Asia/Hong_Kong')).timestamp()
        older[int(stamp)] = directory
    while True:
        expected = end - PERIOD
        receipt = STATE/(str(expected)+'.json')
        if receipt.exists():
            row = json.loads(receipt.read_bytes())
            folder = STATE/str(expected)
            if row.get('phaseCode') is not None:
                if row['phaseCode'] != 'E001005':
                    break
                path = folder/'original-hidumper.txt'
                if not path.exists():
                    path = folder/'hidumper.txt'
            else:
                if row.get('device') != TARGET or row.get('phase') != '现场 HDC 回执缺失':
                    break
                path = folder/'hidumper.txt'
            if not path.exists() or not missing(path.read_text()):
                break
            end = expected
        else:
            candidates = [stamp for stamp in older if abs(stamp-expected) <= 2]
            if len(candidates) != 1:
                break
            end, = candidates
            paths = [older[end]/(service+'.txt') for service in ('BatteryService', 'PowerManagerService')]
            if not all(path.is_file() and missing(path.read_text().split('exitCode=')[0]) for path in paths):
                break
        found.append(end)
    return len(found), found[-1] if found else None


def last_verified_target():
    for receipt in sorted(STATE.glob('[0-9]*.json'), reverse=True):
        row = json.loads(receipt.read_bytes())
        device = row.get('device')
        if device == TARGET and row.get('phaseCode') in ('NOT_ADMITTED', 'READY'):
            return TARGET
        if device and device != TARGET:
            try:
                verified_target(STATE/receipt.stem, device)
            except (OSError, ValueError):
                continue
            return device
    return TARGET


def probe(hdc, reference, folder, device=TARGET):
    folder.mkdir()
    start = time.monotonic()
    if device != TARGET:
        identity(hdc, device, folder)
    raw = snapshot(hdc, device, True, folder)
    return dict(device=device, reference='before-project-windows.txt', started=start, ended=time.monotonic(),
                directory=str(folder), **admission_sample(raw, reference))


def poll_round(hdc, reference, folder, previous, tick, streak):
    state = dict(ready=False, device=TARGET, previous=None, sample=None, observation=None,
                 phaseCode='HDC_ERROR', e001005Count=0, e001005First=None)
    folder.mkdir()
    start = time.monotonic()
    try:
        try:
            raw = snapshot(hdc, TARGET, True, folder)
        except TargetMissing:
            (folder/'hidumper.txt').rename(folder/'original-hidumper.txt')
            state.update(phaseCode='E001005', e001005Count=streak[0]+1, e001005First=streak[1] if streak[0] else tick)
            targets = subprocess.run([hdc, 'list', 'targets'], capture_output=True, text=True, timeout=4)
            (folder/'targets.txt').write_text(targets.stdout+targets.stderr)
            require(targets.returncode == 0 and not targets.stderr.strip(), '已连接目标列表读取失败')
            candidate = sole_target(targets.stdout)
            require(candidate != TARGET, '原地址仍不可达')
            identity(hdc, candidate, folder)
            state['device'] = candidate
            try:
                raw = snapshot(hdc, candidate, True, folder)
            except TargetMissing:
                raise
            except (OSError, ValueError, subprocess.SubprocessError):
                state.update(phaseCode='HDC_ERROR', e001005Count=0, e001005First=None)
                raise
        state.update(phaseCode='NOT_ADMITTED', e001005Count=0, e001005First=None)
        current = dict(device=state['device'], reference='before-project-windows.txt', started=start,
                       ended=time.monotonic(), directory=str(folder), **admission_sample(raw, reference))
        if state['device'] != TARGET:
            current['stableIdSha256'] = (folder/'stableIdSha256.txt').read_text().strip()
        state['observation'] = current
        pair(previous, current)
        state.update(ready=True, phaseCode='READY', phase='现场双读通过，等待唯一持机入口', previous=previous, sample=current)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        label = missing_phase((state['e001005Count'], state['e001005First'])) if state['phaseCode'] == 'E001005' else state['phaseCode']
        state['phase'] = label+'：'+str(error)
    return state


def pair(previous, current):
    require(previous and previous['device'] == current['device'], '须有上一轮连续合格回执')
    require(previous.get('stableIdSha256') == current.get('stableIdSha256'), '双读单机身份已变化')
    require(previous['priorityOutput'] == current['priorityOutput'], '最高优先输出已切换')
    check_pair(tuple(previous['times']), tuple(current['times']), current['started']-previous['ended'])


def monitor(first_due, hdc):
    due = first_due
    previous = None
    state = dict(pid=os.getpid(), lease=uuid.uuid4().hex, device=TARGET, intervalSeconds=PERIOD, ready=False,
                 firstRead=first_due, phase='等待原定时刻', deviceReads=0)
    reference = reference_windows(HOLDER)
    with (HOLDER/'power43/monitor.lock').open('r+') as owner:
        fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(due > time.time(), '未能在原定时刻前取得排他锁')
        streak = offline_streak(due)
        state.update(phaseCode='WAITING', e001005Count=streak[0], e001005First=streak[1], lastVerifiedDevice=last_verified_target())
        if streak[0]:
            state.update(phaseCode='E001005', phase=missing_phase(streak)+'；等待原定时刻')
        owner.seek(0)
        owner.truncate()
        owner.write(state['lease'])
        owner.flush()
        with (STATE/'session.lock').open('a') as session:
            while True:
                state['nextRead'] = due
                write(STATE/'status.json', state)
                time.sleep(max(0, due-time.time()))
                tick = due
                due += PERIOD
                while due <= time.time():
                    previous = None
                    due += PERIOD
                case = STATE / str(int(tick))
                state.update(ready=False, phaseCode='WAITING', phase='等待', sample=None, previous=None, observation=None)
                try:
                    fcntl.flock(session, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    if (STATE/'claimed').exists():
                        previous = None
                        (STATE/'claimed').unlink()
                    state['deviceReads'] += 1
                    state.update(poll_round(hdc, reference, case, previous, int(tick), streak))
                    if state['phaseCode'] in ('NOT_ADMITTED', 'READY') or state['device'] != TARGET:
                        state['lastVerifiedDevice'] = state['device']
                except (OSError, ValueError, subprocess.SubprocessError) as error:
                    state.update(phaseCode='POLL_ERROR', phase=str(error), e001005Count=0, e001005First=None)
                finally:
                    state['nextRead'] = due
                    write(STATE/(str(int(tick))+'.json'), state)
                    write(STATE/'status.json', state)
                    fcntl.flock(session, fcntl.LOCK_UN)
                previous = state['observation'] if due == tick + PERIOD else None
                streak = (state['e001005Count'], state['e001005First']) if due == tick + PERIOD else (0, None)


def eligible():
    state = json.loads((STATE/'status.json').read_bytes())
    with (HOLDER/'power43/monitor.lock').open('r') as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            require(owner.read() == state['lease'], '排他锁已交给其他进程')
        else:
            raise ValueError('轮询持有人已离开')
    os.kill(state['pid'], 0)
    require(state['ready'] is True and state['intervalSeconds'] == PERIOD
            and state['nextRead']-PERIOD <= time.time() < state['nextRead']
            and not (STATE/'claimed').exists(), '持机轮询未放行：'+state['phase'])
    reference = reference_windows(HOLDER)
    for sample, offset in ((state['previous'], 2), (state['sample'], 1)):
        directory = STATE / str(int(state['nextRead'] - offset*PERIOD))
        require(str(directory) == sample['directory'] and sample['device'] == state['device'], '双读不属于本目标或相邻轮次')
        verified_target(directory, sample['device'])
        evidence = split_snapshot((directory/'hidumper.txt').read_text(), list(SERVICES))
        values = admission_sample(evidence, reference)
        require(tuple(sample['times']) == values['times'] and all(sample[k] == values[k] for k in ('priorityOutput','project682')), '回执与原表不同')
        require(sample['started'] <= sample['ended'] <= time.monotonic(), '无效的取样时间')
    pair(state['previous'], state['sample'])
    require(time.monotonic()-state['sample']['ended'] < PERIOD, '单调时钟下回执已过期')
    return state['sample']


def running_sample(raw, last_off):
    _, observed_off = power_state(raw['battery'], raw['power'])
    require(observed_off == last_off, '入场后曾熄屏')
    return focus(raw['windows'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--monitor-at', type=float, metavar='UNIX_TIME')
    modes.add_argument('--poll-only', action='store_true')
    modes.add_argument('--output', type=Path)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    opts = parser.parse_args()
    if opts.monitor_at is not None:
        require(opts.monitor_at > time.time(), '原定时刻已过，拒绝补读')
        STATE.mkdir(exist_ok=True)
        monitor(opts.monitor_at, opts.hdc)
    elif opts.poll_only:
        try:
            with (STATE/'session.lock').open('r') as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                sample = eligible()
                print(json.dumps(dict(ready=True, sample=sample, action='从手册第1步重新核对', playbackAuthorized=False),
                                 ensure_ascii=False))
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(json.dumps(dict(ready=False, reason=str(error)), ensure_ascii=False))
            return 2
    else:
        require(os.environ.get('OH_LADYBIRD_HOST_LEDGER'), '缺外层主机台账')
        with (STATE/'session.lock').open('r') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            sample = eligible()
            (STATE/'claimed').touch(exist_ok=False)
            reference = reference_windows(HOLDER)
            fresh = probe(os.environ['HDC'], reference, opts.output, sample['device'])
            require(tuple(fresh['times']) == tuple(sample['times']) and fresh['priorityOutput'] == sample['priorityOutput'],
                    '放行后出现活动、熄屏或路由切换')
            write(opts.output/'admitted.json', dict(poll=sample, start=fresh))
            return subprocess.call(['/bin/bash', '--noprofile', '--norc'], env=dict(os.environ, DEVICE=sample['device'], OH_LADYBIRD_HOLDER_GATE=str(opts.output.resolve())))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as error:
        sys.exit('持机准入关闭：' + str(error))
