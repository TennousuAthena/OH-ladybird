import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from swipe_pairs import verify_conditions


SCRIPTS = Path(__file__).resolve().parents[1]
gate = runpy.run_path(str(SCRIPTS / 'scroll_conditions.py'))
resume = runpy.run_path(str(SCRIPTS / 'check-device-resume.py'))['main']


class ConditionsReplay(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.power = chr(10).join(['Current State: AWAKE', 'ScreenOffTime: Timeout=-1ms', 'Last Screen Off: 40', 'Last Refresh: 90', ''])
        self.battery = chr(10).join(['pluggedType: 1', 'temperature: 270', ''])
        self.display = chr(10).join(['Auto Adjust Brightness: OFF', 'DeviceBrightness=2', ''])
        self.assertEqual(self.observe(1000), 2)
        self.assertEqual(self.observe(1299), 2)
        self.assertEqual(self.observe(1300), 0)
        self.proof = self.root / 'idle/1300000/result.json'

    def shell(self, *args):
        command = ' '.join(map(str, args))
        return next(value for service, value in [('DisplayPower', self.display), ('Battery', self.battery),
                    ('PowerManager', self.power)] if service in command)

    def observe(self, seconds, *, current=False):
        args = ['resume', '--scroll', '--device', 'fixture', '--output-dir', str(self.root / 'idle')]
        if current:
            args.append('--current')
        def transport(argv, **kwargs):
            return subprocess.CompletedProcess(argv, 0, self.shell(argv[-1]), '')
        with patch.object(sys, 'argv', args), patch('time.time', return_value=seconds), patch('subprocess.run', transport):
            return resume()

    def test_restore_waits_for_new_idle_proof(self):
        import hashlib
        import measure
        packages = self.root / 'packages'
        report = packages / 'normal/final-verification/comparison.json'
        report.parent.mkdir(parents=True)
        hap = self.root / 'device-batch-release/ohos-browser/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap'
        hap.parent.mkdir(parents=True)
        hap.write_bytes(b'fixture')
        report.write_text(json.dumps({'baseSha256': hashlib.sha256(hap.read_bytes()).hexdigest()}))
        args = ['measure', 'restore', 'normal', 'fixture', '--package-dir', str(packages), '--conditions', str(self.proof)]
        installer = Mock()
        def transport(argv, **kwargs):
            if argv[0] == 'bash':
                self.assertEqual(Path(argv[1]).name, 'install-browser-preserving-settings.sh')
                timeline, = Path(argv[-1]).parent.glob('gate-*/command-timing.jsonl')
                self.assertEqual(len(timeline.read_text().splitlines()), 3)
                installer(argv)
                return subprocess.CompletedProcess(argv, 0)
            self.assertEqual(argv[1:4], ['-t', 'fixture', 'shell'])
            return subprocess.CompletedProcess(argv, 0, self.shell(*argv[4:]), '')
        with patch.object(sys, 'argv', args), patch('subprocess.run', transport):
            self.assertEqual(self.observe(1301, current=True), 0)
            args[-1] = str(self.root / 'idle/1301000/result.json')
            measure.main()
            self.assertEqual(installer.call_count, 1)
            timeline, = packages.rglob('command-timing.jsonl')
            rows = list(map(json.loads, timeline.read_text().splitlines()))
            services = ['PowerManagerService', 'BatteryService', 'DisplayPowerManagerService'] * 2
            self.assertEqual([row['commandType'] for row in rows], ['hidumper -s ' + name for name in services])
            self.assertEqual(len({row['receipt'] for row in rows}), len(services))
            for row, service in zip(rows, services):
                self.assertEqual(row['device'], 'fixture')
                self.assertEqual(row['returnCode'], 0)
                self.assertLessEqual(row['hostMonotonicStartNs'], row['hostMonotonicEndNs'])
                self.assertEqual(json.loads((timeline.parent / row['receipt']).read_text())['stdout'], self.shell(service))
            installer.reset_mock()
            self.battery = self.battery.replace('pluggedType: 1', 'pluggedType: 0')
            with patch('time.time', return_value=1500), self.assertRaises(InterruptedError):
                measure.main()
            self.battery = self.battery.replace('pluggedType: 0', 'pluggedType: 1')
            with self.assertRaises(InterruptedError):
                measure.main()
            self.assertEqual(self.observe(1510, current=True), 0)
            args[-1] = str(self.root / 'idle/1510000/result.json')
            with self.assertRaises(InterruptedError):
                measure.main()
            installer.assert_not_called()
            self.power = self.power.replace('90', '91')
            self.assertEqual(self.observe(1810), 2)
            self.assertEqual(self.observe(2110), 0)
            args[-1] = str(self.root / 'idle/2110000/result.json')
            measure.main()
            self.assertEqual(installer.call_count, 1)
            args[-1] = str(self.proof)
            measure.main()
            self.assertEqual(installer.call_count, 2)

    def test_normal_session_keeps_project_input_cursor(self):
        self.assertEqual(self.observe(1301, current=True), 0)
        single = self.root / 'idle/1301000/result.json'
        path = gate['open_gate'](self.root, 'fixture', single)
        def check(name, **kwargs):
            return gate['checkpoint'](path, self.root / name, shell=self.shell, **kwargs)
        check('before')
        self.power = self.power.replace('90', '94')
        check('project-click', after_input=True)
        self.assertEqual(gate['open_gate'](self.root, 'fixture', self.proof), path)
        self.assertEqual(check('next-arm')['lastRefresh'], 94)
        with patch.object(self, 'display', self.display.replace('OFF', 'ON')), self.assertRaises(InterruptedError):
            check('auto')
        check('normal-again')
        self.power = self.power.replace('94', '95')
        with patch('time.time', return_value=1310), self.assertRaisesRegex(InterruptedError, 'Last Refresh'):
            check('external-input')
        with self.assertRaises(InterruptedError):
            gate['open_gate'](self.root, 'fixture', single)
        with self.assertRaises(InterruptedError):
            check('old-proof', after_input=True)
        self.assertEqual(self.observe(1311, current=True), 0)
        with self.assertRaises(InterruptedError):
            gate['open_gate'](self.root, 'fixture', self.root / 'idle/1311000/result.json')
        self.assertEqual(self.observe(1611), 0)
        gate['open_gate'](self.root, 'fixture', self.root / 'idle/1611000/result.json')
        self.assertEqual(check('handed-back')['lastRefresh'], 95)

    def test_faults_during_idle_and_input(self):
        for index, (attr, old, new, after_input) in enumerate([
                ('battery', 'pluggedType: 1', 'pluggedType: 2', False), ('display', 'OFF', 'ON', True),
                ('display', '=2', '=3', True), ('power', '40', '41', False), ('power', '90', '91', False)]):
            with self.subTest(attr=attr, new=new):
                directory = self.root / str(index)
                directory.mkdir()
                path = gate['open_gate'](directory, 'fixture', self.proof)
                original = getattr(self, attr)
                with patch.object(self, attr, original.replace(old, new)), self.assertRaises(InterruptedError):
                    gate['checkpoint'](path, directory / 'raw.txt', after_input=after_input, shell=self.shell)
                self.assertTrue(json.loads(path.read_text())['blocked'])
                self.assertIn(new, (directory / 'raw.txt').read_text())

    def test_swipe_and_offline_receipts(self):
        path = gate['open_gate'](self.root, 'fixture', self.proof)
        scroll = self.root / 'scroll'
        scroll.mkdir()
        def check(dest, **kwargs):
            return gate['checkpoint'](path, dest, shell=self.shell, **kwargs)
        check(self.root / 'conditions.txt')
        check(self.root / 'conditions-input-001.before.txt')
        check(self.root / 'conditions-input-001.after.txt', after_input=True)
        check(scroll / 'conditions-before-swipes.txt')
        self.power = self.power.replace('90', '91')
        after = check(scroll / 'conditions-after-swipes.txt', after_input=True)
        end = check(self.root / 'conditions-end.txt')
        row = dict(lastScreenOff=40, scrollConditionsEnd=end)
        trace = dict(conditionsAfterSwipes=after)
        verify_conditions(self.root, row, trace, 2)
        raw = self.root / 'conditions-end.txt'
        raw.write_text(raw.read_text().replace('91', '92'))
        with self.assertRaisesRegex(InterruptedError, 'Last Refresh'):
            verify_conditions(self.root, row, trace, 2)
