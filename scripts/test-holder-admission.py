import fcntl
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import holder_admission as gate


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root/'power64'
        self.state.mkdir()
        (self.root/'power43').mkdir()
        (self.root/'return44').mkdir()
        self.windows = ''.join(f'browser{index} 0 22533 {605+index} 1 102 0 {116-index} 0 [ 10 20 300 400 ]\n' for index in range(6))+'Focus window: 605\n'
        (self.root/'before-project-windows.txt').write_text(self.windows)
        (self.root/'return44/system-project-inspector.txt').write_text('WindowName: browser10\nDisplayId: 0\nPid: 22533\nWinId: 682\nType: 1\nMode: 102\n| accessibilityText: Mirror project  第 1 项 共 1 项\n')
        self.reference = gate.reference_windows(self.root)
        self.raw = dict(battery='pluggedType: 1\n', power='Current State: AWAKE  Reason: 106\nScreenOffTime: Timeout=-1ms\nLast Refresh: 10\nLast Screen Off: 3\n', windows=self.windows,
                        display='Auto Adjust Brightness: ON\n', routes='Highest priority output device: SPEAKER\n')

    def test_windows_and_routes(self):
        project = 'browser10 0 22533 682 1 102 0 -1 0 [ 15 26 300 400 ]\n'
        for extra in ('', project):
            self.assertEqual(gate.admission_sample(dict(self.raw, windows=self.windows+extra), self.reference)['project682'], bool(extra))
        for wrong in (project.replace('682','700'),project.replace('22533','22222'),project.replace('browser10','browser11'), project+project):
            with self.assertRaises(ValueError):
                gate.admission_sample(dict(self.raw, windows=self.windows+wrong),self.reference)
        for field, old, new in [('battery','1','0'),('power','AWAKE','INACTIVE'),('power','-1ms','900000ms'),('display','ON','OFF'),('windows','Focus window: 605','Focus window: 606'),('windows',' 610 ',' 640 '),('windows','[ 10','[ 11'),('routes','SPEAKER','unknown')]:
            with self.subTest(field=field, new=new), self.assertRaises(ValueError):
                gate.admission_sample(dict(self.raw, **{field:self.raw[field].replace(old,new)}),self.reference)
        with self.assertRaises(ValueError):
            gate.admission_sample(dict(self.raw,routes=self.raw['routes']*2),self.reference)
        self.assertEqual(gate.admission_sample(dict(self.raw,routes=self.raw['routes'].replace('SPEAKER','BLUETOOTH_A2DP')),self.reference)['priorityOutput'],'BLUETOOTH_A2DP')

    def test_interval_and_running(self):
        for elapsed in (299, 300, 599):
            with self.assertRaises(ValueError): gate.check_pair((1,2),(1,2),elapsed)
        gate.check_pair((1,2),(1,2),600)
        with self.assertRaises(ValueError): gate.check_pair((1,2),(2,2),1800)
        self.assertEqual(gate.running_sample(self.raw,'3'),'605')
        for update in [dict(battery='pluggedType: 0'),dict(windows=self.windows.replace('browser0','SCBScreenLock13')),dict(power=self.raw['power'].replace('Off: 3','Off: 4'))]:
            with self.assertRaises(ValueError): gate.running_sample(dict(self.raw,**update),'3')

    def test_local_ready_replays_both_samples_and_lease(self):
        due = int(time.time())+1795
        receipt = dict(intervalSeconds=1800,nextRead=due,device=gate.TARGET,ready=True,phase='ready',pid=os.getpid(),lease='test')
        for name,offset in [('previous',2),('sample',1)]:
            folder=self.state/str(due-1800*offset); folder.mkdir()
            text=''.join('__holder_'+k+'__\n'+self.raw[k] for k in gate.SERVICES)
            (folder/'hidumper.txt').write_text(text)
            start=time.monotonic()-5-1800*(offset-1)
            receipt[name]=dict(gate.admission_sample(self.raw,self.reference),device=gate.TARGET,started=start,ended=start+1,directory=str(folder))
        gate.write(self.state/'status.json',receipt)
        with patch.object(gate,'HOLDER',self.root), patch.object(gate,'STATE',self.state), (self.root/'power43/monitor.lock').open('w+') as lock:
            lock.write('test');lock.flush();fcntl.flock(lock,fcntl.LOCK_EX)
            self.assertEqual(gate.eligible()['priorityOutput'],'SPEAKER')
            with patch.object(time,'time',return_value=due), self.assertRaises(ValueError): gate.eligible()
            (self.state/'claimed').touch()
            with self.assertRaises(ValueError): gate.eligible()
            (self.state/'claimed').unlink()
            prior=Path(receipt['previous']['directory'])/'hidumper.txt'
            prior.write_text(prior.read_text().replace('Brightness: ON','Brightness: OFF'))
            with self.assertRaises(ValueError): gate.eligible()
            fcntl.flock(lock,fcntl.LOCK_UN)
            with self.assertRaises(ValueError): gate.eligible()


if __name__ == '__main__':
    unittest.main()
