import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent
Timeline = runpy.run_path(str(HERE / 'command_timing.py'))['Timeline']
replay = runpy.run_path(str(HERE / 'replay-command-power.py'))['replay']


class TimingTest(unittest.TestCase):
    def test_private_arguments_and_failures(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            timing = Timeline(root, 'fixture')
            for script, failure in [('aa start -U https://private.example/input-marker', None),
                                    ('uitest uiInput inputText input-marker', subprocess.CalledProcessError),
                                    ('unknown input-marker', subprocess.TimeoutExpired)]:
                argv = ['fake', '-t', 'fixture', 'shell', script]
                error = (subprocess.CalledProcessError(3, argv, stderr='reply') if failure is subprocess.CalledProcessError
                         else subprocess.TimeoutExpired(argv, 30, output=b'partial'))
                with patch('subprocess.run', side_effect=error if failure else None,
                           return_value=subprocess.CompletedProcess(argv, 0, 'reply', '')):
                    if failure:
                        with self.assertRaises(failure):
                            timing.run(argv, timeout=30)
                    else:
                        timing.run(argv, timeout=30)
            data = (root / 'command-timing.jsonl').read_text()
            self.assertNotIn('input-marker', data)
            self.assertNotIn('private.example', data)
            rows = list(map(json.loads, data.splitlines()))
            self.assertEqual([r['returnCode'] for r in rows], [0, 3, None])
            self.assertEqual([r['commandType'] for r in rows], ['aa start', 'uitest uiInput inputText', 'shell-other'])
            self.assertEqual(json.loads((root / rows[-1]['receipt']).read_text())['stdout'], 'partial')
            for row in rows:
                self.assertLessEqual(row['hostMonotonicStartNs'], row['hostMonotonicEndNs'])
                self.assertIn('hostWallEndNs', row)
                self.assertTrue((root / row['receipt']).is_file())

    def test_scroll_and_power(self):
        main = runpy.run_path(str(HERE / 'collect-browser-scroll.py'))['main']
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'scroll'
            times = iter(['1795593840188', '1795593840199'])
            def transport(argv, **kwargs):
                if argv[0] == sys.executable:
                    self.assertEqual(Path(argv[1]).name, 'analyze-present-fences.py')
                    (root / 'present.json').write_text(json.dumps(dict(frames=[])))
                    return subprocess.CompletedProcess(argv, 0)
                self.assertEqual(argv[:3], ['fixture-hdc', '-t', 'fixture'])
                if 'WindowManagerService' in argv:
                    reply = chr(10).join(['Focus window: 7', 'browser0 0 12 7 [0 0 3120 2080]'])
                elif 'RenderService' in argv:
                    reply = f'SURFACE_NODE[{12<<32}] Name [RosenWeb] hasRenderNode: 1'
                elif 'const.product.model' in argv:
                    reply = 'fixture-model'
                elif 'date' in argv:
                    reply = next(times)
                else:
                    self.assertIn('swipe', argv)
                    reply = 'success'
                return subprocess.CompletedProcess(argv, 0, reply, '')
            def start_trace(argv, stdout, stderr):
                self.assertEqual(argv[0], 'fixture-hdc')
                stdout.write('12.0: tracing_mark_write: trace_event_clock_sync: realtime_ts=1795593840200')
                return Mock(returncode=0, **{'wait.return_value': 0, 'poll.return_value': 0})
            argv = ['scroll', '--device', 'fixture', '--hdc', 'fixture-hdc', '--browser', 'system', '--output-dir', str(root)]
            with patch.object(sys, 'argv', argv), patch.dict(os.environ, {'OH_LADYBIRD_SCROLL_CONDITIONS': ''}), patch('subprocess.run', transport), patch('subprocess.Popen', start_trace), patch('time.sleep'):
                self.assertEqual(main(), 0)
            rows = list(map(json.loads, (root / 'command-timing.jsonl').read_text().splitlines()))
            trace, = [row for row in rows if row['commandType'] == 'hitrace']
            swipes = [row for row in rows if row['commandType'] == 'uitest uiInput swipe']
            self.assertEqual(len(swipes), 4)
            self.assertLessEqual(trace['hostMonotonicStartNs'], swipes[0]['hostMonotonicStartNs'])
            self.assertGreaterEqual(trace['hostMonotonicEndNs'], swipes[-1]['hostMonotonicEndNs'])
            power = Path(temp) / 'power.log'
            power.write_text(chr(10).join(['1795593840.188  1842  1842 I power', '1795593840.199  1842  1842 I power']))
            clocks = [row for row in replay(root, power, 'fixture') if row['commandType'] == 'device-clock']
            self.assertEqual([row['candidatePowerLines'] for row in clocks], [[1], [2]])


if __name__ == '__main__':
    unittest.main()
