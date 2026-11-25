#!/usr/bin/env python3
"""主机回归。实际使用锁定资源、采集器、HTTP 服务、汇总器和音频日志，替换设备传输与 OCR 回执。"""
import argparse
import json
import os
import runpy
import shlex
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
entry = runpy.run_path(str(HERE / 'quiet-browserbench.py'))
main = entry['main']


def verify_exit_capture(directory):
    archive = runpy.run_path(str(HERE.parent / 'collect-paired-navigation.py'))['archive_renderer_exit']
    directory.mkdir()
    good = 'cppcrash-WebContent-20110002-20261125132148966.log'
    other = 'cppcrash-WebContent-20110002-20261125122148966.log'
    unrelated = 'cppcrash-bluetooth_service-1002-20261125132148966.log'
    process = dict(role='WebContent', uid=20110002, pid=3870)
    (directory/'browser-startup.log').write_text('OHLadybird.NativeReady ' + json.dumps(process))

    def shell(*command):
        if command == ('hilog', '-z', '20000'):
            raise RuntimeError('log ring unavailable')
        if command[0] == 'ps':
            return 'PID PPID UID RSS NAME'
        if command[0] == 'ls':
            return chr(10).join([good, other, unrelated])
        assert command[:3] == ('head', '-n', '32') and Path(command[-1]).name in (good, other)
        pid = 3870 if Path(command[-1]).name == good else 123
        return f'Pid:{pid}' + chr(10) + 'Uid:20110002'

    transfers = []
    archive(directory, shell, lambda *command: transfers.append(command))
    assert transfers == [('file', 'recv', '/data/log/faultlog/faultlogger/' + good, directory/good)]
    assert 'log ring unavailable' in (directory/'exit-capture-errors.txt').read_text()


class Fixture:
    def __init__(self, evidence, fault=None):
        self.policy = (evidence / 'audio-before-readonly.txt').read_text()
        self.muted_policy = self.policy
        for before, after in (
            (' - MUSIC: 11\n', ' - MUSIC: 0\n'),
            (' MUSIC: mute = 0 ', ' MUSIC: mute = 1 '),
            (' - AudioStreamType: 1   streamMuteStatus: 0\n', ' - AudioStreamType: 1   streamMuteStatus: 1\n'),
        ):
            assert self.policy.count(before) == 1, before
            self.muted_policy = self.muted_policy.replace(before, after)
        self.routes = (evidence / 'audio-routes-readonly.txt').read_text()
        self.fault = fault
        self.muted = False
        self.address = None
        self.active = None
        self.reader = None
        self.keys = []
        self.url = None
        self.late_request = None
        self.power_reads = 0
        self.refresh = 70916094
        self.guard_aborted = False
        self.guard_active = False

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
                target = Path(command[-1])
                if self.late_request and target.name == 'browser-startup.log':
                    run_id = self.late_request.full_url.rsplit('/', 1)[1]
                    target.write_text('WebContent process crashed! Last page loaded: ' + run_id)
                    with urlopen(self.late_request, timeout=4) as reply:
                        assert reply.status == 201
                    self.late_request = None
                else:
                    target.write_text('mock screenshot')
                data = ''
            else:
                assert command[0] == 'shell'
                data = self.shell(shlex.split(command[1]) if len(command) == 2 else command[1:])
        elif Path(argv[0]).name == 'read-device-screenshot':
            data = json.dumps(dict(regions=[dict(text='开始本轮测量',bounds=[100,100,200,150])])).encode()
        elif Path(argv[0]).name in ('git','aarch64-unknown-linux-ohos-clang','xcrun') or Path(argv[1]).name == 'prepare-browserbench-run.py':
            return self.real_run(argv, **kwargs)
        else:
            raise AssertionError(argv)
        return subprocess.CompletedProcess(argv, 0, data, '' if isinstance(data,str) else b'')

    def shell(self, words):
        if words == ['date', '+%s%3N']:
            return '1795593840188'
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
                details = ({'JetStream2.0':{'tests':{name:{'metrics':{'Score':{'current':[2.5]}}} for name in entry['JETSTREAM_TESTS']}}} if suite == 'JetStream2.2'
                           else ['\n'.join(['Test Name', *entry['MOTION_TESTS']]), '\n'.join(['Score', *['2.50']*8]), '\n'.join(['±0.00%']*8)])
                if suite == 'Speedometer3.1':
                    details = [dict(tests={str(index): dict(tests={str(step): {} for step in range(3 if index < 18 else 2)})
                                           for index in range(20)}) for _ in range(10)]
                payload = dict(runId=rid, suite=suite, valid=True, score=2.5, details=details, viewport=[1560,1040])
                if self.fault == 'invalid' and suite == 'JetStream2.2':
                    payload['suite'] = 'MotionMark1.2'
                if self.fault == 'partial' and suite == 'JetStream2.2':
                    del details['JetStream2.0']['tests']['WSL']
                if self.fault == 'total' and suite == 'JetStream2.2':
                    payload['score'] = 2.51
                request = Request(origin+'/results/'+rid, data=json.dumps(payload).encode(), headers={'Origin':origin,'Content-Type':'application/json'})
                if self.fault == 'late' and suite == 'JetStream2.2':
                    self.late_request = request
                    return ''
                with urlopen(request, timeout=4) as reply:
                    assert reply.status == 201
            return ''
        if words[0] == 'hidumper':
            service = words[2]
            if service == 'DisplayPowerManagerService':
                auto = 'ON' if self.fault == 'auto-brightness' and self.power_reads >= 3 else 'OFF'
                return f'DeviceBrightness=2\nAuto Adjust Brightness: {auto}'
            if service == 'AudioPolicyService':
                if words[-1] == '-v':
                    return self.muted_policy if self.muted else self.policy
                return self.routes
            if service == 'PowerManagerService':
                if self.muted and not self.guard_active:
                    self.power_reads += 1
            if service == 'WindowManagerService':
                header = 'WindowName DisplayId Pid WinId Type\nFocus window: 5\n'
                if self.active:
                    name = 'ladybird0' if self.active == 'moe.kiwi.ladybird' else 'browser0'
                    return header + name + ' 0 123 5 1 [0 0 3120 2080]'
                return header
            refresh = self.refresh + int(self.fault == 'external-input' and self.power_reads >= 3)
            return {'PowerManagerService':chr(10).join(['Current State: AWAKE','ScreenOffTime: Timeout=-1ms','Last Screen Off: 23440592', f'Last Refresh: {refresh}']), 'BatteryService':chr(10).join(['pluggedType: 1','temperature: 275']),
                    'DisplayPowerManagerService':'DeviceBrightness=2'}[service]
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
        elif words[0] not in ('rm','chmod','snapshot_display','hilog','ps','ls'):
            raise AssertionError(words)
        return ''

    def exercise(self, output, pairs, browser=None, suite_name=None):
        self.real_run = subprocess.run
        real_load = runpy.run_path
        def guard_request(action, *, device, **fields):
            assert device == 'host-fixture'
            if action == 'begin':
                assert not self.guard_active and fields['command'][:2] == ['uitest','uiInput']
                self.guard_active = True
            elif action == 'end':
                assert self.guard_active
                self.refresh += 100
            elif action == 'settle':
                self.refresh += 1000
                return dict(pulses=[self.refresh-1000, self.refresh])
            elif action == 'checkpoint':
                self.guard_active = False
            elif action == 'failed':
                self.guard_active = False
                self.guard_aborted = True
            elif action == 'restore-status':
                return dict(aborted=self.guard_aborted)
            else:
                raise AssertionError(action)
        def load_fixture(path, *args, **kwargs):
            namespace = real_load(path, *args, **kwargs)
            if Path(path).name == 'input_guard.py':
                namespace['guarded_input'].__globals__['request'] = guard_request
                namespace['request'] = guard_request
            return namespace
        elapsed = 0
        clock = time.monotonic
        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds
        with patch.dict(os.environ, OH_LADYBIRD_INPUT_GUARD='host-fixture'), patch('runpy.run_path',load_fixture), patch('subprocess.run', self.transport), patch('time.sleep', advance), patch('time.monotonic', lambda: clock() + elapsed):
            run = ['run','--device','host-fixture','--output',str(output),'--pairs',str(pairs)]
            if browser:
                run.extend(['--browser', browser])
            if suite_name:
                run.extend(['--suite', suite_name])
            if self.fault == 'interrupt':
                try:
                    main(run)
                except KeyboardInterrupt:
                    pass
                else:
                    raise AssertionError('未传递中断')
            elif self.fault in ('external-input', 'auto-brightness'):
                try:
                    main(run)
                except InterruptedError as error:
                    assert ('Last Refresh' if self.fault == 'external-input' else '自动亮度') in str(error)
                else:
                    raise AssertionError('外部活动未中止采集')
                assert not (output/'MotionMark1.2').exists()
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
                assert main(run) == int(self.fault in ('invalid', 'partial', 'total', 'late'))
                if self.fault in ('partial', 'total', 'late'):
                    report = json.loads((output/'summary.json').read_text())
                    assert not report['JetStream2.2']['complete'] and report['MotionMark1.2']['complete']
                    assert not (output/'JetStream2.2/paired.json').exists()
                if self.fault == 'late':
                    row, = json.loads((output/'JetStream2.2/summary.json').read_bytes())
                    assert not row['valid'] and not row['completed'] and 'score' not in row
                    assert (output/'results'/(row['runId']+'.json')).exists()
            assert main(['restore','--output',str(output)]) == 0
        assert self.keys == [22,22] and not self.muted and self.active is None and self.address is None and self.reader is None
        assert json.loads((output/'recovery.json').read_text())['finished']
        volume_rows = list(map(json.loads, (output/'volume/command-timing.jsonl').read_text().splitlines()))
        assert sum(row['commandType'] == 'media-mute-key' and row.get('returnCode') == 0 for row in volume_rows) == 2
        assert {'audio-policy-volume', 'audio-policy-routes'} <= {row['commandType'] for row in volume_rows}
        for row in volume_rows:
            if 'receipt' in row:
                assert (output / 'volume' / row['receipt']).is_file()
        if browser:
            for suite in ([suite_name] if suite_name else entry['TREES']):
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
        verify_exit_capture(Path(workspace) / 'renderer-exit')
        for fault in (None, 'invalid', 'partial', 'total', 'late', 'interrupt', 'restore', 'external-input', 'auto-brightness'):
            Fixture(args.evidence, fault).exercise(Path(workspace) / str(fault), 5 if fault is None else 1)
        Fixture(args.evidence).exercise(Path(workspace) / 'system-only', 5, 'system')
        Fixture(args.evidence).exercise(Path(workspace) / 'speed-only', 1, 'ladybird', 'Speedometer3.1')
    print('双套件五对、错误回传、中断清理、断线重试与重复恢复均通过。')
