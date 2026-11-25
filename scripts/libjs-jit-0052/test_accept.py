#!/usr/bin/env python3
"""离线运行真机入口，用 HDC 替身验证收据、失败路径和逐字节恢复。"""
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shlex
import shutil
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import accept

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg==')


class ReplayDevice(accept.Device):
    def __init__(self, args, original):
        super().__init__(args)
        self.files = original.copy()
        self.pid = 20
        self.running = False
        self.installed = False
        self.bad_reason = None
        self.menu = True
        self.forwards = set()

    def hdc(self, *args):
        if args == ('fport', 'ls'):
            return ' '.join(self.forwards)
        if args[0] == 'rport':
            self.forwards.add(args[1])
        elif args[:2] == ('fport', 'rm'):
            self.forwards.remove(args[2])
        elif args[:2] == ('install', '-r'):
            self.installed = True
            return 'install bundle successfully'
        elif args[:2] == ('file', 'recv'):
            if args[2] == '-b':
                name = Path(args[4]).name
                if name == accept.REPORT:
                    self.tick()
                Path(args[-1]).write_bytes(self.files[name])
            else:
                Path(args[-1]).write_bytes(b'\xff\xd8synthetic fixture\xff\xd9')
        elif args[:2] == ('file', 'send'):
            self.files[Path(args[-1]).name] = Path(args[-2]).read_bytes()
        elif args[0] == 'shell':
            command = shlex.split(args[1])
            if command[:2] == ['aa', 'force-stop']:
                self.running = False
            elif command[0] == 'pidof':
                return str(self.pid) if self.running else ''
            elif command[:2] == ['aa', 'start']:
                self.running = True
                self.pid += 1
                flags = json.loads(command[-1])
                self.token = flags[0].split('=')[1]
                if '--reset-performance-test-settings' in flags:
                    self.files.pop(accept.PERF, None)
                self.reset = '--reset-performance-test-settings' in flags
                self.requested = self.preferences().get('options', {}).get('javascriptJit', False)
                self.testing = self.installed and flags[-1].startswith('http:') and bool(self.out.joinpath('off').exists())
                self.tick_count = 0
            elif command[0] not in ('rm', 'snapshot_display'):
                raise AssertionError(command)
        else:
            raise AssertionError(args)
        return ''

    def preferences(self):
        return json.loads(self.files.get(accept.PERF, b'{"schemaVersion":1,"options":{}}'))

    def tick(self):
        self.tick_count += 1
        confirmed = self.testing and not self.requested and self.tick_count >= 3
        if confirmed:
            prefs = self.preferences()
            prefs['javascriptJitConsentVersion'] = 1
            prefs['options']['javascriptJit'] = True
            self.files[accept.PERF] = json.dumps(prefs).encode()
        child = self.pid + 100
        jit = dict(requested=self.requested, active=False, reason=(self.bad_reason or 'acl-denied') if self.requested else 'disabled', errno=0)
        windows = [dict(title='JIT0052-' + self.token, webContentViews=1, snapshotPid=self.pid, snapshotSaved=True,
                        **{'class': 'Ladybird::BrowserWindow'})]
        if self.testing and self.tick_count == 2:
            windows.append(dict(title='开启 JavaScript 即时编译？'))
        report = dict(pid=self.pid, diagnosticRunId=self.token, windows=windows, webContentJit=dict(jit, pid=child),
                      performanceOptionsRequested=dict(javascriptJit=self.requested), performanceOptionsActive=dict(javascriptJit=False),
                      performanceOptionsSaved=dict(javascriptJit=self.preferences()['options'].get('javascriptJit', False)),
                      performanceOptionsRestartRequired=confirmed, javascriptJitConsentConfirmed=confirmed,
                      performanceOptionsFilePresent=accept.PERF in self.files, performanceOptionsTestResetPerformed=self.reset,
                      qtEventLoopObserved=True, performanceOptionsCommandLineOverride=False)
        if self.menu is not None:
            report['performanceOptionsMenuInstalled'] = self.menu
        self.files[accept.REPORT] = json.dumps(report).encode()
        ready = dict(role='WebContent', pid=child, parentPid=self.pid, libJsJit=jit, startupTokenVerified=True, isolationVerified=True)
        self.files[accept.LOG] = ('OHLadybird.NativeReady ' + json.dumps(ready)).encode()
        self.files['browser-window.png'] = PNG


class Acceptance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.args = SimpleNamespace(device='fixture', hap=root/'fixture.hap', output=root/'evidence', hdc='never-invoke')
        self.args.hap.write_bytes(b'synthetic')
        self.original = {accept.EXPERIMENT: b'{ "untouched":true }\r\n',
                         accept.PERF: b'{ "schemaVersion":1,"options":{"future":true,"javascriptJit":true},"javascriptJitConsentVersion":1 }\r\n'}

    def exercise(self, bad=None, menu=True):
        device = ReplayDevice(self.args, self.original)
        device.bad_reason = bad
        device.menu = menu
        def sign(hap, out):
            (out/'signature.log').write_text('fixture verify-app success')
            accept.write(out/'signing.json', dict(bundle=accept.BUNDLE, granted=False, declared=False, variant=False))
        with patch.object(accept, 'Device', return_value=device), patch.object(accept, 'verify_package', side_effect=sign):
            try:
                return accept.run(self.args)
            finally:
                self.assertEqual(device.forwards, set())
                for name in (accept.EXPERIMENT, accept.PERF):
                    self.assertEqual(device.files.get(name), self.original.get(name))

    def test_full_run_and_reject_stale_or_damaged_evidence(self):
        self.assertTrue(self.exercise()['passed'])
        out = self.args.output
        for file, change in [('on/' + accept.LOG, lambda b: b.replace(b'WebContent', b'MediaServer')),
                             ('on/page.png', lambda b: b[:-5]), ('restored/' + accept.EXPERIMENT, lambda b: b.rstrip()),
                             ('confirmed.json', lambda b: b.replace(b'"javascriptJitConsentConfirmed": true', b'"javascriptJitConsentConfirmed": false'))]:
            with self.subTest(file=file):
                path = out/file
                original = path.read_bytes()
                path.write_bytes(change(original))
                with self.assertRaises(ValueError):
                    accept.replay(out)
                path.write_bytes(original)

    def test_absent_performance_file(self):
        del self.original[accept.PERF]
        self.assertTrue(self.exercise()['passed'])

    def test_wrong_reason_still_restores(self):
        with self.assertRaisesRegex(ValueError, 'secure-shield'):
            self.exercise('secure-shield')

    def check_menu_gate(self, menu):
        with self.assertRaisesRegex(ValueError, 'performanceOptionsMenuInstalled=true'):
            self.exercise(menu=menu)
        self.assertTrue((self.args.output/'menu-report.json').exists())
        self.assertFalse((self.args.output/'default-settings.json').exists())
        self.assertFalse((self.args.output/'off').exists())

    def test_missing_menu_stops_before_settings(self):
        self.check_menu_gate(None)

    def test_false_menu_stops_before_settings(self):
        self.check_menu_gate(False)


@unittest.skipUnless(os.environ.get('JIT_FINAL_PAIR_EVIDENCE'), '需要最终双包失败轮截图')
class FinalPairScreens(unittest.TestCase):
    def exercise(self, edition, focus_loss):
        archive = Path(os.environ['JIT_FINAL_PAIR_EVIDENCE'])/edition/'jit'
        with tempfile.TemporaryDirectory() as scratch, ExitStack() as cleanup:
            out = Path(scratch)
            device = accept.Device(SimpleNamespace(output=out, ui_ocr=accept.SCRIPTS.parent/'build/read-device-screenshot'))
            (out/'off').mkdir()
            report = accept.read(archive/'off'/accept.REPORT)
            accept.write(out/'off'/accept.REPORT, report)
            pid = report['pid']
            clicks = []
            captures = []
            lost = False

            def shell(*args):
                nonlocal lost
                if args[0] == 'hidumper':
                    if captures and captures[-1] == 'settings-off' and focus_loss and (focus_loss == 'permanent' or not lost):
                        lost = True
                        return 'Focus window: 7'
                    return f'ladybird0 0 {pid} 31 1 102 0 1 0 [ 0 75 2280 1710 ]\nFocus window: 31'
                if args[:3] == ('uitest', 'uiInput', 'click'):
                    clicks.append(tuple(map(int, args[3:])))

            def recv(*args):
                name = args[-1].stem
                captures.append(name)
                shutil.copyfile(archive/(name+'.jpeg'), args[-1])

            with patch.object(device, 'shell', side_effect=shell), patch.object(device, 'hdc', side_effect=recv), patch.object(accept.time, 'sleep'), patch.object(device, 'wait', side_effect=StopIteration):
                if focus_loss == 'permanent':
                    with self.assertRaisesRegex(ValueError, 'settings-off'):
                        device.click_settings('off', cleanup)
                    self.assertEqual(len(clicks), 2)
                else:
                    with self.assertRaises(StopIteration):
                        device.click_settings('off', cleanup)
                    self.assertEqual(len(clicks), 3)
                    self.assertEqual(clicks[-1], (952, 1140) if edition == 'normal' else (954, 1176))
                    self.assertEqual(captures.count('settings-off'), 2 if focus_loss else 1)

    def test_normal_real_pixels(self):
        self.exercise('normal', None)

    def test_gpu_focus_returns_requires_new_capture(self):
        self.exercise('gpu', 'transient')

    def test_gpu_focus_stays_elsewhere_no_click(self):
        self.exercise('gpu', 'permanent')


@unittest.skipUnless(os.environ.get('JIT0052_MANUAL_EVIDENCE'), '需要指定手工真机证据目录')
class ManualArchive(unittest.TestCase):
    def setUp(self):
        self.original = Path(os.environ['JIT0052_MANUAL_EVIDENCE']).resolve()
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.out = Path(scratch.name)
        for item in self.original.iterdir():
            (self.out/item.name).symlink_to(item, target_is_directory=item.is_dir())

    def replace(self, name, value):
        path = self.out/name
        path.unlink()
        accept.write(path, value)

    def test_unattended_click_path_with_archived_screen_pixels(self):
        with tempfile.TemporaryDirectory() as scratch, ExitStack() as cleanup:
            out = Path(scratch)
            device = accept.Device(SimpleNamespace(output=out, ui_ocr=accept.SCRIPTS.parent/'build/read-device-screenshot'))
            for stage, report_name, captures, count in (
                    ('off', 'default-report', ['menu-open', 'settings-off', 'jit-consent', 'jit-saved'], 4),
                    ('on', 'plain-report', ['menu-requested', 'settings-requested'], 2)):
                (out/stage).mkdir()
                report = accept.read(self.original/(report_name+'.json'))
                report['diagnosticRunId'] = stage
                accept.write(out/stage/accept.REPORT, report)
                images = iter(captures)
                clicks = []
                def shell(*args):
                    if args[0] == 'hidumper':
                        return (self.original/'window-before.txt').read_text().replace('23125', str(report['pid']))
                    if args[:3] == ('uitest', 'uiInput', 'click'):
                        clicks.append(args[3:])
                def hdc(*args):
                    self.assertEqual(args[:2], ('file', 'recv'))
                    shutil.copyfile(self.original/(next(images)+'.jpeg'), args[-1])
                with patch.object(device, 'shell', side_effect=shell), patch.object(device, 'hdc', side_effect=hdc), patch.object(device, 'wait', return_value=report):
                    device.click_settings(stage, cleanup)
                self.assertEqual(len(clicks), count)
                self.assertIsNone(next(images, None))

    def test_http_rejects_stale_data_url_launch(self):
        self.replace('http-report.json', accept.read(self.original/'js-report.json'))
        with self.assertRaises((KeyError, ValueError, TypeError)):
            accept.replay_manual(self.out, None)

    def test_menu_must_be_installed(self):
        report = accept.read(self.original/'default-report.json')
        del report['performanceOptionsMenuInstalled']
        self.replace('default-report.json', report)
        with self.assertRaisesRegex(ValueError, 'performanceOptionsMenuInstalled'):
            accept.replay_manual(self.out, None)

    def test_http_rejects_wrong_returned_value(self):
        report = accept.read(self.original/'http-report.json')
        results = self.out/'js-results'
        results.unlink()
        results.mkdir()
        filename = report['diagnosticRunId'] + '.json'
        payload = accept.read(self.original/'js-results'/filename)
        next(item for item in payload['result'] if item['name'] == '0005-js')['detail'] = 21
        accept.write(results/filename, payload)
        with self.assertRaisesRegex(ValueError, 'JavaScript 计算'):
            accept.manual_page(self.out, report)


if __name__ == '__main__':
    unittest.main()
