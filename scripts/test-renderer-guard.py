import hashlib
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import renderer_guard as guard


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent/'build/acceptance-24-holder/resume35/audio37-1795617701'
EXCERPT = (HERE/'fixtures/renderer-37-distributed-excerpt.txt').read_text()
POLICY = '''AudioRenderer stream:
 - audiorenderer stream size : 1
 - rendererStatus : 1
 - clientUID : 20020057
 - streamId : 100013
 - deviceType : 2
 - streamUsage : 1
 - rendererState : 1
AudioCapturer stream:
'''
EMPTY = '''Playback Streams
- 0 Playback stream (s) available:
Hpae AudioServer Record source Dump:
 - currentRendererStreamCnt is 0
  - active output device: 2
  - audio stream volume size: 0
'''
EMPTY_POLICY = 'AudioRenderer stream:\n - audiorenderer stream size : 0\nAudioCapturer stream:\n'
NAMES = 'VOICE_CALL MUSIC RING VOICE_ASSISTANT SYSTEM WAKEUP VOICE_COMMUNICATION CAMCORDER'.split()
VOLUME = ''.join(f' - {name}: 5\n' for name in NAMES)+' MUSIC: mute = 0  minLevel = 0\n  - ringerMode: 2\n'
for code in (0,1,2,4,5,6,7,12,18):
    VOLUME += f'  - AudioStreamType: {code}   volumeLevel: 5\n  - AudioStreamType: {code}   streamMuteStatus: 0\n'
ROUTES = 'Highest priority output device: SPEAKER\n  - device name:SPEAKER\n  - device type:2\n  - device id:1\n  - device role:2\nVolume Info for all devices:\n'
for name in 'MUSIC RING SYSTEM ALARM VOICE_CALL NOTIFICATION DTMF VOICE_ASSISTANT ACCESSIBILITY ULTRASONIC WAKEUP UNKNOWN UNKNOWN'.split():
    ROUTES += f' - DeviceType: SPEAKER\tAudioStreamType: {name}\tVolumeValue: 5\n'
PS = f' 29893 669 20020057 {guard.MUSIC} {guard.MUSIC}\n'
STATUS = 'Name:\tei.hmsapp.music\nPid:\t29893\nUid:\t20020057\t20020057\t20020057\t20020057\n'
CMD = guard.MUSIC.encode()+b'\0'*20


class RendererTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.out = Path(root.name)/'guard'
        self.data = {guard.DISTRIBUTED:EXCERPT.encode(), guard.STREAMS:POLICY.encode(), guard.VOLUME:VOLUME.encode(),
                     guard.ROUTES:ROUTES.encode(), guard.PROCESSES:PS.encode(), 'cat /proc/29893/status':STATUS.encode(),
                     'cat /proc/29893/cmdline':CMD}
        self.commands = []

    def run_fake(self, argv, **kwargs):
        self.assertEqual(argv[:4],['fake-hdc','-t','fixture','shell'])
        command = argv[4]
        self.commands.append(command)
        return subprocess.CompletedProcess(argv,0,self.data[command],b'')

    def arm(self):
        return guard.renderer_guard('fixture','fake-hdc',self.out)

    def test_zero_and_paused(self):
        self.assertIsNone(guard.renderer(EMPTY,EMPTY_POLICY))
        stream = guard.renderer(EXCERPT,POLICY)
        self.assertEqual((stream['session'],stream['pid'],stream['state']),(100013,29893,'STOPPED/PAUSED'))
        guard.identity(stream,PS,STATUS,CMD)
        guard.speaker(EXCERPT,ROUTES,POLICY,stream)

    def test_unknown_and_project_streams_even_paused(self):
        for app in ('RequestServer','WebContent','moe.kiwi.ladybird','com.huawei.hmos.browser','unknown'):
            with self.subTest(app=app), self.assertRaises(ValueError): guard.renderer(EXCERPT.replace(guard.MUSIC,app),POLICY)

    def test_missing_or_inconsistent_evidence(self):
        for old,new in [('STOPPED/PAUSED','RUNNING'),('IDEL','RUNNING'),('currentRendererStreamCnt is 1',''),
                        ('is 1','is 2'),('Stream 1','Stream 1\n  Stream 2'),('  - Process Id:', '  - unknown:'),
                        ('appid:29893','appid:29894'),('created stream: 0','created stream: 1'),('appPid: 29893','appPid: 1')]:
            with self.subTest(old=old), self.assertRaises(ValueError): guard.renderer(EXCERPT.replace(old,new),POLICY)
        for old in ('streamId : 100013','clientUID : 20020057','rendererState : 1'):
            with self.assertRaises(ValueError): guard.renderer(EXCERPT,POLICY.replace(old,''))
        with self.assertRaises(ValueError): guard.renderer(EMPTY+'  - session id:100013\n',EMPTY_POLICY)

    def test_identity_and_route(self):
        stream = guard.renderer(EXCERPT,POLICY)
        for ps,status,cmd in [(PS*2,STATUS,CMD),(PS,STATUS.replace('20020057','1'),CMD),(PS,STATUS,b'RequestServer\0'),
                              (PS.replace(guard.MUSIC,'WebContent'),STATUS,CMD)]:
            with self.assertRaises(ValueError): guard.identity(stream,ps,status,cmd)
        for dump,routes,policy in [(EXCERPT,ROUTES.replace('device: SPEAKER','device: BLUETOOTH_A2DP'),POLICY),
                                  (EXCERPT.replace('output device: 2','output device: 8'),ROUTES,POLICY),
                                  (EXCERPT,ROUTES,POLICY.replace('deviceType : 2','deviceType : 8'))]:
            with self.assertRaises(ValueError): guard.speaker(dump,routes,policy,stream)

    def test_poll_observes_transient_failure_and_archives_after(self):
        with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaises(RuntimeError):
            with self.arm() as active:
                active.checkpoint()
                self.data[guard.DISTRIBUTED] = EXCERPT.replace('IDEL','RUNNING').encode()
                active.thread.join(2)
                self.assertFalse(active.thread.is_alive())
                self.data[guard.DISTRIBUTED] = EXCERPT.encode()
                active.checkpoint()
        self.assertFalse(json.loads((self.out/'during-00003/receipt.json').read_text())['ok'])
        self.assertTrue((self.out/'after/volume.txt').is_file())
        self.assertFalse(json.loads((self.out/'summary.json').read_text())['ok'])

    def test_successful_arm_preserves_raw_evidence(self):
        with patch.object(subprocess,'run',side_effect=self.run_fake):
            with self.arm() as active: active.checkpoint()
        self.assertTrue(json.loads((self.out/'summary.json').read_text())['ok'])
        for phase in ('before','during-00001','during-00002','after'):
            self.assertEqual((self.out/phase/'cmdline.bin').read_bytes(),CMD)
            self.assertEqual(json.loads((self.out/phase/'receipt.json').read_text())['renderer']['pid'],29893)
        self.assertEqual(self.commands.count(guard.VOLUME),2)

    def test_volume_change_and_body_failure(self):
        with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaisesRegex(ValueError,'原表'):
            with self.arm(): self.data[guard.VOLUME] = VOLUME.replace('ringerMode: 2','ringerMode: 1').encode()
        self.assertFalse(json.loads((self.out/'summary.json').read_text())['volume.txt'])
        self.out = self.out.parent/'second'
        with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaises(KeyboardInterrupt):
            with self.arm(): raise KeyboardInterrupt()
        self.assertTrue((self.out/'after/receipt.json').is_file())

    def test_zero_baseline_cannot_admit_new_music(self):
        self.data.update({guard.DISTRIBUTED:EMPTY.encode(),guard.STREAMS:EMPTY_POLICY.encode()})
        with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaisesRegex((ValueError,RuntimeError),'既有暂停流'):
            with self.arm() as active:
                active.checkpoint()
                self.data.update({guard.DISTRIBUTED:EXCERPT.encode(),guard.STREAMS:POLICY.encode()})

    def test_failed_read_preserves_stdout_and_stderr(self):
        def fail(argv, **kwargs):
            if argv[-1]==guard.DISTRIBUTED:
                raise subprocess.TimeoutExpired(argv,3,output=b'partial dump',stderr=b'lost')
            return self.run_fake(argv,**kwargs)
        with patch.object(subprocess,'run',side_effect=fail), self.assertRaises(subprocess.TimeoutExpired):
            with self.arm(): self.fail('缺少原件仍进入正文')
        self.assertEqual((self.out/'before/AudioDistributed.txt').read_bytes(),b'partial dump')
        self.assertEqual((self.out/'before/AudioDistributed.txt.stderr').read_bytes(),b'lost')
        self.assertFalse(json.loads((self.out/'summary.json').read_text())['ok'])

    def test_multiple_renderers_archive_each_process(self):
        extra = ('  Stream 2\n  - Process Id: 990\n  - User Id: 500\n'
                 '  - Application Name: RequestServer\n  - Status: RUNNING\n')
        self.data[guard.DISTRIBUTED] = EXCERPT.replace('Hpae AudioServer Record',extra+'Hpae AudioServer Record').replace('is 1','is 2').encode()
        self.data[guard.PROCESSES] += b' 990 1 500 RequestServer RequestServer\n'
        with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaisesRegex(ValueError,'额外渲染流'):
            with self.arm(): self.fail('额外流进入正文')
        receipt = json.loads((self.out/'before/receipt.json').read_bytes())
        self.assertEqual(receipt['currentRendererStreamCnt'],2)
        self.assertEqual([(item['pid'],item['process']['name'],item['state']) for item in receipt['playback']],
                         [('29893',guard.MUSIC,'STOPPED/PAUSED'),('990','RequestServer','RUNNING')])

    def test_changed_position_or_session_is_not_baseline(self):
        for old,new in [('read position: 0','read position: 1'),('100013','100014')]:
            with self.subTest(old=old):
                self.out = self.out.parent/new.split()[-1]
                self.data.update({guard.DISTRIBUTED:EXCERPT.encode(),guard.STREAMS:POLICY.encode()})
                with patch.object(subprocess,'run',side_effect=self.run_fake), self.assertRaisesRegex(ValueError,'既有暂停流'):
                    with self.arm() as active:
                        active.checkpoint()
                        self.data[guard.DISTRIBUTED] = EXCERPT.replace(old,new).encode()
                        self.data[guard.STREAMS] = POLICY.replace(old,new).encode()

    @unittest.skipUnless(ARCHIVE.is_dir(),'本机无 #37 完整原件')
    def test_original_archive_identity_and_route_refusal(self):
        manifest = json.loads((ARCHIVE/'manifest.json').read_text())
        def raw(name):
            data = (ARCHIVE/name).read_bytes()
            entry = manifest.get(name) or manifest[Path(name).stem]
            self.assertEqual(hashlib.sha256(data).hexdigest(),entry['sha256'])
            return data
        dump, routes, streams = (raw(name).decode() for name in ('AudioDistributed-full.txt','policy-routes.txt','policy-streams.txt'))
        music = guard.renderer(dump,streams)
        guard.identity(music,raw('processes.txt').decode(),raw('pid-29893-status.txt').decode(),raw('pid-29893-cmdline.bin'))
        guard.volume_tables(raw('policy-volume.txt').decode(),routes)
        with self.assertRaisesRegex(ValueError,'SPEAKER'): guard.speaker(dump,routes,streams,music)


class AuditedTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.audit = self.root/'audit.json'
        self.record = dict(workload='fps',expressions=list(guard.EXPRESSIONS),hits=[],files={'scroll.html':'1'*64})
        self.audit.write_text(json.dumps(self.record))
        self.playback = EXCERPT.split('Hpae AudioServer Record')[0]
        self.calls = []

    def packet(self, start, end):
        def stamp(ns): return f'{ns//10**9}.{ns%10**9:09d}\n'.encode()
        return guard.MARKER.join([stamp(start),self.playback.encode(),POLICY.encode(),STATUS.encode(),CMD,stamp(end)])

    def run_fake(self, argv, **kwargs):
        self.assertEqual(argv[:4],['fake','-t','host','shell'])
        command = argv[-1]
        self.calls.append(command)
        if command==guard.TIMED_RENDERERS:
            start = time.time_ns()
            time.sleep(.001)
            data = self.packet(start,time.time_ns())
        else:
            data = {guard.ROUTES:ROUTES.replace('device: SPEAKER','device: BLUETOOTH_A2DP'),guard.VOLUME:VOLUME,
                    guard.DISTRIBUTED:EXCERPT,guard.STREAMS:POLICY,guard.PROCESSES:PS,
                    'cat /proc/29893/status':STATUS,'cat /proc/29893/cmdline':CMD}[command]
            if command==guard.DISTRIBUTED and self.calls.count(command)==2:
                time.sleep(1.1)
            if command in (guard.ROUTES,guard.VOLUME) and self.calls.count(command)==2: data += '\n'
            if isinstance(data,str): data = data.encode()
        return subprocess.CompletedProcess(argv,0,data,b'')

    def test_route_change_and_slow_post_snapshot(self):
        out = self.root/'arm'
        with patch.object(subprocess,'run',side_effect=self.run_fake):
            with guard.renderer_guard('host','fake',out,mode=guard.AUDITED_MODE,workload='fps',audit=self.audit) as monitor:
                monitor.checkpoint()
        summary = json.loads((out/'summary.json').read_bytes())
        self.assertTrue(summary['ok'])
        self.assertFalse(summary['routes.txt'] or summary['volume.txt'])
        self.assertLessEqual(summary['maxIntervalNs'],guard.SECOND_NS)
        self.assertEqual(summary['auditSha256'],hashlib.sha256(self.audit.read_bytes()).hexdigest())
        self.assertGreaterEqual(self.calls.count(guard.TIMED_RENDERERS),4)
        self.assertLess(max(i for i,cmd in enumerate(self.calls) if cmd==guard.TIMED_RENDERERS),
                        max(i for i,cmd in enumerate(self.calls) if cmd==guard.DISTRIBUTED))
        self.assertEqual(self.calls.count(guard.PROCESSES),2)
        self.assertEqual(self.calls.count(guard.DISTRIBUTED),2)
        phases = [out/'before',*sorted(out.glob('during-*')),out/'after']
        receipts = [json.loads((phase/'receipt.json').read_text()) for phase in phases]
        self.assertLess(receipts[0]['hostEndNs'],summary['bodyStartNs'])
        self.assertLess(summary['bodyEndNs'],receipts[-1]['hostStartNs'])
        self.assertLess(receipts[-1]['hostEndNs'],json.loads((out/'after/full-receipt.json').read_bytes())['startNs'])
        self.assertEqual((out/'after/AudioDistributed-playback.txt').read_text(),self.playback)
        for previous,current in zip(receipts,receipts[1:]):
            for clock in ('host','device'):
                self.assertEqual(current[clock+'IntervalNs'],current[clock+'EndNs']-previous[clock+'StartNs'])
        self.assertEqual(summary['maxIntervalNs'],max(r[k+'IntervalNs'] for r in receipts for k in ('host','device')))

    def test_each_clock_rejects_one_ns_over_and_archives_interval(self):
        for host,device in [(10**9,10**9),(10**9+1,10**9),(10**9,10**9+1),(1405100583,1325382500)]:
            with self.subTest(host=host,device=device):
                label = f'{host}-{device}'
                monitor = guard.AuditedMonitor(lambda cmd:self.packet(1090,1000+device),self.root)
                monitor.previous = (2000,1000,1050)
                with patch.object(time,'monotonic_ns',side_effect=[2100,2100,2000+host,2100+host]):
                    if max(host,device)>10**9:
                        with self.assertRaisesRegex(ValueError,'超过 1 秒'): monitor.sample(label)
                    else: monitor.sample(label)
                result = json.loads((self.root/label/'receipt.json').read_bytes())
                self.assertEqual((result['hostIntervalNs'],result['deviceIntervalNs']),(host,device))
                self.assertEqual(result['ok'],max(host,device)<=10**9)

    def test_not_admitted_before_device_read(self):
        cases = [('JetStream2.2',{}),('media',{}),('mirror-lua',{}),('fps',{'hits':['.play(']}),
                 ('fps',{'expressions':[]}),('fps',{'files':{}})]
        for index,(case,extra) in enumerate(cases):
            self.audit.write_text(json.dumps(dict(self.record,**extra)))
            with self.subTest(case=case,extra=extra), patch.object(subprocess,'run') as read, self.assertRaises(ValueError):
                with guard.renderer_guard('host','fake',self.root/str(index),mode=guard.AUDITED_MODE,workload=case,audit=self.audit):
                    self.fail('非法审计进入测量')
            read.assert_not_called()

    def test_audit_bound_to_each_eligible_case(self):
        for workload in guard.WORKLOADS:
            self.audit.write_text(json.dumps(dict(self.record,workload=workload)))
            directory = self.root/workload
            directory.mkdir()
            self.assertEqual(guard.bind_audit(workload,self.audit,directory),hashlib.sha256(self.audit.read_bytes()).hexdigest())
            self.assertEqual((directory/'source-audit.json').read_bytes(),self.audit.read_bytes())

    def test_quick_parser_requires_actual_count_identity_and_state(self):
        self.assertEqual(guard.fast_renderer(EMPTY.split('Hpae AudioServer Record')[0],EMPTY_POLICY),(0,None))
        for key in ('29893','20020057','100013',guard.MUSIC,'STOPPED/PAUSED','Playback Streams','Stream 1'):
            with self.subTest(key=key),self.assertRaises(ValueError): guard.fast_renderer(self.playback.replace(key,'unknown'),POLICY)
        with self.assertRaises(ValueError): guard.fast_renderer(self.playback,EMPTY_POLICY)

    @unittest.skipUnless((ARCHIVE.parents[1]/'resume40/timing/playback-0.txt').is_file(),'无持机快采原件')
    def test_holder_fast_dumps_and_failed_diagnostic(self):
        directory = ARCHIVE.parents[1]/'resume40'
        policy = (directory/'timing/0-streams.bin').read_text()
        for index in range(3):
            count,music = guard.fast_renderer((directory/f'timing/playback-{index}.txt').read_text(),policy)
            self.assertEqual((count,music['pid'],music['uid'],music['session']),(1,29893,20020057,100013))
        failed = json.loads((directory/'diagnostic-renderer/before/receipt.json').read_bytes())
        self.assertEqual(failed['hostEndNs']-failed['hostStartNs'],1405100583)
        self.assertEqual(failed['deviceEndNs']-failed['deviceStartNs'],1325382500)
        self.assertFalse(failed['ok'])

    @unittest.skipUnless((ARCHIVE.parents[1]/'resume40/playback-preflight/after/sample.bin').is_file(),'无持机整轮快采原件')
    def test_replay_raw_fast_series_including_rejected_tail(self):
        source = ARCHIVE.parents[1]/'resume40/playback-preflight'
        self.replay_series(source,('during-00013','after'))

    @unittest.skipUnless((ARCHIVE.parents[1]/'resume40/ordered-preflight/after/sample.bin').is_file(),'无持机顺序快采原件')
    def test_replay_ordered_preflight_and_coverage(self):
        source = ARCHIVE.parents[1]/'resume40/ordered-preflight'
        self.replay_series(source,())
        after = json.loads((source/'after/receipt.json').read_bytes())
        full = json.loads((source/'after/full-receipt.json').read_bytes())
        summary = json.loads((source/'summary.json').read_bytes())
        self.assertLess(summary['bodyEndNs'],after['hostStartNs'])
        self.assertLess(after['hostEndNs'],full['startNs'])
        self.assertTrue(full['ok'] and summary['ok'])

    def replay_series(self, source, rejected):
        monitor = guard.AuditedMonitor(lambda cmd:(phase/'sample.bin').read_bytes(),self.root)
        for phase in [source/'before',*sorted(source.glob('during-*')),source/'after']:
            original = json.loads((phase/'receipt.json').read_bytes())
            with self.subTest(phase=phase.name),patch.object(time,'monotonic_ns',side_effect=[original[key] for key in
                    ('startNs','hostStartNs','hostEndNs','endNs')]):
                if phase.name in rejected:
                    with self.assertRaisesRegex(ValueError,'超过 1 秒'): monitor.sample(phase.name)
                else: monitor.sample(phase.name)
            replay = json.loads((self.root/phase.name/'receipt.json').read_bytes())
            for key in ('ok','hostIntervalNs','deviceIntervalNs'):
                self.assertEqual(replay[key],original[key])
        self.assertEqual(monitor.max_interval_ns,json.loads((source/'summary.json').read_bytes())['maxIntervalNs'])


if __name__=='__main__': unittest.main()
