#!/usr/bin/env python3
"""Shared device driver for the files/clipboard emulator acceptance (2026-12-03).

Everything here is read-only against the product sources: it only talks to the
device over hdc, to the emulator CLI, and to the local fixture server.
"""

import json
import re
import shlex
import subprocess
import time
from pathlib import Path

HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'
EMULATOR = '/Applications/DevEco-Studio.app/Contents/tools/emulator/Emulator'
SDK = Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony')
BUNDLE = 'moe.kiwi.ladybird'

TABLET_INSTANCE = 'MatePad Pro 13 API 26'
MATEBOOK_INSTANCE = 'MateBook Pro API 26'


class DeviceError(RuntimeError):
    pass


def raw_hdc(target, *arguments, timeout=30):
    command = [HDC]
    if target:
        command += ['-t', target]
    command += [str(argument) for argument in arguments]
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    if result.returncode or '[Fail]' in result.stdout + result.stderr:
        raise DeviceError('hdc ' + ' '.join(command[1:]) + ' failed: '
                          + (result.stdout + result.stderr).strip()[:400])
    return result.stdout


def targets():
    output = subprocess.run([HDC, 'list', 'targets'], capture_output=True, text=True, timeout=15)
    lines = output.stdout.splitlines()
    if '[Empty]' in output.stdout or not lines:
        return []
    return [line.strip() for line in lines if line.strip() and not line.startswith('[')]


class Device:
    def __init__(self, target):
        self.target = target

    def hdc(self, *arguments, timeout=30):
        return raw_hdc(self.target, *arguments, timeout=timeout)

    def shell(self, *arguments, timeout=30):
        return self.hdc('shell', shlex.join([str(argument) for argument in arguments]), timeout=timeout)

    def shell_text(self, command, timeout=30):
        return self.hdc('shell', command, timeout=timeout)

    def param(self, name):
        return self.shell('param', 'get', name).strip()

    def device_type(self):
        return self.param('const.product.devicetype')

    def model(self):
        return self.param('const.product.model')

    def install(self, hap, timeout=600):
        return self.hdc('install', '-r', hap, timeout=timeout)

    def uninstall(self, bundle=BUNDLE, timeout=120):
        return self.hdc('uninstall', bundle, timeout=timeout)

    def force_stop(self, bundle=BUNDLE):
        try:
            self.shell('aa', 'force-stop', bundle)
        except DeviceError:
            pass

    def pidof(self, bundle=BUNDLE):
        output = self.shell_text(f'pidof {bundle} 2>/dev/null').strip()
        return int(output) if output.isdecimal() else 0

    def start_browser(self, url=None, extra_args=None, timeout=30, unlimited_memory=None):
        args = []
        # NB: passing any "--"-prefixed argument through io.qt.appArgsJson
        # currently makes the main process exit with code 2 on this build
        # (observed with --web-content-memory-limit in every position), so the
        # memory-limit escape hatch stays opt-in until argument passing is
        # fixed in the product.
        if unlimited_memory is None:
            unlimited_memory = False
        if unlimited_memory:
            args.extend(['--web-content-memory-limit', '0'])
        if url:
            args.append(url)
        if extra_args:
            args.extend(extra_args)
        command = ['aa', 'start', '-a', 'QAbility', '-b', BUNDLE, '-m', 'entry']
        if args:
            command += ['--ps', 'io.qt.appArgsJson', json.dumps(args)]
        return self.shell(*command, timeout=timeout)

    def recv(self, remote, local, bundle=None, timeout=60):
        command = ['file', 'recv']
        if bundle:
            command += ['-b', bundle]
        command += [remote, str(local)]
        return self.hdc(*command, timeout=timeout)

    def send(self, local, remote, timeout=60):
        return self.hdc('file', 'send', str(local), remote, timeout=timeout)

    def rport(self, host_port, timeout=15):
        spec = f'tcp:{host_port}'
        return self.hdc('rport', spec, spec, timeout=timeout)

    def rport_remove(self, host_port, timeout=15):
        spec = f'tcp:{host_port}'
        try:
            self.hdc('fport', 'rm', spec, spec, timeout=timeout)
        except DeviceError:
            pass

    def screenshot(self, local_path, timeout=30):
        remote = '/data/local/tmp/fc1203-screen.png'
        try:
            self.shell('uitest', 'screenCap', '-p', remote, timeout=timeout)
            self.recv(remote, local_path, timeout=timeout)
        finally:
            try:
                self.shell('rm', '-f', remote)
            except DeviceError:
                pass
        return Path(local_path)

    def dump_layout(self, local_path=None, timeout=30):
        output = self.shell('uitest', 'dumpLayout', timeout=timeout)
        match = re.search(r'saved to:(\S+)', output)
        if not match:
            raise DeviceError('uitest dumpLayout did not report a path: ' + output[:200])
        remote = match[1]
        try:
            text = self.shell_text('cat ' + shlex.quote(remote), timeout=timeout)
        finally:
            try:
                self.shell('rm', '-f', remote)
            except DeviceError:
                pass
        data = json.loads(text)
        if local_path:
            Path(local_path).write_text(json.dumps(data, ensure_ascii=False, indent=1))
        return data

    def key_event(self, *keycodes):
        return self.shell('uitest', 'uiInput', 'keyEvent', *keycodes)

    def click(self, x, y):
        return self.shell('uitest', 'uiInput', 'click', int(x), int(y))

    def long_click(self, x, y):
        return self.shell('uitest', 'uiInput', 'longClick', int(x), int(y))

    def input_text(self, text):
        return self.shell('uitest', 'uiInput', 'text', text)

    def swipe(self, x1, y1, x2, y2, velocity=600):
        return self.shell('uitest', 'uiInput', 'swipe', int(x1), int(y1), int(x2), int(y2), int(velocity))

    def window_focus(self):
        """Parse hidumper for the focused window owner. Returns (owner, dump)."""
        dump = self.shell_text('hidumper -s WindowManagerService -a -a 2>/dev/null', timeout=30)
        owner = ''
        match = re.search(r'^Focus window:\s*(\d+)', dump, re.M)
        if match:
            for line in dump.splitlines():
                window = re.match(r'^(\S+)\s+\d+\s+\d+\s+' + match[1] + r'\s', line)
                if window:
                    owner = window[1].lower()
                    break
        return owner, dump

    def layout_rows(self, data=None):
        """Flatten a uitest dumpLayout tree into row dicts."""
        if data is None:
            data = self.dump_layout()
        rows = []

        def walk(node):
            attributes = node.get('attributes', {}) if isinstance(node, dict) else {}
            rows.append({
                'type': attributes.get('type', ''),
                'text': attributes.get('text', '') or attributes.get('originalText', ''),
                'bundle': attributes.get('bundleName', ''),
                'bounds': attributes.get('bounds', ''),
                'id': attributes.get('id', ''),
                'focused': attributes.get('focused', ''),
            })
            for child in node.get('children') or []:
                walk(child)

        walk(data)
        return rows

    def foreground_bundle(self):
        """Best-effort foreground application: layout roots carry bundleName per window."""
        data = self.dump_layout()
        rows = self.layout_rows(data)
        # Application content is exposed as a `root` node tagged with the
        # owning bundle; the WindowScene/decor rows belong to the sceneboard
        # regardless of which app is in front.
        scenes = [{'bundle': row['bundle'], 'id': row['id'], 'focused': row['focused']}
                  for row in rows if row['bundle'] and row['type'] in ('WindowScene', 'root')]
        return {'scenes': scenes, 'rowCount': len(rows)}


def emulator_list():
    output = subprocess.run([EMULATOR, '-list'], capture_output=True, text=True, timeout=20)
    try:
        return json.loads(output.stdout)
    except ValueError:
        return []


def emulator_running(name):
    for entry in emulator_list():
        if entry.get('name') == name:
            value = entry.get('isRunning')
            return value == 'true' or value is True
    return False


def emulator_start(name, log_path):
    log = open(log_path, 'ab')
    return subprocess.Popen([EMULATOR, '-start', name], stdout=log, stderr=subprocess.STDOUT)


def emulator_stop(name):
    return subprocess.run([EMULATOR, '-stop', name], capture_output=True, text=True, timeout=30)


def wait_for_device(target=None, timeout=420, poll=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        current = targets()
        if target and target in current:
            return target
        if target is None and current:
            return current[0]
        time.sleep(poll)
    raise TimeoutError('no emulator target came online')


def wait_for_boot(device, timeout=420, poll=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            stage = device.shell_text('param get const.boot.completed 2>/dev/null').strip()
            if stage == '1':
                return True
        except DeviceError:
            pass
        time.sleep(poll)
    raise TimeoutError('device did not finish booting')


def wait_for_process(device, bundle=BUNDLE, timeout=60, poll=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if device.pidof(bundle):
            return True
        time.sleep(poll)
    return False


def foreground_scenes(device):
    """Bundle names of currently visible window scenes, best effort."""
    try:
        info = device.foreground_bundle()
    except DeviceError:
        return []
    return sorted({scene['bundle'] for scene in info.get('scenes', []) if scene.get('bundle')})


def wait_foreground(device, needle, timeout=30, poll=1.5):
    """Wait until some visible window scene belongs to a bundle containing needle."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        scenes = foreground_scenes(device)
        if any(needle in scene for scene in scenes):
            return scenes
        time.sleep(poll)
    return foreground_scenes(device)
