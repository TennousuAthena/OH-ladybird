import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import conditions


class WindowExitTest(unittest.TestCase):
    def collect(self, changes, *, has_window=True, keeps_window=False):
        elapsed = 0
        stopped = False

        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        def stop():
            nonlocal stopped
            stopped = True

        def shell(*args):
            refresh = 100 + sum(1 for when in changes if stopped and elapsed >= when)
            if args[0] == 'pidof':
                return '' if stopped else '123'
            service = args[2]
            if service == 'WindowManagerService':
                header = 'WindowName DisplayId Pid WinId Type\n'
                return header + ('browser0 0 123 499 1\n' if has_window and (not stopped or keeps_window) else '')
            if service == 'BatteryService':
                return 'pluggedType: 1\ntemperature: 280\n'
            if service == 'DisplayPowerManagerService':
                return 'DeviceBrightness=73\nAuto Adjust Brightness: OFF\n'
            return f'Current State: AWAKE\nScreenOffTime: Timeout=-1ms\nLast Screen Off: 99\nLast Refresh: {refresh}\n'

        with tempfile.TemporaryDirectory() as temp, patch.object(conditions.time, 'monotonic', lambda: elapsed), patch.object(conditions.time, 'sleep', advance):
            path = Path(temp) / 'exit'
            expected = {'brightness': 73, 'lastScreenOff': 99}
            baseline = conditions.stop_and_settle(shell, 'test.browser', path, expected, stop, idle_since=100)
            receipt = json.loads((path / 'settled.json').read_bytes())
            self.assertGreaterEqual(elapsed, 4)
            advance(1)
            conditions.read_conditions(shell, path / 'next.txt', expected, idle_since=baseline)
            return receipt

    def test_no_refresh(self):
        self.assertEqual(self.collect([])['changes'], [])

    def test_single_refresh_after_window_exit(self):
        receipt = self.collect([1])
        self.assertEqual((receipt['windowIds'], receipt['lastRefresh']), (['499'], 101))
        self.assertEqual(receipt['changes'][0]['event'], 'window-exit')

    def test_rejects_activity_outside_confirmed_exit(self):
        for changes, kwargs in [([0, 1], {}), ([5], {}), ([0], {'has_window': False}), ([], {'keeps_window': True})]:
            with self.subTest(changes=changes, kwargs=kwargs), self.assertRaises(InterruptedError):
                self.collect(changes, **kwargs)


if __name__ == '__main__':
    unittest.main()
