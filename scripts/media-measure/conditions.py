import json
import re
import time


class PowerDisconnected(InterruptedError):
    pass


def stop_and_settle(shell, bundle, directory, expected, stop, *, idle_since=None):
    directory.mkdir()
    pid = shell('pidof', bundle).strip()
    if pid and not pid.isdecimal():
        raise InterruptedError(f'无法识别 {bundle} 的主进程')

    def windows(label):
        dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
        (directory / (label + '-windows.txt')).write_text(dump)
        if not re.search(r'^WindowName\s+DisplayId\s+Pid\s+WinId', dump, re.M):
            raise InterruptedError('窗口表缺少 PID 和 WinId')
        return re.findall(r'^\S+\s+\d+\s+' + re.escape(pid) + r'\s+(\d+)\s+', dump, re.M) if pid else []

    former = windows('before')
    before = read_conditions(shell, directory / 'before.txt', expected, idle_since=idle_since)['lastRefresh']
    stop()
    for attempt in range(40):
        if not shell('pidof', bundle).strip() and not windows(f'exit-{attempt}'):
            break
        time.sleep(.2)
    else:
        raise InterruptedError(f'{bundle} 的进程或窗口尚未退出')

    current = before
    changes = []
    stable_since = time.monotonic()
    for sample in range(16):
        reading = read_conditions(shell, directory / f'after-{sample}.txt', expected)['lastRefresh']
        if reading != current:
            if not former or changes or reading < current:
                raise InterruptedError(f'窗口退出时出现无法归属的活动，见 {directory}')
            changes.append(dict(previous=current, observed=reading, event='window-exit'))
            current = reading
            stable_since = time.monotonic()
        if time.monotonic() - stable_since >= 4:
            if shell('pidof', bundle).strip() or windows('settled'):
                raise InterruptedError('退出稳定期内目标进程或窗口重新出现')
            read_conditions(shell, directory / 'settled.txt', expected, idle_since=current)
            receipt = dict(bundle=bundle, pid=pid, windowIds=former, changes=changes, lastRefresh=current)
            (directory / 'settled.json').write_text(json.dumps(receipt, indent=2))
            return current
        time.sleep(.5)
    raise InterruptedError(f'窗口退出后未取得四秒稳定回执，见 {directory}')


def read_conditions(shell, destination, expected, *, idle_since=None):
    power = shell('hidumper', '-s', 'PowerManagerService', '-a', '-a')
    battery = shell('hidumper', '-s', 'BatteryService', '-a', '-i')
    display = shell('hidumper', '-s', 'DisplayPowerManagerService', '-a', '-a')
    destination.write_text(power + battery + display)
    return parse_conditions(power, battery, display, destination, expected, idle_since)


def parse_conditions(power, battery, display, destination, expected=None, idle_since=None):
    supply = re.search(r'^pluggedType: ([0-9]+) *$', battery, re.M)
    if supply and int(supply[1]) != 1:
        raise PowerDisconnected(f'设备已离开交流供电，见 {destination}')
    if 'Auto Adjust Brightness: OFF' not in display.splitlines():
        raise InterruptedError(f'设备未确认关闭自动亮度，见 {destination}')
    if not (re.search(r'^Current State: AWAKE(?: |$)', power, re.M)
            and re.search(r'^ScreenOffTime: Timeout=-1ms *$', power, re.M)
            and re.search(r'^pluggedType: 1 *$', battery, re.M)):
        raise InterruptedError(f'设备未保持交流供电并持续唤醒，见 {destination}')
    fields = {}
    for key, pattern, dump in [('brightness', r'^DeviceBrightness=([0-9]+)', display),
                               ('lastScreenOff', r'^Last Screen Off: ([0-9]+)', power),
                               ('lastRefresh', r'^Last Refresh: ([0-9]+)', power),
                               ('temperatureTenthsC', r'^temperature: ([0-9]+)', battery)]:
        match = re.search(pattern, dump, re.M)
        if not match:
            raise InterruptedError(f'系统未返回 {key}，见 {destination}')
        fields[key] = int(match[1])
        if expected and key in ('brightness', 'lastScreenOff') and fields[key] != expected[key]:
            raise InterruptedError(f'{key} 从 {expected[key]} 变为 {fields[key]}，见 {destination}')
    if idle_since is not None and fields['lastRefresh'] != idle_since:
        raise InterruptedError(f'无测试输入时 Last Refresh 从 {idle_since} 变为 {fields["lastRefresh"]}，见 {destination}')
    return fields
