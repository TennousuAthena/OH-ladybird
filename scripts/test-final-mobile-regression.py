import contextlib
import io
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
appearance = runpy.run_path(str(HERE/'final-pair-appearance.py'))['main']
mobile = runpy.run_path(str(HERE/'final-mobile-emulators.py'))
pair_tests = runpy.run_path(str(HERE/'test-final-pair-regression.py'))


class Continuation(unittest.TestCase):
    def setUp(self):
        self.fixture = pair_tests['PairRun']()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.exercise()

    def collect(self, code=0, bad_restore=False):
        def child(command, **kwargs):
            self.assertEqual(command[command.index('--had')+1], self.fixture.target)
            if code:
                return subprocess.CompletedProcess(command, code)
            directory = command[command.index('--output')+1]
            baseline = command[command.index('--baseline')+1]
            directory.mkdir()
            for name in ('before-appearance','after-appearance'):
                shutil.copytree(baseline,directory/name)
            recorded = json.loads((HERE.parent/'docs/evidence/had-2in1/appearance/result.json').read_bytes())
            recorded.update(model='HAD-W32',target=self.fixture.target,hapSha256=self.fixture.sha[directory.parent.name],browserExited=True)
            if bad_restore:
                recorded['changeArmed'] = True
            (directory/'result.json').write_text(json.dumps(recorded))
            return subprocess.CompletedProcess(command,0)
        with (patch.object(sys,'argv',['appearance',str(self.fixture.output),'--device',self.fixture.target]),
              patch.object(subprocess,'run',side_effect=child) as runner, contextlib.redirect_stdout(io.StringIO())):
            result = appearance()
        return result, runner.call_count

    def test_busy_then_complete_then_rerun(self):
        self.assertEqual(self.collect(code=3),(2,1))
        self.assertEqual(self.collect(),(0,2))
        self.assertEqual(self.collect(),(0,0))
        summary = json.loads((self.fixture.output/'summary.json').read_text())
        self.assertNotIn('待专项',summary['counts'])
        for edition,package in summary['packages'].items():
            self.assertEqual(package['steps']['appearance']['status'],'通过')
            self.assertEqual(package['steps']['appearance']['hapSha256'],self.fixture.sha[edition])

    def test_restoration_failure_blocks_gpu(self):
        self.assertEqual(self.collect(bad_restore=True),(1,1))
        packages = json.loads((self.fixture.output/'summary.json').read_text())['packages']
        self.assertEqual(packages['normal']['steps']['appearance']['status'],'失败')
        self.assertEqual(packages['gpu']['steps']['appearance']['status'],'待专项')

    def test_emulator_conflict_before_start(self):
        env = mobile['idle'].__globals__
        with patch.dict(env,inventory=lambda:[dict(isRunning='true')]), self.assertRaisesRegex(ValueError,'已有模拟器任务'):
            mobile['idle']()

    def test_final_four_runs_use_serial_instances(self):
        coordination = self.fixture.root/'build/tablet-appearance-coordination'
        coordination.mkdir(parents=True)
        handoff = coordination/'gauss-ready.txt'
        handoff.write_text('本轮 Gauss 已释放全部模拟器')
        events = []
        @contextlib.contextmanager
        def instance(kind, directory):
            events.append(('start',kind))
            try:
                yield None
            finally:
                events.append(('stop',kind))
        def measure(kind, hdc, hap, directory, ocr):
            events.append((kind,hap.stem))
            return '测试回放'
        run = self.fixture.root/'mobile'
        argv = ['mobile','run','--pair',str(self.fixture.root),'--output',str(run),'--handoff',str(handoff),'--ocr','/usr/bin/true']
        with (patch.object(sys,'argv',argv), patch.dict(mobile['main'].__globals__, ROOT=self.fixture.root,
              EMU=Path('/usr/bin/false'),HDC=Path('/usr/bin/false'),instance=instance,measure=measure), patch('signal.signal')):
            mobile['main']()
        self.assertEqual(events, [(action,tag) for kind in ('tablet','phone') for action,tag in
                                  [('start',kind),(kind,'normal'),(kind,'gpu'),('stop',kind)]])
        for rows in json.loads((run/'summary.json').read_text()).values():
            for edition,row in rows.items():
                self.assertEqual((row['status'],row['hapSha256']),('通过',self.fixture.sha[edition]))


if __name__ == '__main__':
    unittest.main()
