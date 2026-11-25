"""Host replay of the archive and window gates used by #37."""
import json
import runpy
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE/'media-measure'))
from audited_speedometer import scan
from project_handback import handback


class Gates(unittest.TestCase):
    def test_zero_hit_replay(self):
        verify = runpy.run_path(str(HERE/'final-performance.py'))['verify_speedometer_guard']
        source = HERE.parent/'build/acceptance-24-holder/resume40/ordered-preflight'
        with tempfile.TemporaryDirectory() as temp:
            guard = Path(temp)/'guard'
            shutil.copytree(source, guard)
            summary = json.loads((guard/'summary.json').read_text())
            device = summary['device']
            routes = guard/'after/routes.txt'
            routes.write_bytes(routes.read_bytes().replace(b'Highest priority output device: SPEAKER',b'Highest priority output device: BLUETOOTH_A2DP'))
            full = guard/'after/full-receipt.json'
            full.write_text(json.dumps(dict(json.loads(full.read_bytes()),priorityOutput='BLUETOOTH_A2DP')))
            summary['routes.txt'] = False
            (guard/'summary.json').write_text(json.dumps(summary))
            audit = guard/'source-audit.json'
            self.assertEqual(verify(guard,audit,device),dict(host=890513417,device=803683282))
            phase = guard/'during-00003/receipt.json'
            sample = json.loads(phase.read_text())
            sample['hostEndNs'] += 1_000_000_000
            phase.write_text(json.dumps(sample))
            with self.assertRaisesRegex(ValueError,'超限'):
                verify(guard,audit,device)

    def test_hit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root/'observer.js'
            path.write_bytes(b'new Audio()')
            with self.assertRaises(ValueError):
                scan([path], root, root/'audit.json')
            self.assertEqual(json.loads((root/'audit.json').read_text())['hits'], [dict(path=path.name, expression='new Audio')])

    def test_raw_collector_rejects(self):
        paired = runpy.run_path(str(HERE/'collect-paired-navigation.py'))['main']
        with self.assertRaises(SystemExit), patch('subprocess.run', side_effect=AssertionError('raw transport')):
            paired(['--device','fixture','--warm-project','fixture','--suite','Speedometer3.1','--output-dir','unused',
                    '--port','10000','--ocr','unused','--results','unused'])

    def test_window_return(self):
        source = HERE.parent/'build/acceptance-24-holder/resume33'
        original = (source/'project/before-system-windows.txt').read_text()
        seven = (source/'system-parked-windows.txt').read_text()
        inspector = (source/'batch-end-33/system-before-close-inspector.txt').read_text()
        for foreign in (True, False):
            with self.subTest(foreign=foreign), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                for name in ('before-system-windows.txt','system.binding.json'):
                    shutil.copyfile(source/'project'/name, root/name)
                heartbeat = json.loads((source/'project/system.json').read_text())
                (root/'system.json').write_text(json.dumps(dict(heartbeat, time=time.time()+.1)))
                clicks = []

                def shell(*command):
                    if command[0] == 'pidof':
                        return '22533'
                    if command[-1] == '-a':
                        return original if clicks else seven
                    if command[-1] == '-w 658 -inspector':
                        return inspector.replace('Mirror project', 'User page') if foreign else inspector
                    self.assertEqual(command[:3], ('uitest','uiInput','click'))
                    clicks.append(command)

                def guarded(dispatch, cmd, owner):
                    self.assertEqual(owner, '22533')
                    dispatch()

                if foreign:
                    with self.assertRaises(RuntimeError):
                        handback(root, root, shell, guarded)
                    self.assertFalse(clicks)
                else:
                    receipt = handback(root, root, shell, guarded)
                    self.assertEqual((receipt['focus'], sorted(receipt['windows'])), ('605',list(map(str,range(605,611)))))
                    self.assertEqual(len(clicks), 1)


if __name__ == '__main__':
    unittest.main()
