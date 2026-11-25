#!/usr/bin/env python3
"""主机回归。实际使用锁定资源、采集器、HTTP 服务、汇总器和音频日志，替换设备传输与 OCR 回执。"""
import argparse
import json
import runpy
import shlex
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
entry = runpy.run_path(str(HERE / 'quiet-browserbench.py'))
main = entry['main']


class Fixture:
    def __init__(self, evidence, fault=None):
        self.policy = (evidence / 'audio-before-readonly.txt').read_text()
        self.routes = (evidence / 'audio-routes-readonly.txt').read_text()
        self.fault = fault
        self.muted = False
        self.address = None
        self.active = None
        self.reader = None
        self.keys = []
        self.url = None

    def transport(self, argv, **kwargs):
        argv = list(map(str, argv))
        if Path(argv[0]).name == 'hdc':
            assert argv[1:3] == ['-t', 'host-fixture']
            command = argv[3:]
            if command == ['fport','ls']:
                data = ('host-fixture ' + ' '.join([self.address]*2) + ' [Reverse]') if self.address else ''
            elif command[0] == 'rport':
                assert self.address is None and self.muted
                self.address = command[1]
                data = ''
            elif command[:2] == ['fport','rm']:
                assert command[2:] == [self.address]*2
                self.address = None
                data = ''
            elif command[:2] == ['file','send']:
                assert Path(command[2]).read_bytes().startswith(b'\x7fELF')
                self.reader = command[3]
                data = ''
            elif command[:2] == ['file','recv']:
                Path(command[-1]).write_text('mock screenshot')
                data = ''
            else:
                assert command[0] == 'shell'
                data = self.shell(shlex.split(command[1]))
        elif Path(argv[0]).name == 'read-device-screenshot':
            data = json.dumps(dict(regions=[dict(text='开始本轮测量',bounds=[100,100,200,150])])).encode()
        elif Path(argv[0]).name in ('git','aarch64-unknown-linux-ohos-clang','xcrun') or Path(argv[1]).name == 'prepare-browserbench-run.py':
            return self.real_run(argv, **kwargs)
        else:
            raise AssertionError(argv)
        return subprocess.CompletedProcess(argv, 0, data, '' if isinstance(data,str) else b'')

    def shell(self, words):
        if words == ['param','get','const.product.model']:
            return 'HAD-W32'
        if words == [self.reader]:
            return json.dumps(dict(level=11, muted=self.muted))
        if words[:2] == ['uitest','uiInput']:
            if words[2] == 'keyEvent':
                assert words[3] == '22' and not self.active
                if self.fault == 'restore' and self.muted:
                    raise RuntimeError('模拟恢复时断线')
                self.keys.append(22)
                self.muted = not self.muted
            else:
                assert self.muted and self.active and words[2] == 'click'
                if self.fault == 'interrupt':
                    raise KeyboardInterrupt
                parsed = urlsplit(self.url)
                origin = 'http://' + parsed.netloc
                query = parse_qs(parsed.query)
                rid, suite = query['run'][0], query['suite'][0]
                with urlopen(self.url, timeout=4) as gate:
                    assert '开始本轮测量' in gate.read().decode()
                with urlopen(f'{origin}/{rid}/{suite}/index.html', timeout=4) as page:
                    assert b'browserbench-result.js' in page.read()
                details = ({'JetStream2.0':{'tests':{'test':{'metrics':{'Score':{'current':[2.5]}}}}}} if suite == 'JetStream2.2'
                           else ['\n'.join(['Test Name', *entry['MOTION_TESTS']]), '\n'.join(['Score', *['2.50']*8]), '\n'.join(['±0.00%']*8)])
                payload = dict(runId=rid, suite=suite, valid=True, score=2.5, details=details, viewport=[1560,1040])
                if self.fault == 'invalid' and suite == 'JetStream2.2':
                    payload['suite'] = 'MotionMark1.2'
                request = Request(origin+'/results/'+rid, data=json.dumps(payload).encode(), headers={'Origin':origin,'Content-Type':'application/json'})
                with urlopen(request, timeout=4) as reply:
                    assert reply.status == 201
            return ''
        if words[0] == 'hidumper':
            service = words[2]
            if service == 'AudioPolicyService':
                return self.policy if words[-1] == '-v' else self.routes
            return {'PowerManagerService':'Current State: AWAKE Timeout=-1ms', 'BatteryService':'pluggedType: 1 temperature: 275',
                    'DisplayPowerManagerService':'DeviceBrightness=2', 'WindowManagerService':'Focus window: 5\nladybird0 0 2 5 [0 0 3120 2080]\nbrowser0 0 3 5 [0 0 3120 2080]'}[service]
        if words[:2] == ['aa','start']:
            assert self.muted and self.active is None
            self.active = words[words.index('-b')+1]
            self.url = words[-1] if '-U' in words else json.loads(words[-1])[-1]
        elif words[:2] == ['aa','force-stop']:
            assert self.active in (None, words[2])
            self.active = None
        elif words[0] == 'pidof':
            return '123' if self.active == words[1] else ''
        elif words[:2] == ['rm','-f'] and words[2] == self.reader:
            self.reader = None
        elif words[0] not in ('rm','chmod','snapshot_display'):
            raise AssertionError(words)
        return ''

    def exercise(self, output, pairs, browser=None):
        self.real_run = subprocess.run
        with patch('subprocess.run', self.transport), patch('time.sleep', lambda _: None):
            run = ['run','--device','host-fixture','--output',str(output),'--pairs',str(pairs)]
            if browser:
                run.extend(['--browser', browser])
            if self.fault == 'interrupt':
                try:
                    main(run)
                except KeyboardInterrupt:
                    pass
                else:
                    raise AssertionError('未传递中断')
            elif self.fault == 'restore':
                try:
                    main(run)
                except RuntimeError as error:
                    assert '模拟恢复' in str(error)
                else:
                    raise AssertionError('未报告断线')
                assert self.muted and self.reader and self.address is None
                self.fault = None
                assert main(['restore','--output',str(output)]) == 0
            else:
                assert main(run) == int(self.fault == 'invalid')
            assert main(['restore','--output',str(output)]) == 0
        assert self.keys == [22,22] and not self.muted and self.active is None and self.address is None and self.reader is None
        assert json.loads((output/'recovery.json').read_text())['finished']
        if browser:
            for suite in entry['TREES']:
                rows = json.loads((output/suite/'summary.json').read_text())
                assert [(row['browser'], row['pair']) for row in rows] == [(browser, index + 1) for index in range(pairs)]
                assert not (output/suite/'paired.json').exists()
        elif pairs >= 5:
            for suite in entry['TREES']:
                assert json.loads((output/suite/'paired.json').read_text())['pairs'] == pairs


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as workspace:
        for fault in (None, 'invalid', 'interrupt', 'restore'):
            Fixture(args.evidence, fault).exercise(Path(workspace) / str(fault), 5 if fault is None else 1)
        Fixture(args.evidence).exercise(Path(workspace) / 'system-only', 5, 'system')
    print('双套件五对、错误回传、中断清理、断线重试与重复恢复均通过。')
