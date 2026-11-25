"""在临时目录模拟持机轮询，所有 HDC 回执均由主机测试产生。"""
import fcntl
import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import ExitStack
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

import holder_admission as gate


HERE = Path(__file__).resolve().parent
OLD = '192.0.2.11:40679'
NEW = '192.0.2.12:40679'
MOVED = '192.0.2.13:45678'
USB = 'offline-usb-69'
FAKE = '/offline-only/missing-hdc'
guard_run = runpy.run_path(str(HERE/'run-input-guard.py'))['run']
MISSING = '[Fail][E001005]The device is not connected\n'
IDENTIFIER = 'offline-fixture-unit-69'
KEY = 'ohos.boot.sn'
FIRST = 1800000000
ARCHIVE = HERE.parent/'build'
ARCHIVE_HASHES = {
    'accept-closeout-11/fixed-brightness/settings-entry.json': 'ca290e28630d1e3b1902e7f83ec3d88f2a40a45943850e0affeb6318177bf255',
    'maintenance-20261117/hdc-targets.txt': '06882c1507cdf5a5837ee60b134e8e7f0df65f1b12da5e17e13971b054b5bc71',
    'pc-20261117-0206/identity.json': 'a8bdb5306b02ccc4a0ad91233f9385ddea56b25713351fba8fba88d84b2db16b',
}


def attributes(node):
    yield node['attributes']
    for child in node.get('children', []):
        yield from attributes(child)


class ProductionIdentityTests(unittest.TestCase):
    def test_frozen_source_and_physical_usb_identity(self):
        files = []
        for name, expected in ARCHIVE_HASHES.items():
            content = (ARCHIVE/name).read_bytes()
            self.assertEqual(hashlib.sha256(content).hexdigest(), expected, name)
            files.append(content)
        tree, targets, identity = files
        nodes = list(attributes(json.loads(tree)))

        def field(key):
            node, = [item for item in nodes if item.get('id') == 'AboutDevice.version_info_group.'+key]
            self.assertTrue(bool(node['text']) and node['originalText'] == node['text'], key)
            return node['text']

        self.assertEqual(field('product_model.result'), 'HAD-W32')
        self.assertEqual(field('serial_number.title'), '序列号')
        serial = field('serial_number.result')
        usb, = [row.split()[0] for row in targets.decode().splitlines() if row.split()[1:3]==['USB','Connected']]
        receipt = json.loads(identity)
        self.assertEqual(receipt['transport'],'USB')
        model, = [row for row in receipt['reads'] if row['key']=='const.product.model']
        self.assertEqual((model['exit'],model['stdout'].strip(),model['stderr']), (0,'HAD-W32',''))
        self.assertTrue(serial == usb == receipt['target'], '设置树、USB 键和型号回执必须来自同一单机')
        digest = hashlib.sha256(serial.encode()).hexdigest()
        self.assertEqual(gate.TRUSTED_ID, (KEY,digest))

        with tempfile.TemporaryDirectory() as directory:
            for index,(model_value,serial_value,status,expected) in enumerate([
                    ('HAD-W32',serial,0,True),('HAD-W32',serial+'-other',0,False),
                    ('HAD-W32','',0,False),('HAD-W32',serial,1,False),('PCEMU-FD00',serial,0,False)]):
                with self.subTest(case=index):
                    folder = Path(directory)/str(index)
                    folder.mkdir()
                    def read(argv, **kwargs):
                        self.assertEqual(argv[:-1],[FAKE,'-t',MOVED,'shell','param','get'])
                        if argv[-1] == 'const.product.model':
                            return subprocess.CompletedProcess(argv,0,model_value+'\n','')
                        self.assertEqual(argv[-1],KEY)
                        return subprocess.CompletedProcess(argv,status,serial_value+'\n','')
                    with patch.object(subprocess,'run',side_effect=read) as command:
                        if expected:
                            gate.identity(FAKE,MOVED,folder)
                            self.assertEqual((folder/'stableIdSha256.txt').read_text().strip(),digest)
                        else:
                            with self.assertRaises(ValueError):
                                gate.identity(FAKE,MOVED,folder)
                    self.assertEqual(command.call_count,2 if model_value == 'HAD-W32' else 1)


class PollTests(unittest.TestCase):
    def setUp(self):
        fixture = runpy.run_path(str(HERE/'test-holder-admission.py'))['AdmissionTests']()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.folder, self.state = fixture.root, fixture.state
        self.raw, self.reference = fixture.raw.copy(), fixture.reference
        self.stdout = NEW+'\n'
        self.original = MISSING
        self.model = 'HAD-W32'
        self.serial = IDENTIFIER
        self.contact = []
        self.now = FIRST
        self.digest = hashlib.sha256(IDENTIFIER.encode()).hexdigest()
        for name, value in [('HOLDER',self.folder),('STATE',self.state),('TARGET',OLD),('TRUSTED_ID',(KEY,self.digest))]:
            self.enterContext(patch.object(gate, name, value))
        self.enterContext(patch.object(subprocess, 'Popen', side_effect=AssertionError('意外启动进程')))
        self.enterContext(patch.object(subprocess, 'run', side_effect=self.fake_run))
        self.enterContext(patch('time.monotonic', side_effect=lambda: self.now))

    def fake_run(self, argv, **kwargs):
        self.assertEqual(argv[0], FAKE)
        self.contact.append(tuple(argv[1:]))
        if argv[1:] == ['list','targets']:
            output = self.stdout
        else:
            self.assertEqual(argv[1], '-t')
            self.assertEqual(argv[3], 'shell')
            if argv[4:6] == ['param','get']:
                output = {'const.product.model':self.model, KEY:self.serial}[argv[6]]+'\n'
            else:
                self.assertIn('__holder_battery__', argv[4])
                self.assertIn(argv[2], (OLD,NEW,MOVED,USB))
                output = self.original if argv[2]==OLD else None
                if output is None:
                    output = ''.join('__holder_'+key+'__\n'+self.raw[key] for key in gate.SERVICES)
        return subprocess.CompletedProcess(argv, 0, output, '')

    def poll(self, offset=0, prior=None, streak=(0,None)):
        tick = FIRST+offset
        self.now = tick
        return gate.poll_round(FAKE,self.reference,self.state/str(tick),prior,tick,streak)

    def test_original_success_and_unrelated_error_do_not_discover(self):
        self.original = None
        row = self.poll()
        self.assertEqual((row['observation']['device'], row['ready']), (OLD,False))
        self.original = '[Fail][E000001] different error\n'
        row = self.poll(gate.PERIOD,streak=(3,FIRST-3*gate.PERIOD))
        self.assertEqual((row['phaseCode'],row['e001005Count'],row['e001005First']), ('HDC_ERROR',0,None))
        self.assertEqual(len(self.contact),2)

    def test_only_one_target_and_matching_historical_identity(self):
        for index,(listing,model,serial) in enumerate([
                ('','HAD-W32',IDENTIFIER),('[Empty]','HAD-W32',IDENTIFIER),
                (NEW+'\n'+OLD,'HAD-W32',IDENTIFIER),(OLD,'HAD-W32',IDENTIFIER),
                ('127.0.0.1:15285','PCEMU-FD00',IDENTIFIER),
                (NEW,'HAD-W32','another-unit'),(NEW,'HAD-W32','')]):
            with self.subTest(listing=listing,model=model):
                self.stdout,self.model,self.serial = listing,model,serial
                self.contact.clear()
                row = self.poll(index*gate.PERIOD)
                self.assertFalse(row['ready'])
                self.assertIsNone(row['observation'])
                self.assertEqual(self.contact[1], ('list','targets'))
                self.assertFalse(any('__holder_' in call[-1] for call in self.contact[2:]))
                if listing in ('','[Empty]',OLD) or '\n' in listing:
                    self.assertEqual(len(self.contact),2)

    def test_address_change_cannot_reuse_old_sample_or_short_interval(self):
        self.original = None
        old = self.poll()['observation']
        self.original = MISSING
        changed = self.poll(gate.PERIOD,old)
        self.assertEqual((changed['ready'], changed['observation']['device']), (False,NEW))
        for elapsed, expected in [(599,False),(600,True)]:
            row = self.poll(gate.PERIOD+elapsed,changed['observation'])
            self.assertEqual(row['ready'],expected)
        folder = self.state/str(FIRST+gate.PERIOD)
        self.assertEqual((folder/'original-hidumper.txt').read_text(),MISSING)
        self.assertEqual((folder/'stableIdSha256.txt').read_text().strip(),self.digest)
        gate.verified_target(folder,NEW)
        (folder/'stableIdSha256.txt').unlink()
        with self.assertRaises((OSError,ValueError)):
            gate.verified_target(folder,NEW)

    def test_physical_identity_follows_wireless_or_usb_requires_fresh_pair(self):
        prior = self.poll()['observation']
        for index, device in enumerate((MOVED,USB),1):
            self.stdout = device
            self.contact.clear()
            changed = self.poll(index*gate.PERIOD,prior)
            self.assertEqual(self.contact[0][:3],('-t',OLD,'shell'))
            self.assertEqual(self.contact.count(('list','targets')),1)
            self.assertEqual((changed['observation']['device'],changed['ready']), (device,False))
            same = self.poll(index*gate.PERIOD+600,changed['observation'])
            self.assertTrue(same['ready'])
            prior = same['sample']
        self.serial = 'different-offline-unit'
        self.assertIsNone(self.poll(3*gate.PERIOD,prior)['observation'])

    def test_replayed_address_requires_originals_and_is_not_admission(self):
        first = self.poll()
        gate.write(self.state/(str(FIRST)+'.json'),first)
        self.contact.clear()
        self.assertEqual(gate.last_verified_target(),NEW)
        self.assertFalse(first['ready'])
        (self.state/str(FIRST)/'targets.txt').unlink()
        self.assertEqual(gate.last_verified_target(),OLD)
        self.assertEqual(self.contact,[])

    def test_same_address_cannot_admit_replaced_device(self):
        first = self.poll()['observation']
        self.serial = 'second-offline-unit'
        later = self.poll(gate.PERIOD,first)
        self.assertIsNone(later['observation'])
        self.assertFalse(later['ready'])

    def test_changed_address_keeps_all_admission_checks(self):
        first = self.poll()['observation']
        for index,(key,old,new) in enumerate([
                ('battery','1','0'),('power','AWAKE','INACTIVE'),('power','-1ms','120ms'),
                ('windows','Focus window: 605','Focus window: 606'),('windows',' 610 ',' 611 '),
                ('display','ON','OFF'),('routes','SPEAKER','UNKNOWN'),
                ('routes','SPEAKER','BLUETOOTH_A2DP'),('power','Refresh: 10','Refresh: 11'),
                ('power','Off: 3','Off: 4')],1):
            with self.subTest(key=key,new=new), patch.dict(self.raw,{key:self.raw[key].replace(old,new)}):
                row = self.poll(index*gate.PERIOD,first)
                self.assertEqual((row['ready'],row['phaseCode']), (False,'NOT_ADMITTED'))

    def test_streak_counts_scheduled_failures_and_resets(self):
        self.stdout = '[Empty]'
        for offset in (0,gate.PERIOD):
            tick = FIRST+offset
            row = self.poll(offset,streak=gate.offline_streak(tick))
            gate.write(self.state/(str(tick)+'.json'),row)
            self.assertEqual((row['e001005Count'],row['e001005First']), (1+offset//gate.PERIOD,FIRST))
            self.assertIn('设备不可达 E001005',row['phase'])
            self.assertIn(datetime.fromtimestamp(FIRST,ZoneInfo('Asia/Hong_Kong')).isoformat(),row['phase'])
        next_tick = FIRST+2*gate.PERIOD
        self.assertEqual(gate.offline_streak(next_tick), (2,FIRST))
        self.assertEqual(gate.offline_streak(next_tick+gate.PERIOD),(0,None))
        self.stdout = NEW
        row = self.poll(2*gate.PERIOD,streak=(2,FIRST))
        self.assertEqual((row['e001005Count'],row['e001005First']),(0,None))
        gate.write(self.state/(str(next_tick)+'.json'),row)
        self.assertEqual(gate.offline_streak(next_tick+gate.PERIOD),(0,None))
        (self.state/str(FIRST+gate.PERIOD)/'original-hidumper.txt').unlink()
        self.assertEqual(gate.offline_streak(next_tick),(0,None))

    def test_legacy_history_requires_both_original_errors(self):
        label = datetime.fromtimestamp(FIRST,ZoneInfo('Asia/Hong_Kong')).strftime('%Y%m%d-%H%M%S')
        folder = self.folder/'power47'/label
        folder.mkdir(parents=True)
        for name in ('BatteryService','PowerManagerService'):
            (folder/(name+'.txt')).write_text(MISSING+'exitCode=1\n')
        self.assertEqual(gate.offline_streak(FIRST+gate.PERIOD),(1,FIRST))
        tick = FIRST+gate.PERIOD
        recent = self.state/str(tick)
        recent.mkdir()
        (recent/'hidumper.txt').write_text(MISSING)
        gate.write(self.state/(str(tick)+'.json'),dict(device=OLD,phase='现场 HDC 回执缺失'))
        self.assertEqual(gate.offline_streak(tick+gate.PERIOD),(2,FIRST))
        (folder/'BatteryService.txt').write_text('[Fail][other] missing target\n')
        self.assertEqual(gate.offline_streak(FIRST+gate.PERIOD),(0,None))
        self.assertEqual(gate.offline_streak(tick+gate.PERIOD),(1,tick))

    def test_list_or_transport_failure_never_admits(self):
        reply = subprocess.CompletedProcess([],1,NEW,'offline error')
        for index, error in enumerate((reply,subprocess.TimeoutExpired(FAKE,4))):
            with self.subTest(error=error), patch.object(subprocess,'run',side_effect=[
                    subprocess.CompletedProcess([],1,'',MISSING),error]) as calls:
                row = self.poll(index*gate.PERIOD)
                self.assertEqual([call.args[0][1:3] for call in calls.call_args_list], [['-t',OLD],['list','targets']])
                self.assertFalse(row['ready'])
                self.assertIsNone(row['observation'])

    def ready_receipt(self):
        previous = self.poll()['observation']
        status = self.poll(gate.PERIOD, previous)
        self.assertTrue(status['ready'])
        due = FIRST+2*gate.PERIOD
        status.update(pid=os.getpid(), lease='offline-test', intervalSeconds=gate.PERIOD, nextRead=due)
        gate.write(self.state/'status.json',status)
        lock = self.enterContext((self.folder/'power43/monitor.lock').open('w+'))
        lock.write(status['lease'])
        lock.flush()
        fcntl.flock(lock, fcntl.LOCK_EX)
        (self.state/'session.lock').touch()
        self.enterContext(patch('time.time', return_value=due-100))
        self.enterContext(patch.dict(os.environ,HDC=FAKE,DEVICE=OLD,OH_LADYBIRD_HOST_LEDGER='temporary-ledger'))
        self.enterContext(patch.object(sys,'argv',['holder_admission','--output',str(self.folder/'entry')]))
        self.contact.clear()

    def test_entry_rechecks_new_address_and_passes_it_to_child(self):
        self.ready_receipt()
        with patch.object(subprocess,'call',return_value=0) as child:
            self.assertEqual(gate.main(),0)
        self.assertTrue(self.contact)
        self.assertTrue(all(call[:3] == ('-t',NEW,'shell') for call in self.contact))
        self.assertEqual([call[-1] for call in self.contact[:-1]],['const.product.model',KEY])
        self.assertIn('__holder_',self.contact[-1][-1])
        env = child.call_args.kwargs['env']
        self.assertEqual(env['DEVICE'],NEW)
        receipt = json.loads((Path(env['OH_LADYBIRD_HOLDER_GATE'])/'admitted.json').read_bytes())
        self.assertEqual([receipt[key]['device'] for key in ('poll','start')],[NEW,NEW])

    def test_entry_fresh_identifier_change_denies_child(self):
        self.ready_receipt()
        self.serial = 'swapped-after-admission'
        with self.assertRaisesRegex(ValueError,'身份'), patch.object(subprocess,'call',side_effect=AssertionError('意外打开会话')):
            gate.main()
        self.assertEqual(len(self.contact),2)
        self.assertFalse((self.folder/'entry/admitted.json').exists())

    def test_entry_replays_both_original_identity_receipts(self):
        self.ready_receipt()
        for offset in (0,gate.PERIOD):
            for filename in ('model.txt','original-hidumper.txt','targets.txt','stableIdSha256.txt','hidumper.txt'):
                with self.subTest(offset=offset,filename=filename):
                    path = self.state/str(FIRST+offset)/filename
                    saved = path.read_bytes()
                    path.unlink()
                    with self.assertRaises((ValueError,OSError)):
                        gate.eligible()
                    path.write_bytes(saved)
        self.assertEqual(self.contact,[])


class ClockTests(unittest.TestCase):
    def exercise(self, device, clock, latency_ms, reaches_log=False):
        with tempfile.TemporaryDirectory() as directory, ExitStack() as handles:
            root = Path(directory)
            gate.write(root/'admitted.json', {'start': {'device': NEW}})
            (root/'hidumper.txt').write_text(''.join(
                '__holder_'+key+'__\n'+('State: AWAKE   Reason: PLUG_CHANGE   Time: 100\n' if key=='power' else '')
                for key in gate.SERVICES))
            args = Namespace(hdc=FAKE, device=device, output=root/'guard')
            elapsed = 0

            def now():
                return elapsed

            def read_date(command, **kwargs):
                nonlocal elapsed
                self.assertEqual(command, [FAKE,'-t',NEW,'shell','date','+%s.%N'])
                elapsed += latency_ms * 1_000_000
                return clock

            def fake_popen(command, **kwargs):
                self.assertTrue(reaches_log, '未通过时钟核验就启动了日志读取')
                self.assertEqual(command[:5], [FAKE,'-t',NEW,'shell','hilog'])
                raise InterruptedError('离线用例已核实日志读取的目标地址')

            open_path = Path.open

            def managed_open(path, *args, **kwargs):
                stream = open_path(path, *args, **kwargs)
                if path == root/'guard/events.jsonl':
                    handles.callback(stream.close)
                return stream

            with patch.dict(os.environ, OH_LADYBIRD_HOLDER_GATE=str(root)), \
                    patch('time.monotonic_ns', side_effect=now), patch('time.sleep'), \
                    patch.object(subprocess, 'check_output', side_effect=read_date) as dates, \
                    patch.object(subprocess, 'Popen', side_effect=fake_popen), patch.object(Path,'open',managed_open):
                with self.assertRaises(InterruptedError) as refusal:
                    guard_run(args)
            log = args.output/'events.jsonl'
            events = [json.loads(line)['kind'] for line in log.read_text().splitlines()] if log.exists() else []
            return str(refusal.exception), dates.call_count, events

    def test_old_target_rejected_before_clock(self):
        reason, calls, events = self.exercise(OLD, '', 0)
        self.assertIn('目标不符',reason)
        self.assertEqual((calls, events), (0, []))

    def test_rebound_target_still_requires_subsecond_precision(self):
        reason, calls, events = self.exercise(NEW,'1800000000.000000000',1)
        self.assertIn('毫秒精度',reason)
        self.assertEqual((calls, events),(3,['clock-sample']*3+['aborted']))

    def test_rebound_target_still_requires_bounded_clock_rtt(self):
        reason, calls, events = self.exercise(NEW,'1800000000.123000000',251)
        self.assertIn('往返过长',reason)
        self.assertEqual((calls, events),(3,['clock-sample']*3+['aborted']))

    def test_accepted_clock_uses_new_address_for_log_stream(self):
        reason, calls, events = self.exercise(NEW,'1800000000.123000000',250,True)
        self.assertIn('日志读取的目标地址', reason)
        self.assertEqual((calls,events),(1,['clock-sample','clock','log-scope']))


if __name__ == '__main__':
    def enforce_offline(event, args):
        if event in ('subprocess.Popen','os.system','os.posix_spawn','os.exec','os.fork') or event.startswith('socket.'):
            raise AssertionError('离线回归意外请求外部进程或网络：'+event)

    sys.addaudithook(enforce_offline)
    unittest.main()
