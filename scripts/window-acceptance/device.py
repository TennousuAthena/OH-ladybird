import json
import re
import shlex
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

BUNDLE = 'moe.kiwi.ladybird'


def owned_lock(dump, window):
    header = re.search(r'RUNNING LOCK DUMP:\s+totalSize=(\d+) validSize=(\d+)', dump)
    if not header:
        raise ValueError('无法识别系统锁表')
    total, valid = map(int, header.groups())
    rows = re.findall(r'^\s*index=(\d+) time=\d+ type=(\S+) name=(.*?) uid=\d+ pid=\d+ state=(\d+)\s*$', dump, re.M)
    if valid > total or [int(row[0]) for row in rows] != list(range(1, total + 1)) or (
            'Dump Proxy List:' if total else 'Lock List is Empty.') not in dump:
        raise ValueError('系统锁表不完整')
    name = re.compile(r'windowLock_' + re.escape(window) + r'(?:_[0-9]+)?')
    states = [state for _, kind, label, state in rows if kind == 'SCREEN' and name.fullmatch(label)]
    if any(state not in ('0', '1') for state in states):
        raise ValueError('本窗口的锁状态未知')
    return '1' in states


def run(args, url, port, temp, report, receipt, stop):
    report['target'] = args.device

    def hdc(*command):
        result = subprocess.run([args.hdc, '-t', args.device, *command], capture_output=True,
                                text=True, check=True, timeout=20)
        if '[Fail]' in result.stdout + result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def shell(*command):
        return hdc('shell', shlex.join(command))

    def bring_back():
        shell('aa', 'start', '-b', BUNDLE, '-a', 'QAbility')

    def sample(stage, foreground, locked):
        deadline = time.monotonic() + 8
        while True:
            windows = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
            power = shell('hidumper', '-s', 'PowerManagerService', '-a', '-r')
            for suffix, data in [('windows', windows), ('power', power)]:
                (args.output / f'{stage}-{suffix}.txt').write_text(data + '\n')
            focus = re.search(r'^Focus window:\s*(\d+)\s*$', windows, re.M)
            pid = shell('pidof', BUNDLE)
            if not pid.isdecimal() or not focus:
                raise ValueError('无法确认进程或焦点窗口')
            window = report.get('window', focus[1])
            rows = re.findall(r'^\S+[ \t]+\d+[ \t]+' + pid + '[ \t]+' + window + r'[ \t]+(.*)$', windows, re.M)
            active = owned_lock(power, window)
            focused_rows = re.findall(r'^\S+[ \t]+\d+[ \t]+(\d+)[ \t]+' + focus[1] + r'[ \t]+', windows, re.M)
            correct_focus = (focus[1] == window and len(rows) == 1 if foreground else
                             len(focused_rows) == 1 and focused_rows[0] != pid and focus[1] != window)
            identity = pid == report.get('pid', pid) and correct_focus
            info = dict(pid=pid, window=window, focus=focus[1], active=active, passed=identity and active == locked)
            report[stage] = info
            if info['passed']:
                report.update(pid=pid, window=window)
                return rows[0] if foreground else None
            if time.monotonic() >= deadline:
                if identity and stage != 'baseline':
                    return
                raise RuntimeError(f'{stage} 窗口或锁未达到预期 {info}')
            time.sleep(.3)

    binary = temp / 'gamepad-count'
    subprocess.run([str(args.native / 'llvm/bin/aarch64-unknown-linux-ohos-clang'),
                    str(Path(__file__).with_name('gamepads.c')), '-lohgame_controller.z', '-o', str(binary)], check=True)
    with ExitStack() as cleanup:
        dump = shell('bm', 'dump', '-n', BUNDLE)
        manifest = json.loads(dump[dump.index('{'):])
        permissions = manifest['reqPermissions']
        if not isinstance(permissions, list) or not all(isinstance(item, str) for item in permissions):
            raise ValueError('无法识别包权限列表')
        report['requestedPermissions'] = permissions
        report['bundleVersionCode'] = manifest.get('versionCode')
        remote = '/data/local/tmp/window-' + temp.name
        shell('mkdir', remote)
        cleanup.callback(shell, 'rmdir', remote)
        probe = remote + '/count'
        cleanup.callback(shell, 'rm', '-f', probe)
        hdc('file', 'send', str(binary), probe)
        shell('chmod', '700', probe)
        try:
            count = shell(probe)
            report['nativeGamepads'] = int(count) if count.isdecimal() else count
        except (RuntimeError, subprocess.SubprocessError) as error:
            report['nativeGamepads'] = {'error': str(error)}
        endpoint = f'tcp:{port}'
        if endpoint in hdc('fport', 'ls').split():
            raise RuntimeError('回环端口已被转发')
        hdc('rport', endpoint, endpoint)
        cleanup.callback(hdc, 'fport', 'rm', endpoint, endpoint)
        shell('aa', 'start', '-a', 'QAbility', '-b', BUNDLE, '-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([url]))
        receipt('ready')
        def pause_page():
            if 'paused' not in report.get('pages', {}):
                stop()
                receipt('paused')

        cleanup.callback(pause_page)
        row = sample('baseline', True, False)
        geometry = re.search(r'\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]', row)
        if not geometry:
            raise ValueError('无法识别窗口尺寸')
        left, top, width, height = map(int, geometry.groups())
        shell('uitest', 'uiInput', 'click', str(left + width // 2), str(top + height // 2))
        receipt('playing')
        sample('acquired', True, True)
        with ExitStack() as foreground:
            foreground.callback(bring_back)
            shell('uitest', 'uiInput', 'keyEvent', '1')
            sample('background', False, False)
        receipt('returned')
        sample('resumed', True, True)
        stop()
        receipt('paused')
        sample('released', True, False)
