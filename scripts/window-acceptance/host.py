import json
import subprocess
import time
from urllib.request import urlopen


def run(args, url, port, temp, report, receipt, stop):
    from websockets.sync.client import connect
    profile = temp / 'profile'
    proc = subprocess.Popen([args.host, '--headless', '--mute-audio', '--disable-background-networking',
                             '--no-first-run', '--no-default-browser-check', '--no-proxy-server', '--disable-extensions',
                             '--use-mock-keychain',
                             '--user-data-dir=' + str(profile), '--remote-debugging-port=0', 'about:blank'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        active = profile / 'DevToolsActivePort'
        deadline = time.monotonic() + 10
        while not active.exists():
            if proc.poll() is not None or time.monotonic() > deadline:
                raise RuntimeError('隔离浏览器未启动')
            time.sleep(.1)
        origin = 'http://127.0.0.1:' + active.read_text().splitlines()[0]
        with urlopen(origin + '/json/list', timeout=4) as response:
            tab = next(item for item in json.load(response) if item['type'] == 'page')
        with connect(tab['webSocketDebuggerUrl']) as socket:
            number = 0

            def call(method, **params):
                nonlocal number
                number += 1
                socket.send(json.dumps(dict(id=number, method=method, params=params)))
                while True:
                    try:
                        data = json.loads(socket.recv(timeout=10))
                    except TimeoutError as error:
                        raise RuntimeError(method + ' 超时') from error
                    if data.get('id') == number:
                        if 'error' in data:
                            raise RuntimeError(data['error'])
                        return data['result']

            call('Browser.setPermission', permission={'name':'microphone'}, setting='denied', origin=f'http://127.0.0.1:{port}')
            call('Page.navigate', url=url)
            receipt('ready')
            for kind in ['mousePressed', 'mouseReleased']:
                call('Input.dispatchMouseEvent', type=kind, x=200, y=150, button='left', clickCount=1)
            receipt('playing')
            other = call('Target.createTarget', url='about:blank')['targetId']
            call('Target.activateTarget', targetId=other)
            time.sleep(.5)
            call('Target.activateTarget', targetId=tab['id'])
            receipt('returned')
            stop()
            receipt('paused')
    finally:
        proc.terminate()
        proc.wait(timeout=10)
