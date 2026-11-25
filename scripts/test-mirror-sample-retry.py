import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import mirror_sample_retry as retry


class MirrorRetry(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.results = self.root/'results'
        self.results.mkdir()
        self.capture = self.root/'capture'
        command = ['python3',str(retry.HERE/'collect-paired-navigation.py'),'--suite','mirror','--pairs','1',
                   '--mirror','python','--port','6001','--mirror-port','6002','--browser','ladybird',
                   '--device','fixture','--hdc','mock-hdc','--results',str(self.results),'--output-dir',str(self.capture)]
        self.args = SimpleNamespace(output=self.root/'input-guard',device='fixture',hdc='mock-hdc',command=command)

    def exercise(self, outcomes):
        self.calls = []
        sample = retry.mirror_sample(self.args.command)
        def supervise(args, idle_before):
            index = len(self.calls)
            self.calls.append(idle_before)
            self.assertEqual(idle_before, index > 0)
            args.output.mkdir()
            self.capture.mkdir()
            (self.capture/'raw').write_text(str(index))
            results = Path(args.command[args.command.index('--results')+1])
            (results/'python-1-ladybird.json').write_text(str(index))
            outcome = outcomes[index]
            if isinstance(outcome, Exception): raise outcome
            return outcome
        with patch('subprocess.check_output',return_value=''):
            return retry.run_mirror(self.args, sample, supervise)

    def test_accept_only_last_attempt(self):
        self.assertEqual(self.exercise([retry.LogLoss(),retry.LogLoss(),0]),0)
        self.assertEqual(self.calls,[False,True,True])
        for number in (1,2):
            invalid = self.args.output/f'invalid-{number}'
            self.assertEqual((invalid/'capture/raw').read_text(),str(number-1))
            self.assertEqual((invalid/'python-1-ladybird.json').read_text(),str(number-1))
            self.assertEqual(json.loads((invalid/'invalid.json').read_text())['attempt'],number)
        self.assertEqual((self.results/'python-1-ladybird.json').read_text(),'2')

    def test_cap(self):
        with self.assertRaises(retry.LogLoss): self.exercise([retry.LogLoss()]*3)
        self.assertEqual(len(self.calls),3)
        self.assertTrue((self.args.output/'invalid-3/capture/raw').is_file())
        self.assertFalse((self.results/'python-1-ladybird.json').exists())

    def test_human_stops_immediately(self):
        with self.assertRaisesRegex(InterruptedError,'USER_ACTIVITY'):
            self.exercise([retry.LogLoss(),InterruptedError('USER_ACTIVITY')])
        self.assertEqual(len(self.calls),2)

    def test_cleanup_error_stops_retries(self):
        def failed(args, idle_before):
            args.output.mkdir()
            self.capture.mkdir()
            raise retry.LogLoss('限流')
        with patch('subprocess.check_output',return_value='tcp:6002 tcp:6002'), self.assertRaisesRegex(RuntimeError,'转发'):
            retry.run_mirror(self.args,retry.mirror_sample(self.args.command),failed)
        self.assertFalse((self.args.output/'retry-1').exists())

    def test_warm_tab_must_be_returned(self):
        self.args.command.extend(['--warm-project',str(self.root/'project')])
        def failed(args, idle_before):
            args.output.mkdir()
            self.capture.mkdir()
            (self.capture/'summary.json').write_text('[{"projectReturned":false}]')
            raise retry.LogLoss('限流')
        with self.assertRaisesRegex(RuntimeError,'交还'):
            retry.run_mirror(self.args,retry.mirror_sample(self.args.command),failed)
        self.assertTrue((self.args.output/'invalid-1/capture/summary.json').exists())

    def test_only_one_mirror_arm(self):
        for site in ('go','lua','python'):
            command = self.args.command.copy()
            command[command.index('--mirror')+1] = site
            self.assertEqual(retry.mirror_sample(command).mirror,site)
            command[command.index('--pairs')+1] = '5'
            self.assertIsNone(retry.mirror_sample(command))

    def test_idle_is_five_minutes_with_no_activity(self):
        self.args.output.mkdir()
        elapsed = 0
        def sleep(seconds):
            nonlocal elapsed
            elapsed += seconds
        def dump(command, **kwargs):
            return ('Current State: AWAKE\nScreenOffTime: Timeout=-1ms\nLast Refresh: 10\nLast Screen Off: 3\n'
                    'DeviceBrightness=2\nAuto Adjust Brightness: OFF\npluggedType: 1\ntemperature: 250\n')
        with patch.object(retry.time,'sleep',sleep), patch.object(retry.time,'monotonic',lambda: elapsed), patch('subprocess.check_output',dump):
            retry.wait_idle(self.args,lambda: None)
        self.assertEqual(elapsed,300)
        self.assertEqual(len(list((self.args.output/'idle').glob('*.txt'))),61)

    def test_input_during_idle_aborts_before_sampling(self):
        self.args.output.mkdir()
        with patch.object(retry.time,'sleep'), patch('subprocess.check_output',return_value='Current State: AWAKE\nScreenOffTime: Timeout=-1ms\nLast Refresh: 10\nLast Screen Off: 3\nDeviceBrightness=2\nAuto Adjust Brightness: OFF\npluggedType: 1\ntemperature: 250\n'):
            with self.assertRaisesRegex(InterruptedError,'USER_ACTIVITY'):
                retry.wait_idle(self.args, unittest.mock.Mock(side_effect=[None,InterruptedError('USER_ACTIVITY')]))


if __name__ == '__main__': unittest.main()
