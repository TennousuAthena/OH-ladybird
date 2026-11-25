"""Host Chromium exercises the staged upstream suite and a rejected launcher click."""
import json
import runpy
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen

from websockets.sync.client import connect

from mirror_project import ProjectHandler, write
from warm_speedometer import collect


scripts = Path(__file__).resolve().parent
final = runpy.run_path(str(scripts/'final-performance.py'))
source = scripts.parent/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org'
suite = 'Speedometer3.1'
final['quiet']['preflight'](source, [suite])
audited = '--audited-no-audio' in sys.argv

with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
    root = Path(tmp)
    pages = root/'pages'
    pages.mkdir()
    args = SimpleNamespace(device='host', pages=pages, results=root/'results', warm_project=root, suite=suite)
    if audited:
        import renderer_guard as renderer
        from audited_speedometer import GuardedResources, freeze
        source = freeze(source, root)
        archived = scripts.parent/'build/acceptance-24-holder'
        multi = archived/'resume33/batch-end-33'
        music = archived/'resume35/audio37-1795617701'
        files = {renderer.ROUTES:multi/'returned-routes.txt', renderer.VOLUME:multi/'returned-volume.txt',
                 renderer.STREAMS:multi/'returned-streams.txt', renderer.DISTRIBUTED:music/'AudioDistributed-full.txt',
                 renderer.PROCESSES:music/'processes.txt', 'cat /proc/29893/status':music/'pid-29893-status.txt',
                 'cat /proc/29893/cmdline':music/'pid-29893-cmdline.bin'}
    server = ThreadingHTTPServer(('127.0.0.1',0),ProjectHandler)
    server.token, server.root, server.tabs = 'a'*32,root,{}
    broker = cleanup.enter_context(final['serving'](server))
    port = cleanup.enter_context(final['serving'](final['server'](pages,args.results,benchmark=True)))
    urls = {browser:f'http://127.0.0.1:{broker}/{server.token}/{browser}' for browser in ('ladybird','system')}
    write(root/'session.json',dict(device='host',projectUrls=urls))
    baseline = 'browser0 0 123 605 1 [0 0 800 600]'
    (root/'before-system-windows.txt').write_text(baseline)
    for browser in ('ladybird','system'):
        profile = root/browser
        parked = urls[browser]
        process = subprocess.Popen(['/Applications/Chromium.app/Contents/MacOS/Chromium','--headless',
            '--disable-background-networking','--no-first-run','--use-mock-keychain','--remote-debugging-port=0',
            '--user-data-dir='+str(profile),'--user-agent='+('Ladybird/host' if browser=='ladybird' else 'HuaweiBrowser/host'), parked],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                if (root/(browser+'.json')).is_file(): break
                time.sleep(.1)
            debug = (profile/'DevToolsActivePort').read_text().splitlines()[0]
            targets = json.load(urlopen(f'http://127.0.0.1:{debug}/json/list'))
            target, = [item for item in targets if item['url']==parked]
            with connect(target['webSocketDebuggerUrl'], proxy=None) as ws:
                def call(method, **params):
                    ws.send(json.dumps(dict(id=1,method=method,params=params)))
                    while True:
                        response=json.loads(ws.recv(timeout=10))
                        if response.get('id')==1:
                            return response['result']
                def capture(*unused):
                    expression = "document.querySelector('button')?.innerText || ''"
                    label = call('Runtime.evaluate',expression=expression)['result']['value']
                    return [dict(text=label,bounds=[105,105,260,145])]
                def shell(*cmd):
                    if cmd==('pidof','fixture'): return '123'
                    if cmd==('hidumper','-s','WindowManagerService','-a','-a'):
                        return baseline+chr(10)+'browser7 0 123 658 1 [0 0 800 600]'+chr(10)+'Focus window: 658'
                    assert cmd[:3]==('uitest','uiInput','click'),cmd
                    if reject_input and not audited: raise InterruptedError('fixture guard rejected click')
                    for event in ('mousePressed','mouseReleased'):
                        call('Input.dispatchMouseEvent',type=event,x=cmd[3],y=cmd[4],button='left',clickCount=1)
                for reject_input in (True,False):
                    page = subprocess.check_output([sys.executable,scripts/'prepare-browserbench-run.py','--source',source,
                        '--suite',suite,'--directory',pages],text=True).strip()
                    rid=page.split('/')[1]
                    url=f'http://127.0.0.1:{port}/{rid}/benchmark-launcher.html?suite={suite}'
                    row=dict(pair=1,browser=browser,suite=suite,runId=rid)
                    dest=root/rid
                    dest.mkdir()
                    trip = False
                    def transport(argv, **kwargs):
                        assert argv[:4] == ['fixture-hdc','-t','host','shell']
                        if argv[-1] == renderer.TIMED_RENDERERS:
                            sample = archived/'resume40/ordered-preflight/before/sample.bin'
                            _, playback, policy, status, cmdline, _ = sample.read_bytes().split(renderer.MARKER)
                            if trip:
                                playback = playback.replace(b'STOPPED/PAUSED',b'RUNNING')
                            def stamp():
                                seconds, nanos = divmod(time.time_ns(), 1_000_000_000)
                                return f'{seconds}.{nanos:09d}'.encode()
                            raw = renderer.MARKER.join([stamp(),playback,policy,status,cmdline,stamp()])
                        else:
                            raw = files[argv[-1]].read_bytes()
                        return SimpleNamespace(stdout=raw)
                    try:
                        with ExitStack() as arm:
                            running = None
                            if audited:
                                arm.enter_context(patch.object(renderer.subprocess,'run',side_effect=transport))
                                monitor = arm.enter_context(renderer.renderer_guard(device='host',hdc='fixture-hdc',directory=dest/'renderer-guard',
                                    mode='audited-zero-hit',workload=suite,audit=root/'source-audit.json'))
                                def checkpoint():
                                    global trip
                                    if reject_input and (pages/rid/'start-state.json').is_file():
                                        current = call('Runtime.evaluate',expression='location.pathname')['result']['value']
                                        if current.endswith('/Speedometer3.1/index.html'):
                                            trip = True
                                    monitor.checkpoint()
                                running = GuardedResources(source, checkpoint)
                            collect(args,browser,'fixture','ability',rid,url,row,dest,shell,capture,
                                    lambda *args,**kwargs:dict(lastRefresh=1),{}, audio_guard=running)
                    except (InterruptedError, RuntimeError, ValueError):
                        assert reject_input
                        if audited: assert trip and not json.loads((dest/'renderer-guard/summary.json').read_text())['ok']
                    assert row['projectReturned'] and row['projectWindow']=='658'
                    assert json.loads((pages/rid/'start-state.json').read_text())['ready'] is (audited or not reject_input)
                    assert (args.results/(rid+'.json')).exists() is (not reject_input)
                    if not reject_input:
                        if audited:
                            final['verify_speedometer_guard'](dest/'renderer-guard',root/'source-audit.json','host')
                        write(dest/'summary.json',[row])
                        assert final['quiet']['validate'](dest,args.results,suite,1,browser)==1
                    print(browser, 'rejected and returned' if reject_input else 'full suite and returned', flush=True)
        finally:
            process.terminate()
            process.wait(timeout=15)
