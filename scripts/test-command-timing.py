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

            original_transport = transport
            def warm_transport(argv, **kwargs):
                if 'WindowManagerService' in argv:
                    reply = f'Focus window: {focus}\nbrowser0 0 12 7 [0 0 2280 1710]\nbrowser6 0 12 8 [675 151 2280 1710]'
                elif 'RenderService' in argv:
                    base = 12 << 32
                    reply = chr(10).join(f'SURFACE_NODE[{base + number}] instanceRootNodeId[{base + owner}] Name [{name}] hasRenderNode: 1'
                        for number, owner, name in ((1,1,'browser0'),(2,1,'RosenWeb'),(3,3,'browser6'),(4,3,'RosenWeb')))
                else:
                    return original_transport(argv, **kwargs)
                return subprocess.CompletedProcess(argv, 0, reply, '')
            for focus in ('8', '7'):
                root = Path(temp) / ('project-' + focus)
                argv = ['scroll','--device','fixture','--hdc','fixture-hdc','--browser','system','--output-dir',str(root),
                        '--project-window','8','--project-pid','12']
                times = iter(['1795593840188', '1795593840199'])
                with patch.object(sys,'argv',argv), patch.dict(os.environ,{'OH_LADYBIRD_SCROLL_CONDITIONS':''}), patch('subprocess.run',warm_transport), patch('subprocess.Popen',start_trace), patch('time.sleep'):
                    if focus == '7':
                        with self.assertRaisesRegex(RuntimeError,'焦点'):
                            main()
                        self.assertNotIn('uitest uiInput swipe', (root/'command-timing.jsonl').read_text())
                    else:
                        self.assertEqual(main(), 0)
                        self.assertEqual(json.loads((root/'summary.json').read_bytes())['windowName'], 'browser6')
                        self.assertEqual(len(list(root.glob('swipe-*-windows.txt'))), 4)


if __name__ == '__main__':
    unittest.main()
