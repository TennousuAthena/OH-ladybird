"""Host command intervals with allowlisted labels and separate raw replies."""
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path


def command_type(command):
    words = list(map(str, command))
    if words[:1] == ['shell']:
        words = words[1:]
        if len(words) == 1:
            try:
                words = shlex.split(words[0])
            except ValueError:
                return 'shell-other'
    if words == ['date', '+%s%3N']:
        return 'device-clock'
    if words == ['uitest', 'uiInput', 'keyEvent', '22']:
        return 'media-mute-key'
    if words[:4] == ['hidumper', '-s', 'AudioPolicyService', '-a']:
        if words[4:] == ['-v']:
            return 'audio-policy-volume'
        if words[4:] == ['-d']:
            return 'audio-policy-routes'
    for prefix in ('uitest uiInput swipe', 'uitest uiInput click', 'uitest uiInput keyEvent',
                   'uitest uiInput inputText', 'uitest uiInput', 'aa start', 'aa force-stop',
                   'file recv', 'file send', 'fport ls', 'fport rm', 'rport', 'param', 'pidof',
                   'snapshot_display', 'hilog', 'ps', 'rm', 'hidumper -s PowerManagerService',
                   'hidumper -s BatteryService', 'hidumper -s DisplayPowerManagerService',
                   'hidumper -s AudioPolicyService', 'hidumper -s WindowManagerService',
                   'hidumper -s RenderService', 'hidumper'):
        parts = prefix.split()
        if words[:len(parts)] == parts:
            return prefix
    return 'shell-other'


class Timeline:
    def __init__(self, directory, device):
        self.directory = Path(directory)
        self.device = device

    @contextmanager
    def interval(self, kind, receipt=None):
        event = dict(device=self.device, commandType=kind, hostWallStartNs=time.time_ns(),
                     hostMonotonicStartNs=time.monotonic_ns())
        try:
            yield event
        except BaseException as error:
            event['errorType'] = type(error).__name__
            raise
        finally:
            event.setdefault('hostMonotonicEndNs', time.monotonic_ns())
            event.setdefault('hostWallEndNs', time.time_ns())
            if receipt is not None and receipt.is_file():
                event['receipt'] = os.path.relpath(receipt, self.directory)
            try:
                with (self.directory / 'command-timing.jsonl').open('a') as stream:
                    stream.write(json.dumps(event, separators=(',', ':')) + '\n')
            except OSError as error:
                print('命令时序写入失败', type(error).__name__, file=sys.stderr)

    def run(self, argv, *, timeout, check=True):
        kind = command_type(argv[3:])
        with self.interval(kind) as event:
            result = None
            try:
                result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=check)
                return result
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                result = error
                raise
            finally:
                event.update(hostMonotonicEndNs=time.monotonic_ns(), hostWallEndNs=time.time_ns())
                if result is not None:
                    stdout, stderr = (getattr(result, key, None) or '' for key in ('stdout', 'stderr'))
                    if isinstance(stdout, bytes):
                        stdout = stdout.decode(errors='replace')
                    if isinstance(stderr, bytes):
                        stderr = stderr.decode(errors='replace')
                    event.update(returnCode=getattr(result, 'returncode', None), hdcFail='[Fail]' in stdout + stderr)
                    if kind == 'device-clock' and event['returnCode'] == 0 and re.fullmatch(r'[0-9]{13}', stdout.strip()):
                        event['deviceEpochMs'] = int(stdout.strip())
                    try:
                        folder = self.directory / 'command-receipts'
                        folder.mkdir(mode=0o700, exist_ok=True)
                        path = folder / (uuid.uuid4().hex + '.json')
                        path.write_text(json.dumps(dict(stdout=stdout, stderr=stderr), ensure_ascii=False))
                        event['receipt'] = str(path.relative_to(self.directory))
                    except OSError as error:
                        event['receiptError'] = type(error).__name__
