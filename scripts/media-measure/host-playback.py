#!/usr/bin/env python3
import argparse
import json
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from websockets.sync.client import connect
from serve import prepare_pages, server
from volume import write_record


def wait_for(path, error_path, timeout):
    deadline = time.monotonic() + timeout
    while not path.exists():
        if error_path.exists():
            raise RuntimeError(error_path.read_text())
        if time.monotonic() > deadline:
            raise TimeoutError(str(path))
        time.sleep(.1)
    return path.read_text()


def playback(args, url, codec, results, profile):
    keys = {key: uuid.uuid4().hex for key in ('run','ready','seek','start')}
    page = url + '/media.html?' + urlencode(dict(**keys, src=url+'/'+codec+'.mp4'))
    def record(key):
        value = json.loads(wait_for(results / (keys[key]+'.json'), results / (keys['run']+'.json'), 20))
        if value.get('runId') != keys[key] or value.get('url') != page:
            raise ValueError('播放回执与本轮页面不符')
        return value
    proc = subprocess.Popen([args.chromium, '--headless', '--mute-audio', '--no-first-run', '--disable-extensions',
                             '--user-data-dir='+str(profile), '--remote-debugging-port=0', 'about:blank'],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port = wait_for(profile / 'DevToolsActivePort', profile / 'unused', 10).splitlines()[0]
        with urlopen('http://127.0.0.1:'+port+'/json/list', timeout=3) as reply:
            tab = next(item for item in json.load(reply) if item['type'] == 'page')
        with connect(tab['webSocketDebuggerUrl']) as socket:
            serial = 0
            def call(method, **params):
                nonlocal serial
                serial += 1
                socket.send(json.dumps(dict(id=serial, method=method, params=params)))
                while True:
                    msg = json.loads(socket.recv(timeout=10))
                    if msg.get('id') == serial:
                        if 'error' in msg:
                            raise RuntimeError(msg['error'])
                        return msg['result']
            call('Page.navigate', url=page)
            record('ready')
            call('Input.dispatchMouseEvent', type='mousePressed', x=160, y=120, button='left', clickCount=1)
            call('Input.dispatchMouseEvent', type='mouseReleased', x=160, y=120, button='left', clickCount=1)
            record('start')
            seek = record('seek')
            other = call('Target.createTarget', url='about:blank')['targetId']
            call('Target.activateTarget', targetId=other)
            time.sleep(1)
            call('Target.activateTarget', targetId=tab['id'])
            data = record('run')
            if (seek['total'], seek['dropped']) != (data['total'], data['dropped']) or data['source'] != url+'/'+codec+'.mp4' or data['muted'] or data['volume'] <= 0:
                raise ValueError('稳态帧数、媒体来源或音轨音量回执不符')
            if abs(seek['landed']-16) > .5 or data['end'] <= data['resumedAt'] or data['total'] <= 0 or not 0 <= data['dropped'] <= data['total'] or [item['state'] for item in data['visibility']][-2:] != ['hidden','visible']:
                raise ValueError(data)
            return data
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='本机独立 Chromium 配置目录验证真实有声轨网页，主机输出静音')
    parser.add_argument('--chromium', default='/Applications/Chromium.app/Contents/MacOS/Chromium')
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    results = args.output / 'results'
    summary = {}
    with server(prepare_pages(args.output, args.samples), results) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            for codec in ('h264','hevc','av1'):
                with tempfile.TemporaryDirectory() as temp:
                    try:
                        summary[codec] = playback(args, f'http://127.0.0.1:{http.server_port}', codec, results, Path(temp))
                    except Exception as error:
                        summary[codec] = dict(error=str(error))
                    write_record(args.output / 'summary.json', summary)
        finally:
            http.shutdown()
    raise SystemExit(int(any('error' in data for data in summary.values())))
