"""Exercise top-level navigation, run identity and park/return using host Chromium only."""
import json
import runpy
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack
from functools import partial
from http.server import HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mirror_project import ProjectHandler, project_arm, write


assets = runpy.run_path(str(Path(__file__).resolve().parents[1]/'benchmarks/offline-navigation/serve.py'))
with tempfile.TemporaryDirectory() as temp, ExitStack() as cleanup:
    root = Path(temp)
    def serve(handler):
        server = cleanup.enter_context(HTTPServer(('127.0.0.1',0),handler))
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        cleanup.callback(thread.join)
        cleanup.callback(server.shutdown)
        return server
    project = serve(ProjectHandler)
    media = runpy.run_path(str(Path(__file__).parent/'media-measure/serve.py'))
    page_root = Path(__file__).resolve().parents[1]/'probes/browser'
    scroll_server = serve(partial(media['MediaHandler'], directory=page_root, results_dir=root))
    project.token, project.root, project.tabs = uuid.uuid4().hex, root, {}
    mirror = serve(assets['Handler'])
    mirror.assets, mirror.results = assets['load_assets'](),root
    mirror.origin = f'http://127.0.0.1:{mirror.server_port}'
    write(root/'session.json',dict(device='host'))
    collector = runpy.run_path(str(Path(__file__).with_name('collect-paired-navigation.py')))
    def cold_command(timeline, command, **kwargs):
        words = tuple(command[3:])
        if words == ('shell','param','get','const.product.model'):
            reply = 'fixture'
        elif words == ('shell','pidof com.huawei.hmos.browser'):
            reply = '123'
        elif words in [('fport','ls'), ('shell','date +%s%3N'), ('rport','tcp:8002','tcp:8002'),
                        ('fport','rm','tcp:8002','tcp:8002')]:
            reply = ''
        else:
            raise AssertionError(words)
        return SimpleNamespace(stdout=reply, stderr='')
    with patch.object(collector['Timeline'], 'run', cold_command), patch.dict(collector['main'].__globals__,
            read_conditions=lambda *args, **kwargs: dict(lastRefresh=1)):
        try:
            collector['main'](['--device','host','--port','8001','--mirror-port','8002','--suite','mirror',
                '--mirror','go','--browser','system','--results',str(root),'--ocr','unused',
                '--output-dir',str(root/'cold')], manage_port=False)
        except RuntimeError as error:
            assert '系统浏览器正在运行' in str(error), error
        else:
            raise AssertionError('已有进程时进入了冷测')
    for browser in ('ladybird','system'):
        bundle = 'fixture.'+browser
        def shell(*cmd):
            if cmd==('pidof',bundle): return '123'
            assert cmd==('hidumper','-s','WindowManagerService','-a','-a'),cmd
            return 'browser0 0 123 700 1 [0 0 800 600]\nbrowser1 0 123 701 1 [0 0 800 600]\nFocus window: 701'
        process = subprocess.Popen(['/Applications/Chromium.app/Contents/MacOS/Chromium','--headless',
            '--disable-background-networking','--no-first-run','--use-mock-keychain','--user-data-dir='+str(root/browser),
            f'http://127.0.0.1:{project.server_port}/{project.token}/{browser}'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for pair,page in enumerate(('go','lua','python'),1):
                rid = uuid.uuid4().hex
                url = f'{mirror.origin}/{page}.html?run={rid}&pair={pair}&browser={browser}&warm=1'
                row = {}
                with project_arm(root,'host',shell,bundle,'ability',browser,url,rid,row,root):
                    path = root/f'{page}-{pair}-{browser}.json'
                    for _ in range(100):
                        if path.exists(): break
                        time.sleep(.1)
                    receipt = json.loads(path.read_bytes())
                    assert receipt['runId']==rid and receipt['valid'] and receipt['api']=='L2'
                assert row['projectReturned'] and row['originalWindows']==['700','701']
            rid = uuid.uuid4().hex
            url = f'http://127.0.0.1:{scroll_server.server_port}/navigation-comparison.html?run={rid}&warm=1'
            before = 'browser0 0 123 700 1 [0 0 800 600]'
            row = {}
            with project_arm(root,'host',shell,bundle,'ability',browser,url,rid,row,root,protected_windows=before):
                time.sleep(.7)
            assert row['projectReturned'] and row['projectWindow'] == '701'
            try:
                with project_arm(root,'host',shell,bundle,'ability',browser,url,rid,{},root,protected_windows=before.replace('700','701')):
                    raise AssertionError('向受保护窗口投递')
            except RuntimeError as error:
                assert '唯一新增' in str(error)
        finally:
            process.terminate()
            process.wait(timeout=15)
print('两侧各三次顶层导航及同一项目标签交还通过')
