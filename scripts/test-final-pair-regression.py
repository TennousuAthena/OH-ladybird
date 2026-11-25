import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('pair', Path(__file__).with_name('final-pair-regression.py'))
pair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pair)


class PairRun(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root/'out'
        pdf = self.root/'Tests/LibWeb/Layout/input/pdf-viewer.pdf'
        pdf.parent.mkdir(parents=True)
        pdf.touch()
        self.target = '192.0.2.7:40500'
        self.conditions = self.root/'conditions.json'
        self.conditions.write_text(json.dumps(dict(device=self.target, deviceClass='2in1', idleForProject=True, keepAwakeVerified=True)))
        self.sha = {}
        for edition, preset in [('normal', 'ohos-browser'), ('gpu', 'ohos-browser-webgl-shared-gpu')]:
            hap = self.root/preset/pair.SIGNED
            hap.parent.mkdir(parents=True)
            hap.write_bytes(edition.encode())
            self.sha[edition] = pair.digest(hap)
            (self.root/preset/'qt-plugin.json').write_text(json.dumps(dict(hapSha256=self.sha[edition])))

    def snapshot(self, dest):
        dest.mkdir(parents=True)
        for name in pair.SETTINGS:
            (dest/name).write_bytes(b'{ "original": true } ')
        return pair.settings(dest)

    def exercise(self, fail=None, changed=False):
        def execute(command, log, hdc):
            edition = log.parent.name
            name = log.stem
            dest = log.parent/name
            if name == 'install':
                self.assertEqual(command[2], self.target)
                baseline = self.snapshot(dest/'before')
                self.snapshot(dest/'after')
                (dest/'install.log').write_text('install bundle successfully')
                (dest/'package.sha256').write_text(self.sha[edition])
            else:
                self.assertEqual(command[command.index('--device')+1], self.target)
                self.assertEqual(command[command.index('--hdc')+1], hdc)
                baseline = pair.settings(log.parent/'install/before')
            if name == 'startup':
                for side in ('before', 'after'):
                    self.snapshot(dest/('settings-' + side))
                data = dict(device=self.target, suppliedHapSha256=self.sha[edition], observationChecksPassed=True,
                            readyCount=10, attemptCount=10, settingsBefore=baseline, settingsAfter=baseline)
                (dest/'summary.json').write_text(json.dumps(data))
            if name == 'jit':
                self.assertIn('--ui-ocr', command)
                dest.mkdir()
                (dest/'acceptance.json').write_text(json.dumps(dict(device=self.target, passed=True, uiClicks=True,
                                                                    restored=baseline, hapSha256=self.sha[edition])))
            if name == 'geometry':
                dest.mkdir()
                (dest/'summary.json').write_text(json.dumps([dict(rect=[0,0,w,750], qt=[w,750], fontHeight=18,
                                                                  dpr=1.9, safeArea=[0]*4) for w in range(600,605)]))
            return int(fail == name)

        def audit(args, directory, baseline):
            if changed and directory.name == 'settings-after-jit':
                raise ValueError('测试设置被改变')
        argv = ['pair', 'run', '--pair', str(self.root), '--device', self.target, '--source', str(self.root),
                '--conditions', str(self.conditions), '--output', str(self.output), '--hdc', '/usr/bin/false', '--ocr', '/usr/bin/false']
        with patch.object(sys, 'argv', argv), patch.object(pair, 'execute', side_effect=execute), patch.object(pair, 'audit_settings', side_effect=audit), patch.object(pair, 'execute_ime', return_value=0), contextlib.redirect_stdout(io.StringIO()):
            code = pair.main()
        return code, pair.read(self.output/'summary.json')['packages']

    def test_edition_and_manual_status(self):
        code, packages = self.exercise()
        self.assertEqual(code, 2)
        for edition, package in packages.items():
            for name, row in package['steps'].items():
                self.assertEqual(row['hapSha256'], self.sha[edition])
                self.assertEqual(row['status'], '待专项' if name == 'appearance' else '待手工' if name in pair.MANUAL else '通过')
            self.assertEqual('gpu-loss' in package['steps'], edition == 'gpu')

    def test_settings_failure_blocks_next_package(self):
        code, packages = self.exercise(changed=True)
        self.assertEqual(code, 1)
        self.assertEqual(packages['normal']['steps']['jit']['status'], '失败')
        self.assertEqual(packages['gpu']['steps']['install']['status'], '未执行')

    def test_independent_failure_is_retained(self):
        code, packages = self.exercise(fail='https')
        self.assertEqual(code, 1)
        for package in packages.values():
            self.assertEqual(package['steps']['https']['status'], '失败')
            self.assertEqual(package['steps']['pixels']['status'], '通过')

    def test_reject_wrong_second_package_before_install(self):
        (self.root/'ohos-browser-webgl-shared-gpu'/pair.SIGNED).write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, '实包'):
            self.exercise()
        self.assertFalse((self.output/'normal/install').exists())


if __name__ == '__main__':
    unittest.main()
