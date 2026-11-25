import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import time


BUNDLE = 'moe.kiwi.ladybird'
PRIVATE = '/data/storage/el2/base/files/'
SETTINGS = ('browser-performance-options.json', 'browser-experimental.json')


def settings_hashes(hdc):
    hashes = {}
    with TemporaryDirectory() as temp:
        for name in SETTINGS:
            local = Path(temp) / name
            try:
                hdc('file', 'recv', '-b', BUNDLE, PRIVATE + name, local)
            except (RuntimeError, subprocess.CalledProcessError) as exc:
                message = (str(exc) if isinstance(exc, RuntimeError) else
                           (exc.stdout or '') + (exc.stderr or ''))
                if not any(name in line and 'out of the application directory' not in line.lower()
                           and re.search(r'no such file|does not exist|not exist\b', line, re.I)
                           for line in message.splitlines()):
                    raise
                hashes[name] = {'present': False, 'sha256': None}
            else:
                hashes[name] = {'present': True, 'sha256': hashlib.sha256(local.read_bytes()).hexdigest()}
    return hashes


def verify_window(hdc, directory, rid, expected, phase, early=None):
    path = directory / ('0050-loader-' + phase + '.json')
    for attempt in range(12):
        hdc('file', 'recv', '-b', BUNDLE, PRIVATE + 'browser-loader-report.json', path)
        report = json.loads(path.read_bytes())
        pid = report.get('pid')
        if (report.get('diagnosticRunId') == rid and str(pid) == hdc('shell', 'pidof ' + BUNDLE).strip()
                and type(pid) is int and pid > 0):
            active = report.get('performanceOptionsActive', {})
            if (active.get('highRefreshWindow') is not expected
                    or report.get('highRefreshWindowCommandLineOverride') is not expected):
                raise ValueError('0050 本轮启动覆盖与实际配置不符')
            windows = [w for w in report.get('windows', []) if w.get('class') == 'Ladybird::BrowserWindow']
            if windows and all(w.get('nativeWindowVsyncEnabled') is True
                               and w.get('nativeWindowGpuImageSharingBackend') is False for w in windows):
                if early is not None and (report.get('earlyVsyncRequested') is not (early == 'on') or
                        any(w.get('earlyVsyncActive') is not (early == 'on') for w in windows)):
                    raise ValueError('提前 VSync 请求与窗口生效值不符')
                saved = report['performanceOptionsSaved']['highRefreshWindow']
                if type(saved) is not bool:
                    raise ValueError('0050 缺少有效的保存值')
                return dict(pid=pid, highRefreshWindow=expected, softwareWindowVsync=True,
                            strideCopyRequested=report.get('strideCopyRequested'),
                            earlyVsyncActive=windows[0].get('earlyVsyncActive'),
                            saved=saved, differsFromSaved=saved != expected)
        if attempt < 11:
            time.sleep(.5)
    raise ValueError('未能核对本轮 run ID、PID 和软件窗口 VSync 路径')
