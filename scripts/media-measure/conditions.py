import re


def read_conditions(shell, destination, expected):
    power = shell('hidumper', '-s', 'PowerManagerService', '-a', '-a')
    battery = shell('hidumper', '-s', 'BatteryService', '-a', '-i')
    display = shell('hidumper', '-s', 'DisplayPowerManagerService', '-a', '-a')
    destination.write_text(power + battery + display)
    if not (re.search(r'^Current State: AWAKE(?: |$)', power, re.M)
            and re.search(r'^ScreenOffTime: Timeout=-1ms *$', power, re.M)
            and re.search(r'^pluggedType: 1 *$', battery, re.M)):
        raise RuntimeError(f'设备未保持交流供电并持续唤醒，见 {destination}')
    fields = {}
    for key, pattern, dump in [('brightness', r'^DeviceBrightness=([0-9]+)', display),
                               ('lastScreenOff', r'^Last Screen Off: ([0-9]+)', power),
                               ('temperatureTenthsC', r'^temperature: ([0-9]+)', battery)]:
        match = re.search(pattern, dump, re.M)
        if not match:
            raise RuntimeError(f'系统未返回 {key}，见 {destination}')
        fields[key] = int(match[1])
        if expected and key != 'temperatureTenthsC' and fields[key] != expected[key]:
            raise RuntimeError(f'{key} 从 {expected[key]} 变为 {fields[key]}，见 {destination}')
    return fields
