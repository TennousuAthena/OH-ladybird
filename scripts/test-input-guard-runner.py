"""Exercise the real supervisor and socket client with a host-only fake hdc."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent


def emit(tag, message, stamp=None):
    print(f'{time.time() if stamp is None else stamp:.3f} 1842 5953 I {tag}: {message}',flush=True)


def fake():
    if 'date' in sys.argv:
        seconds,nanos=divmod(time.time_ns(),10**9)
        print(f'{seconds}.{0 if os.environ["MODE"]=="zero" else nanos:09d}'); return
    folder=Path(os.environ['TEST_DIR']); sent=False; delayed=False
    mode=os.environ['MODE']
    if '__holder_battery__' in sys.argv[-1]:
        changed = (folder/'state-change').exists()
        plug = 0 if mode=='unplug' and changed else 1
        name = 'SCBScreenLock13' if mode=='lock' and changed else 'browser0'
        awake = 101 if mode=='replug' and changed else 100
        print(f'__holder_battery__\npluggedType: {plug}\n__holder_power__\nCurrent State: AWAKE\nState: AWAKE   Reason: PLUG_CHANGE   Time: {awake}\nScreenOffTime: Timeout=-1ms\nLast Refresh: 10\nLast Screen Off: 20\n__holder_windows__\nFocus window: 99\n{name} 0 234 99 1 102 0 10 0 [ 0 0 20 20 ]')
        return
    if mode=='sparse':
        print(f'{time.time()-42:.3f} 1842 3118 I C02900/powermgr/PowerLock: old',flush=True)
        time.sleep(17.8)
    last=0
    marked=False
    while True:
        now=time.time()
        if not marked and (folder/'marker').exists():
            tag={'vision':'A00000/com.huawei.hmsapp.hiai.vision/LOGLIMIT','vision-domain':'A00000/com.huawei.hmsapp.hiai.vision/LOGLIMIT','critical':'C02902/powermgr/LOGLIMIT',
                 'mixed':'C02902/powermgr/LOGLIMIT','unknown':'A00000/LOGLIMIT'}[mode]
            reason = 'LOGS OVER PROC QUOTA, 7 DROPPED, from time: 1 to time: 2' if mode=='vision' else 'dropped 7 logs'
            emit(tag,reason); marked=True
            if mode=='mixed':
                emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1')
        if (folder/'click').exists() and not sent:
            if mode=='missing-press':
                emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1')
                time.sleep(15)
            if mode=='buffered-click':
                time.sleep(.035)
                first = time.time()
                emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1',first)
                emit('C02900/powermgr/PowerLock','heartbeat',first+.001)
                time.sleep(.22)
                for pressed,phase,action,serial,stamp in [(1,'D',2,1,first-.014),(0,'U',4,2,first+.081)]:
                    emit('C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1, 2',stamp)
                    emit('C02805/multimodalinput/InputKeyFlow',f'[P:{phase}:{serial}|1]SendMsg:99, pointerAc:{action}, PI:10000',stamp+.005)
                sent=True
                continue
            for pressed,phase,code,serial in [(1,'D',2,1),(0,'U',4,2)]:
                emit('C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1, 2')
                emit('C02805/multimodalinput/InputKeyFlow',f'[P:{phase}:{serial}|1]SendMsg:99, pointerAc:{code}, PI:10000')
                if pressed:
                    emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'); first=time.time(); time.sleep(.05)
            sent=True
        if sent and not delayed and now>=first+1:
            emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1',first+1 if mode=='buffered-click' else None); delayed=True
        if (folder/'foreign').exists():
            emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'); return
        if (folder/'loss').exists(): return
        if (folder/'future').exists():
            print(f'{now+5:.3f} 1842 3118 I C02900/powermgr/PowerLock: future',flush=True); return
        if mode!='sparse' or now-last>=1.8:
            emit('C02900/powermgr/PowerLock','heartbeat'); last=now
        time.sleep(.001)


def child():
    from input_guard import guarded_input,request
    folder=Path(os.environ['TEST_DIR'])
    try:
        mode=os.environ['MODE']
        if mode in ('critical','mixed','unknown','vision','vision-domain'):
            (folder/'marker').touch()
        if mode in ('critical','mixed','unknown','vision-domain'):
            time.sleep(15)
        elif mode in ('lock','unplug','replug'):
            (folder/'state-change').touch(); time.sleep(15)
        elif mode in ('foreign','loss','future'):
            (folder/mode).touch(); time.sleep(15)
        else:
            if mode=='sparse': time.sleep(1.25)
            def dispatch():
                (folder/'click').touch(); time.sleep(.16)
            refresh=iter((100,500,1500))
            def power():
                return f'Last Refresh: {next(refresh)}'+chr(10)+'Last Screen Off: 20'
            guarded_input(dispatch,'mock',['uitest','uiInput','click','1','2'],target='99',power=power)
            (folder/'ready').touch()
    finally:
        status=request('restore-status',device='mock'); (folder/'recovered').write_text(json.dumps(status))


class SupervisorTests(unittest.TestCase):
    def exercise(self,mode):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp); hdc=folder/'hdc'
            hdc.write_text(chr(10).join(['#!'+sys.executable,'import runpy',
                           'runpy.run_path('+repr(str(Path(__file__).resolve()))+',run_name="fake_hdc")']))
            hdc.chmod(0o700)
            env = dict(os.environ, TEST_DIR=tmp, MODE=mode)
            if mode in ('lock','unplug','replug','gated'):
                env['OH_LADYBIRD_HOLDER_GATE'] = tmp
                fields = dict(battery='',power='State: AWAKE   Reason: PLUG_CHANGE   Time: 100',windows='',display='',routes='')
                (folder/'hidumper.txt').write_text(''.join('__holder_'+key+'__\n'+value+'\n' for key,value in fields.items()))
                (folder/'admitted.json').write_text(json.dumps(dict(start=dict(device='mock',times=['10','20']))))
            result=subprocess.run([sys.executable,HERE/'run-input-guard.py','--hdc',hdc,'--device','mock','--output',folder/'log','--',sys.executable,__file__,'child'],env=env,capture_output=True,text=True,timeout=40)
            success = mode in ('ok','sparse','vision','buffered-click','gated')
            if mode in ('lock','unplug','replug','gated'):
                self.assertEqual((folder/'stopped.json').is_file(),not success)
            self.assertEqual(result.returncode==0,success,result.stderr)
            database = (folder/'log-host-input/ledger.sqlite').as_uri()+'?mode=ro'
            with sqlite3.connect(database,uri=True) as db:
                raw, = db.execute("SELECT evidence FROM events WHERE kind='dispatch' ORDER BY seq LIMIT 1").fetchone()
                self.assertEqual(json.loads(raw)['argv'],[str(hdc),'-t','mock','shell','date','+%s.%N'])
            events=[json.loads(line) for line in (folder/'log/events.jsonl').read_text().splitlines()]
            reasons=[row['reason'] for row in events if row['kind']=='aborted']
            if success:
                self.assertEqual(reasons,[])
            else:
                self.assertEqual(len(reasons),1)
                self.assertIn({'replug':'AWAKE 的原因','lock':'锁屏','unplug':'未接 AC','zero':'毫秒精度','foreign':'USER_ACTIVITY','loss':'已断流','future':'日志时间超前',
                               'critical':'关键来源','mixed':'USER_ACTIVITY','unknown':'无法归属','vision-domain':'无法归属',
                               'missing-press':'等待按下或目标投递超时'}[mode],reasons[0])
                self.assertIn(reasons[0],result.stderr)
            self.assertEqual((folder/'ready').exists(),success)
            if mode=='missing-press':
                first, = [row for row in events if row['kind']=='system']
                aborted, = [row for row in events if row['kind']=='aborted']
                self.assertGreaterEqual(aborted['hostNs']-first['hostNs'],500_000_000)
                self.assertLess(aborted['hostNs']-first['hostNs'],3_000_000_000)
            if mode in ('vision','critical','mixed','unknown','vision-domain'):
                marker, = [row for row in events if row['kind']=='log-loss']
                self.assertIn('/LOGLIMIT: ',marker['line'])
                self.assertIn('7',marker['line'].split('/LOGLIMIT: ')[1])
            if mode=='zero':
                self.assertFalse((folder/'recovered').exists())
                self.assertEqual(sum(row['kind']=='clock-sample' for row in events),3)
            else:
                status=json.loads((folder/'recovered').read_text())
                self.assertEqual(status,dict(ok=True,aborted=not success,reason=None if success else reasons[0]))
    def test_gated_registered_click(self): self.exercise('gated')
    def test_live_replug(self): self.exercise('replug')
    def test_live_unplug(self): self.exercise('unplug')
    def test_live_screen_lock(self): self.exercise('lock')
    def test_registered_click(self): self.exercise('ok')
    def test_device_evidence_buffered_after_first_publication(self): self.exercise('buffered-click')
    def test_missing_press_times_out_even_if_log_is_silent(self): self.exercise('missing-press')
    def test_unknown_activity_restores(self): self.exercise('foreign')
    def test_vision_limit_preserves_input_matching(self): self.exercise('vision')
    def test_critical_limit(self): self.exercise('critical')
    def test_critical_limit_and_unregistered_input(self): self.exercise('mixed')
    def test_unknown_limit(self): self.exercise('unknown')
    def test_vision_without_proc_quota_is_unknown(self): self.exercise('vision-domain')
    def test_lost_stream_restores(self): self.exercise('loss')
    def test_sparse_stream(self): self.exercise('sparse')
    def test_future_timestamp(self): self.exercise('future')
    def test_zero_milliseconds(self): self.exercise('zero')


if __name__=='fake_hdc': fake()
elif __name__=='__main__':
    if sys.argv[1:]==['child']: child()
    else: unittest.main()
