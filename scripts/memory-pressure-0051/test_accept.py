#!/usr/bin/env python3
"""Run the page and pixel checks in a private host Chromium, with simulated OS replies."""
import argparse
import base64
from contextlib import contextmanager
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.request import urlopen

import accept


@contextmanager
def chromium(binary, profile):
    from websockets.sync.client import connect
    with subprocess.Popen([binary, '--headless', '--no-first-run', '--use-mock-keychain', '--no-proxy-server',
                           '--disable-background-networking', '--disable-extensions', '--user-data-dir='+str(profile),
                           '--window-size=900,700', '--remote-debugging-port=0','about:blank'],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as proc:
        try:
            active = profile/'DevToolsActivePort'
            for attempt in range(100):
                if active.exists(): break
                if proc.poll() is not None: raise RuntimeError('Chromium startup failed')
                time.sleep(.1)
            origin = 'http://127.0.0.1:'+active.read_text().splitlines()[0]
            with urlopen(origin+'/json/list',timeout=4) as response:
                tab = next(tab for tab in json.load(response) if tab['type']=='page')
            with connect(tab['webSocketDebuggerUrl']) as socket:
                sequence = 0
                def call(method, **params):
                    nonlocal sequence
                    sequence += 1
                    socket.send(json.dumps(dict(id=sequence, method=method, params=params)))
                    while True:
                        data = json.loads(socket.recv(timeout=10))
                        if data.get('id') == sequence:
                            if 'error' in data: raise RuntimeError(data['error'])
                            return data['result']
                yield tab['id'],call
        finally:
            proc.terminate()
            proc.wait(timeout=10)


class SimulatedHdc(accept.Device):
    def command(self,*args,check=True):
        rig = self.rig
        if args[0] == 'fport' and args[1] == 'ls': return 0,''
        if args[0] == 'rport':
            assert not rig['forward'] and args[1] == args[2]
            rig['forward'] = args[1]
        elif args[:2] == ('fport','rm'):
            assert rig['forward'] == args[2] == args[3]
            rig['forward'] = None
        elif args[:2] == ('file','recv'):
            Path(args[3]).write_bytes(base64.b64decode(self.call('Page.captureScreenshot',format='jpeg')['data']))
        elif args[0] == 'shell':
            words = shlex.split(args[1]); prefix = words[:2]
            if words == ['aa','send-memory-level','-h']:
                return 0, ('unknown command' if self.scenario=='unsupported' else 'usage: aa send-memory-level -p pid -l level')
            if prefix == ['aa','send-memory-level']:
                assert words == ['aa','send-memory-level','-p','42','-l','0']
                rig['sent'] += 1
                return 0,'send memory level successfully.'
            if words == ['ps','-A','-o','PID,NAME']: return 0,'42 '+accept.BUNDLE
            if prefix == ['aa','start']:
                if '--ps' in words:
                    self.call('Page.navigate',url=json.loads(words[-1])[0])
                else:
                    self.call('Target.activateTarget',targetId=self.tab)
                    rig['background'] = False
            elif prefix == ['uitest','uiInput']:
                assert words[2:] == ['keyEvent','1']
                other = self.call('Target.createTarget',url='about:blank')['targetId']
                self.call('Target.activateTarget',targetId=other)
                rig['background'] = True
            elif words == ['pidof',accept.BUNDLE]: return 0,'42'
            elif words == ['hidumper','-s','WindowManagerService','-a','-a']:
                owner = 'home 0 99 8' if rig['background'] else 'ladybird 0 42 7'
                return 0, 'Focus window: '+owner.split()[-1]+'\n'+owner+' 1 [ 0 0 900 600 ]'
            elif words == ['hilog','-x','-P','42']:
                record = '11-25 08:00:00.125 42 12 I Qt: Ladybird memory pressure: dispatched cache trim, level 0'
                if rig['sent'] and self.scenario=='pass': return 0,record+'\n'+record.replace('00.125','03.170')
                return 0,record
            elif words[:3] == ['hilog','-x','-T']:
                return 0, '11-25 07:00:00.123 123 222 I MemMgrService: memory level pid=420'
            elif prefix not in (['snapshot_display','-f'], ['rm','-f']): raise AssertionError(words)
        else: raise AssertionError(args)
        return 0,''

    def pss(self, stage):
        count = 1200 if stage=='before' else 1300
        return dict(attributedPssKiB=count,processes=[dict(pid=42,ppid=1,uid=300,name=accept.BUNDLE,pssKiB=count)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=False)
    assert accept.capability(1,'permission denied') == 'unverified'
    assert accept.capability(0,'unknown command') == 'unsupported'
    assert not accept.notices('11-25 08:00:00.125 420 42 I Qt: Ladybird memory pressure: dispatched cache trim, level 0',42,0)
    changed = dict(attributedPssKiB=100,processes=[dict(pid=43,ppid=1,uid=300,name=accept.BUNDLE)])
    assert accept.compare_pss({'before':dict(attributedPssKiB=100,processes=[]),'returned':changed})['returned'] is None
    for scenario,expected in [('pass',0),('unsupported',2),('stale',1)]:
        with tempfile.TemporaryDirectory() as work, chromium(args.chromium,Path(work)/'profile') as (tab,call):
            rig = dict(forward=None,background=False,sent=0)
            def device(options):
                fake = SimulatedHdc(options)
                fake.rig, fake.tab, fake.call, fake.scenario = rig,tab,call,scenario
                return fake
            output = args.output/scenario
            with patch.object(accept,'Device',device), patch.object(sys,'argv',['accept','--device','host-simulation','--output',str(output)]):
                result = accept.main()
            report = json.loads((output/'summary.json').read_text())
            assert result == expected and report['samePageRepaint'], report
            assert rig == dict(forward=None,background=False,sent=int(scenario!='unsupported')),rig
            assert report['pssDeltaKiB']['returned'] == 100
            assert not report['serviceLogs']['after']['MemMgrService']['matches']
    print('主机三种场景通过')


if __name__ == '__main__':
    main()
