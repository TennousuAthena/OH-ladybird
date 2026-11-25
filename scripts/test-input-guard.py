import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from input_guard import Ledger, guarded_input


POWER = 'C02902/powermgr/PowerSvc'
MSG = 'PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'


def pulse(ledger, stamp):
    ledger.event(stamp,'1842','5953',POWER,MSG)


def click(ledger):
    ledger.begin(['uitest','uiInput','click','1367','356'],'10701',90)
    for offset, pressed, action, pointer, serial in [(100,1,'D',2,185),(202,0,'U',4,186)]:
        ledger.event(offset,'123','123','C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1367, 356')
        ledger.event(offset,'986','3427','C02805/multimodalinput/InputKeyFlow',f'[P:{action}:{serial}|586]SendMsg:10701, pointerAc:{pointer}, PI:10000')
        if pressed: pulse(ledger,offset)
    ledger.end(225)


class RefreshAgreementTests(unittest.TestCase):
    archive = Path(__file__).resolve().parents[1]/'build/speedometer-audited-37.ik45w2sz'

    def compare(self, snapshots, pulses):
        actions = []
        def reply(action, **fields):
            actions.append(action)
            return {'pulses':pulses} if action=='settle' else {}
        with patch.dict(os.environ,OH_LADYBIRD_INPUT_GUARD='host-replay'), patch('input_guard.request',side_effect=reply):
            guarded_input(lambda: None,'fixture',['uitest','uiInput','click','417','546'],target='36359',power=iter(snapshots).__next__)
        self.assertEqual(actions,['begin','end','settle','checkpoint'])

    def test_absolute_difference(self):
        for difference in (-50,-13,-12,7,12,13,50):
            with self.subTest(difference=difference):
                refresh = (102458792,102810724,102810724+995+difference)
                raw = [f'Last Refresh: {value}\nLast Screen Off: 70470075' for value in refresh]
                if abs(difference)<=12:
                    self.compare(raw,[1795619190734,1795619191729])
                else:
                    with self.assertRaisesRegex(InterruptedError,'Last Refresh'):
                        self.compare(raw,[1795619190734,1795619191729])

    def test_invalid_broadcasts_rejected_before_comparison(self):
        for gap,tid,third in [(1100,'5953',False),(995,'5954',False),(995,'5953',True)]:
            with self.subTest(gap=gap,tid=tid,third=third):
                ledger = Ledger()
                click(ledger)
                with self.assertRaisesRegex(InterruptedError,'USER_ACTIVITY'):
                    ledger.event(100+gap,'1842',tid,POWER,MSG)
                    if third: pulse(ledger,100+gap+995)

    @unittest.skipUnless(archive.is_dir(),'本机无 #39 点击原件')
    def test_original_power_receipts_and_system_events(self):
        arm = self.archive/'archive/runs/system/Speedometer3.1/1/final/capture/Speedometer3.1/1-ladybird/command-receipts'
        files = ('c06727b49dab4e1da7ede4b1c56faef0','23cf0eb5935b4570bb787e75f9e26176','cb64a3947ebe43e3b021e60bd5c8ef0c')
        raw = [json.loads((arm/(name+'.json')).read_bytes())['stdout'] for name in files]
        records = [json.loads(line) for line in (self.archive/'input-guard/events.jsonl').read_bytes().splitlines()]
        registered, = [row for row in records if row['kind']=='registered']
        settled, = [row for row in records if row['kind']=='settled']
        ledger = Ledger()
        ledger.begin(registered['command'],registered['target'],registered['deviceStartMs'])
        for row in records:
            if row['kind']=='system':
                stamp,pid,tid,_,tag,message = row['line'].split(maxsplit=5)
                stamp = int(stamp.replace('.',''))
                ledger.event(stamp,pid,tid,tag[:-1],message)
                ledger.check_first_pulses(stamp)
            elif row['kind']=='command' and row['packet']['action']=='end':
                ledger.end(settled['inputs'][0]['end'])
        matched, = ledger.settle(settled['watermark'])
        pulses = [event[2] for event in matched['pulses']]
        self.assertEqual(pulses,[1795619190734,1795619191729])
        self.compare(raw,pulses)


class InputGuardTests(unittest.TestCase):
    def setUp(self):
        self.host_ns = 0
        self.guard = Ledger(lambda: self.host_ns)
        self.load_prefix('click')

    def load_prefix(self, gesture):
        path = Path(__file__).with_name('fixtures')/f'input-guard-34-{gesture}.jsonl'
        begin, *lines = [json.loads(line) for line in path.read_text().splitlines()]
        self.command = begin.get('packet', begin)
        self.prefix = []
        for row in lines:
            timestamp, pid, tid, _, tag, message = row['line'].split(maxsplit=5)
            self.prefix.append((row['hostNs'], (int(timestamp.replace('.','')),pid,tid,tag[:-1],message)))
        self.first = self.prefix[2][1][0]

    def start_click(self, start=None):
        self.guard.begin(self.command['command'],self.command['target'],self.first-100 if start is None else start)

    def feed(self, index, *, arrival=None, shift=0):
        host, (stamp,*fields) = self.prefix[index]
        self.host_ns = host if arrival is None else arrival
        self.guard.event(stamp+shift,*fields)
        self.guard.check_first_pulses(stamp+shift)

    def test_real_click_prefix_then_synthetic_completion(self):
        self.start_click()
        for index in range(4): self.feed(index)
        self.assertEqual(self.guard.active['inject'][-1][0],'up')
        with self.assertRaises(InterruptedError): self.guard.settle(self.first+2500)
        self.guard.event(self.first+100,'986','3427','C02805/multimodalinput/InputKeyFlow','[P:U:104344|586]SendMsg:1255, pointerAc:4, PI:10000')
        self.guard.end(self.first+120)
        pulse(self.guard,self.first+1000)
        with self.assertRaises(InterruptedError): self.guard.settle(self.first+2499)
        self.assertEqual(self.guard.settle(self.first+2500)[0]['target'],'1255')

    def test_buffered_evidence_uses_host_arrival_clock(self):
        self.start_click(); self.feed(2)
        host = self.host_ns
        self.guard.check_first_pulses(self.first+300)
        self.feed(0,arrival=host+490_000_000)
        self.feed(1,arrival=host+499_999_999)
        self.host_ns = host+900_000_000
        self.guard.check_pointer_arrivals()

    def test_missing_press_or_delivery_cannot_arrive_after_deadline(self):
        for missing in (0,1):
            with self.subTest(missing=missing):
                self.guard = Ledger(lambda: self.host_ns)
                self.start_click(); self.feed(1-missing); self.feed(2)
                deadline = self.host_ns+500_000_000
                self.host_ns = deadline-1
                self.guard.check_first_pulses(self.first+1000)
                with self.assertRaisesRegex(InterruptedError,'超时'): self.feed(missing,arrival=deadline)

    def test_click_device_causality_bounds(self):
        for lag in (-1,0,15,16):
            with self.subTest(lag=lag):
                self.guard = Ledger(lambda: self.host_ns)
                self.start_click(); self.feed(0,shift=14-lag); self.feed(1,shift=9-lag)
                if 0 <= lag <= 15: self.feed(2)
                else:
                    with self.assertRaisesRegex(InterruptedError,'因果窗口'): self.feed(2)

    def test_up_cannot_replace_missing_press(self):
        self.start_click(); self.feed(1); self.feed(2)
        with self.assertRaisesRegex(InterruptedError,'因果窗口'): self.feed(3)

    def test_real_prefix_requires_command_interval_and_target(self):
        with self.assertRaisesRegex(InterruptedError,'未登记'): self.feed(2)
        self.start_click(self.first-13)
        with self.assertRaisesRegex(InterruptedError,'区间外'): self.feed(0)
        self.guard = Ledger(lambda: self.host_ns)
        self.command['target'] = '1256'
        self.start_click(); self.feed(0)
        with self.assertRaisesRegex(InterruptedError,'目标不符'): self.feed(1)

    def test_home_and_volume_keys_match_only_the_registered_key(self):
        ledger = Ledger()
        ledger.begin(['uitest','uiInput','keyEvent','22'],None,90)
        ledger.event(100,'123','123','C03100/uitest/UiTestKit_Server','Inject keyEvent down, keycode:22')
        ledger.event(103,'986','2','C02805/multimodalinput/InputDeviceManager','[K:D:30|1]Find keyboard device')
        pulse(ledger,107)
        with self.assertRaisesRegex(InterruptedError,'项目按下'): ledger.check_first_pulses(118)
        for code, other in [('1','22'), ('22','1')]:
            ledger=Ledger()
            ledger.begin(['uitest','uiInput','keyEvent',code],None,90)
            tag='C03100/uitest/UiTestKit_Server'
            with self.assertRaisesRegex(InterruptedError,'未知键码'):
                ledger.event(100,'123','123',tag,'Inject keyEvent down, keycode:'+other)
            for stamp,phase,serial in [(100,'down',30),(160,'up',31)]:
                ledger.event(stamp,'123','123',tag,f'Inject keyEvent {phase}, keycode:{code}')
                ledger.event(stamp,'986','2','C02805/multimodalinput/InputDeviceManager',
                             f'[K:{phase[0].upper()}:{serial}|1]Find keyboard device')
            pulse(ledger,100); ledger.end(180); pulse(ledger,1100)
            self.assertEqual(ledger.settle(2600)[0]['args'],['keyEvent',code])
        with self.assertRaises(InterruptedError):
            Ledger().begin(['uitest','uiInput','keyEvent','2'],None,90)

    def test_real_swipe_prefix_then_synthetic_completion(self):
        self.load_prefix('swipe')
        self.guard.begin(self.command['command'],self.command['target'],self.command['deviceStartMs'])
        for index in range(len(self.prefix)): self.feed(index)
        self.assertEqual([item[0] for item in self.guard.active['inject']], ['down','move','move','move'])
        self.assertEqual(len(self.guard.active['pulses']),1)
        self.guard.event(self.first+20,'986','3427','C02805/multimodalinput/InputKeyFlow','[P:M:104348|586]SendMsg:1255, pointerAc:3, PI:10000')
        self.guard.event(self.first+35,'7507','7507','C03100/uitest/UiTestKit_Server','Add touchItem, finger:0, pressed:0, location:1600, 600')
        self.guard.event(self.first+37,'986','3427','C02805/multimodalinput/InputKeyFlow','[P:U:104349|586]SendMsg:1255, pointerAc:4, PI:10000')
        self.guard.end(self.first+910)
        pulse(self.guard,self.first+1000)
        with self.assertRaisesRegex(InterruptedError,'稳定期'): self.guard.settle(self.first+2499)
        self.assertEqual(self.guard.settle(self.first+2500)[0]['target'],'1255')

    def test_swipe_ambiguous_delayed_pulse_and_missing_tail(self):
        self.load_prefix('swipe')
        self.guard.begin(self.command['command'],self.command['target'],self.command['deviceStartMs'])
        for index in range(len(self.prefix)): self.feed(index)
        self.guard.end(self.first+900)
        with self.assertRaises(InterruptedError): self.guard.settle(self.first+3000)
        self.guard.begin(self.command['command'],self.command['target'],self.first+970)
        with self.assertRaisesRegex(InterruptedError,'歧义'): pulse(self.guard,self.first+1000)

    def test_swipe_missing_late_or_displaced_evidence(self):
        self.load_prefix('swipe')
        with self.assertRaisesRegex(InterruptedError,'未登记'): self.feed(2)
        self.guard.begin(self.command['command'],'1256',self.command['deviceStartMs'])
        self.feed(0)
        with self.assertRaisesRegex(InterruptedError,'目标不符'): self.feed(1)
        self.guard = Ledger(lambda: self.host_ns)
        self.guard.begin(self.command['command'],self.command['target'],self.command['deviceStartMs'])
        self.feed(0,shift=-9); self.feed(1,shift=-9)
        with self.assertRaisesRegex(InterruptedError,'因果窗口'): self.feed(2)
        for arrival in (499_999_999,500_000_000):
            self.guard = Ledger(lambda: self.host_ns)
            self.guard.begin(self.command['command'],self.command['target'],self.command['deviceStartMs'])
            self.feed(0); self.feed(2)
            if arrival==500_000_000:
                with self.assertRaisesRegex(InterruptedError,'超时'): self.feed(1,arrival=self.host_ns+arrival)
            else:
                self.feed(1,arrival=self.host_ns+arrival)
                for pressed, y in [(1,1635),(0,600)]:
                    with self.assertRaisesRegex(InterruptedError,'坐标'):
                        self.guard.event(self.first+20,'7507','7507','C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1601, {y}')

    def test_four_complete_swipes(self):
        ledger=Ledger()
        for index in range(4):
            start=2000*index
            ledger.begin(['uitest','uiInput','swipe','1600','1640','1600','600','900'],'99',start)
            for offset,pressed,phase,action,y in [(10,1,'D',2,1640),(30,1,'M',3,1100),(50,0,'U',4,600)]:
                ledger.event(start+offset,'10','10','C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1600, {y}')
                ledger.event(start+offset,'20','20','C02805/multimodalinput/InputKeyFlow',f'[P:{phase}:{offset}|1]SendMsg:99, pointerAc:{action}, PI:10000')
                if phase=='D': pulse(ledger,start+offset)
            ledger.end(start+120); pulse(ledger,start+1010)
        self.assertEqual(len(ledger.settle(9000)),4)

    def test_factors_and_stability(self):
        for gap in (992,1000,1001):
            ledger=Ledger(); click(ledger); pulse(ledger,100+gap)
            with self.assertRaises(InterruptedError): ledger.settle(1599+gap)
            self.assertEqual(len(ledger.settle(1600+gap)),1)
            with self.assertRaises(InterruptedError): pulse(ledger,2100+gap)

    def test_isolated_service_or_missing_chain(self):
        clock = 0
        ledger=Ledger(lambda: clock)
        with self.assertRaises(InterruptedError): pulse(ledger,1000)
        ledger.begin(['uitest','uiInput','click','1','2'],'1',900); pulse(ledger,1000)
        ledger.check_first_pulses(1011)
        clock = 500_000_000
        with self.assertRaises(InterruptedError): ledger.check_first_pulses(1011)
        ledger.end(1100)
        with self.assertRaises(InterruptedError): ledger.settle(4000)

    def test_extra_or_missing_pulse(self):
        ledger=Ledger(); click(ledger)
        with self.assertRaises(InterruptedError): ledger.settle(5000)
        with self.assertRaises(InterruptedError): pulse(ledger,2000)
        pulse(ledger,1100)
        with self.assertRaises(InterruptedError): pulse(ledger,2100)

    def test_foreign_target_or_publisher(self):
        ledger=Ledger(); click(ledger)
        with self.assertRaises(InterruptedError): ledger.event(1100,'1842','999',POWER,MSG)
        with self.assertRaises(InterruptedError): ledger.event(200,'986','2','C02805/multimodalinput/InputKeyFlow','[P:U:186|586]SendMsg:10702, pointerAc:4, PI:10000')


class SwipeStreamTests(unittest.TestCase):
    def setUp(self):
        fixture = Path(__file__).with_name('fixtures')/'input-guard-35-swipes.jsonl'
        self.records = [json.loads(line) for line in fixture.read_text().splitlines()]

    def replay(self, records):
        guard = Ledger(lambda: host_ns)
        for record in records:
            host_ns = record['hostNs']
            if record['kind']=='registered':
                guard.begin(record['command'],record['target'],record['deviceStartMs'])
            elif record['kind']=='command':
                self.assertEqual(record['packet']['action'],'end')
                guard.end(host_ns//1_000_000 + 1795158862522)
            else:
                timestamp,pid,tid,_,tag,msg = record['line'].split(maxsplit=5)
                stamp = int(timestamp.replace('.',''))
                guard.event(stamp,pid,tid,tag[:-1],msg)
                guard.check_first_pulses(stamp)
        return guard

    def test_archived_two_swipes(self):
        guard = self.replay(self.records)
        self.assertEqual([(len(row['inject']),len(row['delivery']),len(row['pulses'])) for row in guard.pending],
                         [(232,2,2),(49,1,1)])
        self.assertEqual([event[1] for event in guard.pending[0]['delivery']], [104581,104812])
        self.assertEqual(guard.active['pulses'][0][2]-guard.active['inject'][-1][2],7)
        with self.assertRaisesRegex(InterruptedError,'未完成'): guard.settle(1795616340000)
        end = next(index for index,row in enumerate(self.records) if row['kind']=='command')
        first_only = self.replay(self.records[:end+1])
        watermark = first_only.pending[0]['end']+1500
        self.assertEqual(len(first_only.settle(watermark)),1)

    def test_stream_requires_recent_point_and_target_down(self):
        tail = self.records[-1]
        for lag in (20,21):
            guard = self.replay(self.records[:-1])
            stamp = guard.active['inject'][-1][2]+lag
            pulse(guard,stamp)
            if lag==20: guard.check_first_pulses(stamp)
            else:
                with self.assertRaises(InterruptedError): guard.check_first_pulses(stamp)
        records = [row for row in self.records if '[P:D:104813' not in row.get('line','')]
        guard = self.replay(records)
        guard.clock = lambda: tail['hostNs']+500_000_000
        with self.assertRaisesRegex(InterruptedError,'目标按下'): guard.check_pointer_arrivals()

    def test_broken_injection_stream(self):
        for before,after in [('10482 10482','99999 10482'),('10482 10482','10482 99999'),('finger:0','finger:1'),
                             ('1600, 1423','1601, 1423'),('1600, 1423','1600, 1429'),
                             ('1600, 1423','1600, 599')]:
            with self.subTest(change=after):
                records = list(self.records)
                records[-2] = dict(records[-2],line=records[-2]['line'].replace(before,after))
                with self.assertRaises(InterruptedError): self.replay(records)
        records = self.records[:-5]+self.records[-2:]
        with self.assertRaisesRegex(InterruptedError,'点间隔'): self.replay(records)

    def test_open_registration_alone_cannot_explain_late_pulse(self):
        guard = self.replay(self.records[:-1])
        with self.assertRaisesRegex(InterruptedError,'未登记'):
            pulse(guard,guard.active['start']+1500)
        guard.end(guard.active['inject'][-1][2])
        with self.assertRaisesRegex(InterruptedError,'未登记'):
            pulse(guard,1795616323607)

    def test_real_endpoints_and_extra_broadcast(self):
        end = next(index for index,row in enumerate(self.records) if row['kind']=='command')
        records = self.records[:end+1]
        guard = self.replay(records)
        for offset in (1,1499,1500):
            with self.assertRaisesRegex(InterruptedError,'未登记'):
                pulse(guard,guard.pending[0]['end']+offset)
        for replacement in ('SendMsg:999','[P:U:104581','pointerAc:2'):
            with self.subTest(replacement=replacement):
                source = next(row for row in records if '[P:U:' in row.get('line',''))
                old = {'SendMsg:999':'SendMsg:1255','[P:U:104581':'[P:U:104812','pointerAc:2':'pointerAc:4'}[replacement]
                changed = [dict(row,line=row['line'].replace(old,replacement)) if row is source else row for row in records]
                with self.assertRaises(InterruptedError): self.replay(changed)
        guard = self.replay([row for row in records if '[P:U:' not in row.get('line','')])
        with self.assertRaises(InterruptedError): guard.settle(guard.pending[0]['end']+1500)


if __name__=='__main__': unittest.main()
