"""Host-only tests for the page receipt and OS fence metric."""
import copy
from contextlib import contextmanager
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.request import urlopen
import uuid

from websockets.sync.client import connect

collector = runpy.run_path(str(Path(__file__).with_name('measure-programmatic-scroll.py')))


class ProgrammaticScrollTest(unittest.TestCase):
    def test_audio_failure_releases_page_and_modified_page_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = root/'pages'
            pages.mkdir()
            page = pages/collector['fixture'].name
            shutil.copyfile(collector['fixture'],page)
            http = collector['scroll_server'](pages,root/'results')
            rid = uuid.uuid4().hex
            checkpoint = Mock()
            http.active = (rid,checkpoint,root)
            with collector['performance']['serving'](http) as port:
                page.write_bytes(b'<audio>')
                with urlopen(f'http://127.0.0.1:{port}/{page.name}?run={rid}',timeout=3) as response:
                    self.assertEqual(response.read(),collector['fixture'].read_bytes())
                checkpoint.side_effect = RuntimeError('route changed')
                with urlopen(f'http://127.0.0.1:{port}/scroll-return/{rid}',timeout=3) as response:
                    self.assertEqual(response.status,204)
                self.assertEqual(json.loads((root/'audio-abort.json').read_bytes())['reason'],'route changed')
            with self.assertRaises(ValueError):
                collector['scroll_server'](pages,root/'invalid-results')

    def test_failed_post_guard_never_commits_arm(self):
        @contextmanager
        def failing_guard(**kwargs):
            yield Mock()
            raise ValueError('post route changed')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = collector['capture']
            http = SimpleNamespace(server_port=1)
            with patch.dict(capture.__globals__,renderer_guard=failing_guard,measure_arm=Mock(return_value={})):
                with self.assertRaisesRegex(ValueError,'post route changed'):
                    capture(SimpleNamespace(device='host',hdc='unused',renderer_mode='strict'),'ladybird',root/'arm',{},root,http)
            self.assertIsNone(http.active)
            self.assertFalse((root/'arm/arm.json').exists())

    def test_zero_hit_arm_acceptance(self):
        capture = collector['capture']
        config = SimpleNamespace(device='host',hdc='unused',renderer_mode='audited-zero-hit')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pages = root/'pages'
            pages.mkdir()
            shutil.copyfile(collector['fixture'],pages/collector['fixture'].name)
            http = collector['scroll_server'](pages,root/'results')
            self.addCleanup(http.server_close)
            audit = root/'static-audit.json'
            guard_dir = root/'arm/renderer-guard'
            summary = {'ok':True,'mode':'audited-zero-hit','workload':'fps','maxIntervalNs':1_000_000_000,
                       'auditSha256':collector['performance']['digest'](audit),'routes.txt':False,'volume.txt':True}
            @contextmanager
            def fake_guard(**kwargs):
                self.assertEqual(kwargs,dict(device='host',hdc='unused',directory=guard_dir,mode='audited-zero-hit',workload='fps',audit=audit))
                for index,phase in enumerate(('before','during-00001','during-00002','after')):
                    target = guard_dir/phase
                    target.mkdir(parents=True)
                    start = index*900_000_000
                    sample = dict(ok=True,phase=phase)
                    for clock in ('host','device'):
                        sample.update({clock+'StartNs':start,clock+'EndNs':start+100_000_000,
                                       clock+'IntervalNs':1_000_000_000 if index else 100_000_000})
                    (target/'receipt.json').write_text(json.dumps(sample))
                    (target/'routes.txt').write_text('A2DP' if phase=='before' else 'SPEAKER')
                    (target/'volume.txt').write_text('unchanged')
                yield Mock()
                (guard_dir/'source-audit.json').write_bytes(audit.read_bytes())
                (guard_dir/'summary.json').write_text(json.dumps(summary))
            def measure(args,browser,directory,baseline,results,port,rid,checkpoint):
                checkpoint()
                (directory/'served-page.json').write_text(json.dumps(dict(runId=rid,sha256=collector['PAGE_SHA256'])))
                return dict(runId=rid)
            with patch.dict(capture.__globals__,renderer_guard=fake_guard,measure_arm=measure):
                row = capture(config,'system',root/'arm',{},root/'results',http)
            self.assertEqual(row['maxRendererIntervalNs'],1_000_000_000)
            verify = lambda: collector['verify_zero_hit_arm'](root/'arm',row['runId'],audit)
            for changed in [dict(maxIntervalNs=1_000_000_001),dict(maxIntervalNs=500_000_000),dict(mode='strict'),dict(workload='JetStream2.2'),
                            dict(auditSha256='0'*64),dict(ok=False),{'routes.txt':True}]:
                (guard_dir/'summary.json').write_text(json.dumps(dict(summary,**changed)))
                with self.subTest(changed=changed), self.assertRaises(ValueError): verify()
            (guard_dir/'summary.json').write_text(json.dumps(summary))
            (guard_dir/'during-00001/receipt.json').unlink()
            with self.assertRaises(FileNotFoundError): verify()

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
            http = collector['scroll_server'](pages,results)
            rid=uuid.uuid4().hex
            http.active = (rid,lambda:None,root)
            with p['serving'](http) as port:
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
                        self.assertEqual(p['read'](root/'served-page.json')['sha256'],collector['PAGE_SHA256'])
                        self.assertEqual((rec['runId'],rec['samples'],rec['begin']['y'],rec['end']['y']), (rid,180,480,3360))
                        interrupted = uuid.uuid4().hex
                        checkpoint = Mock()
                        parked_url = 'data:text/html,<title>Project</title>Parked'
                        call('Page.navigate',url=parked_url)
                        http.active = (interrupted,checkpoint,root)
                        interrupted_url = url.replace(rid,interrupted)
                        call('Page.navigate',url=interrupted_url)
                        for _ in range(100):
                            ready = call('Runtime.evaluate',expression="document.querySelector('#start')?.textContent")
                            if interrupted[-8:] in (ready['result'].get('value') or ''): break
                            time.sleep(.05)
                        self.assertIn(interrupted[-8:],ready['result'].get('value') or '')
                        for event in ('mousePressed','mouseReleased'):
                            call('Input.dispatchMouseEvent',type=event,x=35,y=15,button='left',clickCount=1)
                        self.assertTrue(call('Runtime.evaluate',expression="document.querySelector('#start').disabled")['result']['value'])
                        checkpoint.side_effect = RuntimeError('project renderer appeared')
                        for _ in range(100):
                            title = call('Runtime.evaluate',expression='document.title')['result'].get('value')
                            if title == 'Project': break
                            time.sleep(.05)
                        self.assertEqual(title,'Project')
                        self.assertTrue((root/'audio-abort.json').is_file())
                        self.assertFalse((results/(interrupted+'.json')).exists())
                finally:
                    (results/('return-'+rid)).touch()
                    child.terminate()
                    child.wait(timeout=10)


if __name__ == '__main__':
    unittest.main()
