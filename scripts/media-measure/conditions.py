import re


class PowerDisconnected(InterruptedError):
    pass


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
