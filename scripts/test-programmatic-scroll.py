"""Host-only tests for the page receipt and OS fence metric."""
import copy
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
from urllib.request import urlopen
import uuid

from websockets.sync.client import connect

collector = runpy.run_path(str(Path(__file__).with_name('measure-programmatic-scroll.py')))


class ProgrammaticScrollTest(unittest.TestCase):
    def test_presented_metric(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root/'trace.txt'
            events = []
            def emit(thread, stamp, mark):
                events.append(f'{thread} (1) [0] .... {stamp:.6f}: tracing_mark_write: {mark}')
            emit('system', 9, 'trace-start')
            for sequence in range(12):
                stamp = 10.01 + sequence*.02
                emit('app',stamp,f'surfaceHandler(id: 7) AcquireBuffer success acquireTimeStamp = {sequence}, seq = {sequence}')
                emit('CompThread_0-1',stamp,f'H:CommitLayers rate:60,now:{sequence},vsyncId:{sequence}')
                emit('CompThread_0-1',stamp,f'H:PresentFence_0 {sequence}|')
                emit('CompThread_0-1',stamp,f'H:RecordPresentFd vsyncId:{sequence},')
                emit('PresentFence_0-2',stamp,f'H:Waiting for PresentFence_0 {sequence}|')
                emit('PresentFence_0-2',stamp+.001,'E|')
            emit('system',12,'trace_event_clock_sync: realtime_ts=12000')
            trace.write_text(chr(10).join(events))
            receipt = dict(runId='host', trusted=True, fixture='scroll-frames-v1', samples=180,
                begin=dict(wallMs=10000,monotonicMs=200,frame=30,y=480),
                end=dict(wallMs=10300,monotonicMs=500,frame=210,y=3360),rafP95Ms=987)
            for browser, (*_,ua) in collector['BROWSERS'].items():
                receipt['userAgent']=ua
                result=collector['presented'](receipt,'host',browser,trace,7,root)
                self.assertAlmostEqual(result['intervalFps'],40)
                self.assertAlmostEqual(result['p95Ms'],20)
                with self.assertRaises(ValueError):
                    collector['presented'](receipt,'host',browser,trace,8,root)
                with self.assertRaises(ValueError):
                    collector['presented'](dict(receipt,trusted=False),'host',browser,trace,7,root)
            bad = copy.deepcopy(receipt)
            bad['end']['wallMs'] += 50
            with self.assertRaises(ValueError):
                collector['presented'](bad,'host',browser,trace,7,root)

    def test_chromium_single_click(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = root/'pages'
            pages.mkdir()
            shutil.copyfile(collector['fixture'],pages/'scroll-comparison.html')
            results = root/'results'
            p = collector['performance']
            with p['serving'](p['server'](pages,results)) as port:
                rid=uuid.uuid4().hex
                url=f'http://127.0.0.1:{port}/scroll-comparison.html?run={rid}'
                profile=root/'profile'
                command=['/Applications/Chromium.app/Contents/MacOS/Chromium','--headless',
                    '--disable-background-networking','--use-mock-keychain','--no-first-run',
                    '--user-data-dir='+str(profile),'--remote-debugging-port=0',url]
                child=subprocess.Popen(command,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                try:
                    for _ in range(100):
                        if (profile/'DevToolsActivePort').exists(): break
                        time.sleep(.1)
                    devport=(profile/'DevToolsActivePort').read_text().splitlines()[0]
                    tabs=json.load(urlopen(f'http://127.0.0.1:{devport}/json',timeout=5))
                    tab,=[t for t in tabs if t['url']==url]
                    with connect(tab['webSocketDebuggerUrl']) as ws:
                        serial=0
                        def call(method, **params):
                            nonlocal serial
                            serial+=1
                            ws.send(json.dumps(dict(id=serial,method=method,params=params)))
                            while True:
                                reply=json.loads(ws.recv(timeout=5))
                                if reply.get('id')==serial:
                                    self.assertNotIn('error',reply)
                                    return reply['result']
                        for _ in range(50):
                            try:
                                ready=call('Runtime.evaluate',expression="document.querySelectorAll('article').length")
                            except AssertionError:
                                time.sleep(.1)
                                continue
                            if ready['result'].get('value')==300: break
                            time.sleep(.1)
                        self.assertEqual(ready['result'].get('value'),300)
                        call('Runtime.evaluate',expression="document.querySelector('button').click()")
                        state=call('Runtime.evaluate',expression="document.querySelector('button').disabled")
                        self.assertFalse(state['result']['value'])
                        for event in ('mousePressed','mouseReleased'):
                            call('Input.dispatchMouseEvent',type=event,x=35,y=15,button='left',clickCount=1)
                        for _ in range(160):
                            if (results/(rid+'.json')).exists(): break
                            time.sleep(.1)
                        rec=p['read'](results/(rid+'.json'))
                        self.assertTrue(rec['trusted'])
                        self.assertEqual((rec['runId'],rec['samples'],rec['begin']['y'],rec['end']['y']), (rid,180,480,3360))
                finally:
                    (results/('return-'+rid)).touch()
                    child.terminate()
                    child.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
