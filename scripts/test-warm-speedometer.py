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
from urllib.request import urlopen

from websockets.sync.client import connect

from mirror_project import ProjectHandler, write
from warm_speedometer import collect


scripts = Path(__file__).resolve().parent
final = runpy.run_path(str(scripts/'final-performance.py'))
source = scripts.parent/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org'
suite = 'Speedometer3.1'
final['quiet']['preflight'](source, [suite])

with tempfile.TemporaryDirectory() as tmp, ExitStack() as cleanup:
    root = Path(tmp)
    pages = root/'pages'
    pages.mkdir()
    args = SimpleNamespace(device='host', pages=pages, results=root/'results', warm_project=root, suite=suite)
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
                    if reject_input: raise InterruptedError('fixture guard rejected click')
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
                    try:
                        collect(args,browser,'fixture','ability',rid,url,row,dest,shell,capture,
                                lambda *args,**kwargs:dict(lastRefresh=1),{})
                    except InterruptedError:
                        assert reject_input
                    assert row['projectReturned'] and row['projectWindow']=='658'
                    assert json.loads((pages/rid/'start-state.json').read_text())['ready'] is (not reject_input)
                    assert (args.results/(rid+'.json')).exists() is (not reject_input)
                    if not reject_input:
                        write(dest/'summary.json',[row])
                        assert final['quiet']['validate'](dest,args.results,suite,1,browser)==1
                    print(browser, 'rejected and returned' if reject_input else 'full suite and returned', flush=True)
        finally:
            process.terminate()
            process.wait(timeout=15)
