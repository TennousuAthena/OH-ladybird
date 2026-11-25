"""Exercise the real supervisor and socket client with a host-only fake hdc."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent


def emit(tag, message):
    print(f'{time.time():.3f} 1842 5953 I {tag}: {message}',flush=True)


def fake():
    if 'date' in sys.argv:
        print(time.time_ns()//1000000); return
    folder=Path(os.environ['TEST_DIR']); sent=False; delayed=False
    while True:
        now=time.time()
        if (folder/'click').exists() and not sent:
            for pressed,phase,code,serial in [(1,'D',2,1),(0,'U',4,2)]:
                emit('C03100/uitest/UiTestKit_Server',f'Add touchItem, finger:0, pressed:{pressed}, location:1, 2')
                emit('C02805/multimodalinput/InputKeyFlow',f'[P:{phase}:{serial}|1]SendMsg:99, pointerAc:{code}, PI:10000')
                if pressed:
                    emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'); first=time.time(); time.sleep(.05)
            sent=True
        if sent and not delayed and now>=first+1:
            emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'); delayed=True
        if (folder/'foreign').exists():
            emit('C02902/powermgr/PowerSvc','PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1'); return
        if (folder/'loss').exists(): return
        emit('C02900/powermgr/PowerLock','heartbeat'); time.sleep(.001)


def child():
    from input_guard import guarded_input,request
    folder=Path(os.environ['TEST_DIR'])
    try:
        mode=os.environ['MODE']
        if mode in ('foreign','loss'):
            (folder/mode).touch(); time.sleep(15)
        else:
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
            folder=Path(tmp); hdc=folder/'hdc'; hdc.write_text('#!'+sys.executable+'\nimport sys,time\nif "date" in sys.argv: print(time.time_ns()//1000000); sys.exit(0)\nimport runpy\nrunpy.run_path('+repr(str(Path(__file__).resolve()))+',run_name="fake_hdc")'); hdc.chmod(0o700)
            result=subprocess.run([sys.executable,HERE/'run-input-guard.py','--hdc',hdc,'--device','mock','--output',folder/'log','--',sys.executable,__file__,'child'],env=dict(os.environ,TEST_DIR=tmp,MODE=mode),capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode==0,mode=='ok',result.stderr)
            self.assertEqual((folder/'ready').exists(),mode=='ok'); self.assertEqual(json.loads((folder/'recovered').read_text())['aborted'],mode!='ok')
    def test_registered_click(self): self.exercise('ok')
    def test_unknown_activity_restores(self): self.exercise('foreign')
    def test_lost_stream_restores(self): self.exercise('loss')


if __name__=='fake_hdc': fake()
elif __name__=='__main__':
    if sys.argv[1:]==['child']: child()
    else: unittest.main()
