#!/usr/bin/env python3
"""用历史音频快照与合成传输回执走完设备采集入口。"""
import argparse
import json
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from measure import run
from replay_audio_fixture import muted_music_policy


def replay(evidence, browser, callbacks, workspace, fault=None, codec='h264', decoder='h264_ohcodec', mode='on'):
    folder = workspace / (browser + str(callbacks) + str(fault) + codec + decoder + mode)
    args = SimpleNamespace(output=folder, results=workspace, device='fixture', reader='/reader', policy_arg='-v', routes_arg='-d',
                           action='measure', page='http://localhost/media.html', source=f'http://localhost/{codec}.mp4', hdc='offline',
                           hardware=mode if browser == 'ladybird' else None, browser=browser, codec=codec, codec_service=None, volume_method='toggle')
    bundle = 'moe.kiwi.ladybird' if browser == 'ladybird' else 'com.huawei.hmos.browser'
    root = bundle.split('.')[-1] + '0'
    previous = evidence / 'scroll-ladybird-trace'
    node = json.loads((previous / 'present.json').read_text())['node']
    pid = node >> 32
    child = pid + 1
    source = args.source
    url = ''
    muted = False
    policy = (evidence/'audio-before-readonly.txt').read_text()
    muted_policy = muted_music_policy(policy)
    ticks = 0
    dumps = 0
    def post(key, data):
        rid = parse_qs(urlsplit(url).query)[key][0]
        (workspace / (rid + '.json')).write_text(json.dumps(dict(runId=rid, url=url, **data)))
    def command(argv, **kwargs):
        nonlocal muted, ticks, dumps, url
        if 'recv' in argv:
            path = Path(argv[-1])
            if path.suffix == '.json':
                enabled = mode == 'on'
                path.write_text(json.dumps(dict(pid=pid, diagnosticRunId=parse_qs(urlsplit(url).query)['run'][0], hardwareVideoDecodeCommandLineOverride=enabled,
                                                performanceOptionsRequested={'hardwareVideoDecode':enabled}, performanceOptionsActive={'hardwareVideoDecode':enabled})))
            else:
                path.write_text('OHLadybird.NativeReady ' + json.dumps(dict(role='MediaServer', parentPid=pid, pid=child, uid=812, startupTokenVerified=True)))
            return subprocess.CompletedProcess(argv, 0, '', '')
        cmd = argv[-1]
        words = shlex.split(cmd)
        static = {'param get const.product.model':'HAD-W32', 'hidumper -s AudioPolicyService -a -v':muted_policy if muted else policy,
                  'hidumper -s AudioPolicyService -a -d':(evidence/'audio-routes-readonly.txt').read_text(), '/reader':json.dumps(dict(level=11, muted=muted)),
                  'pidof '+bundle:str(pid), 'hidumper -s RenderService -a RSTree':f'SURFACE_NODE[{node}], hasRenderNode: 1, Name [{root}], hasConsumer: 1',
                  'hidumper -s WindowManagerService -a -a':f'Focus window: 7\n{root} 0 {pid} 7 [ 0 0 800 600 ]',
                  'ps -A -o PID,PPID,UID,NAME':f'{pid} 1 150 {bundle}\n{child} {pid} 812 helper',
                  'hidumper -ls':'AVCodecService', 'date +%s%3N':str(100000 if not ticks else 105000),
                  "date '+%m-%d %H:%M:%S.%3N'":'11-25 01:02:00.000' if not ticks else '11-25 01:03:00.000'}
        if fault == 'frame-and-background' and cmd in ('hidumper -s RenderService -a RSTree', 'uitest uiInput keyEvent 1'):
            raise RuntimeError('模拟取证失败')
        if cmd in static:
            data = static[cmd]
        elif cmd == 'uitest uiInput keyEvent 22':
            muted = not muted
            data = ''
        elif cmd.startswith('date +%s%3N && aa start'):
            assert muted
            if browser == 'ladybird':
                assert '--performance-hardware-video=' + mode in json.loads(words[-1])
            url = json.loads(words[-1])[-1] if browser == 'ladybird' else words[-1]
            post('ready', dict(ready=True))
            data = '1795553488975\nstart ability successfully.'
        elif cmd.startswith('cat /proc/'):
            ticks += 1
            fields = ' '.join(str(ticks) if index == 11 else '1' for index in range(23))
            data = f'{pid} (ui) {fields}\n{child} (child) {fields}\ncpu {100*ticks} 0 0 0'
        elif cmd.startswith('uitest uiInput click'):
            post('start', dict(start=0))
            data = ''
        elif cmd == 'hidumper -s AVCodecService':
            dumps += 1
            data = f'Client PID: {child}\nInstance ID: 8\nCodec Name: OH.Video.Decoder.{codec.upper()}\nOutput Frames: {dumps*100}'
        elif cmd.startswith('aa start'):
            post('run', dict(start=0, steadyEnd=9.9, visibility=[{'state':'hidden'},{'state':'visible'}], end=18, resumedAt=17, source=source, width=640, muted=False, volume=1, total=300, dropped=2))
            data = ''
        elif cmd == 'hilog -x -T OHVideoDecode':
            data = '\n'.join(f'11-25 01:02:01.000 812 {child} 56 I A00000/OHVideoDecode: event={event} id=2 decoder={decoder} decoded={count} output={count}' for event,count in [('open',0),('frame',120)])
        elif cmd in ('aa force-stop '+bundle,'pidof '+bundle+' || true','uitest uiInput keyEvent 1'):
            data = ''
        else:
            raise AssertionError(cmd)
        return subprocess.CompletedProcess(argv, 0, data, '')
    def trace(argv, stdout, **kwargs):
        if 'graphic' in argv[-1]:
            with (previous / 'trace.txt').open() as source_file:
                shutil.copyfileobj(source_file, stdout)
        else:
            stdout.write(' 111.000: tracing_mark_write: trace_event_clock_sync: realtime_ts=110000\n')
            stdout.write(f' 103.000: tracing_mark_write: B|{child}|H:OnWriteDataTimeout\n')
            stdout.write(f' 103.000: tracing_mark_write: B|999999|H:OnWriteData\n')
            stdout.write(f' 111.999: tracing_mark_write: B|{child}|H:OnWriteData\n')
            if callbacks:
                stdout.write(f' 103.000: tracing_mark_write: B|{child}|H:OnWriteData\n')
        stdout.flush()
        return SimpleNamespace(wait=lambda timeout: 0)
    def seek_after_cpu(delay):
        if delay == .15 and ticks == 2:
            post('seek', dict(target=16, landed=16, steadyEnd=10))
    with patch('measure.subprocess.run',command), patch('measure.subprocess.Popen',trace), patch('measure.time.sleep',seek_after_cpu):
        status = run(args)
    assert status == int(not callbacks or bool(fault)) and not muted
    if fault == 'frame-and-background':
        dest = folder / bundle
        assert 'error' in json.loads((dest/'first-frame.json').read_text())
        assert json.loads((dest/'cpu.json').read_text())['browserCpuPercentOfDevice'] == 2
        assert json.loads((dest/'audio-callbacks.json').read_text())['callbacks']
        assert len(json.loads((folder/'summary.json').read_text())['missing']) >= 2
    assert json.loads((folder / bundle / 'media.json').read_text())['browserCpuPercentOfDevice'] == 2
    observed = json.loads((folder / bundle / 'decoder.json').read_text())
    sample = json.loads((folder / 'summary.json').read_text())['measurements'][bundle]
    assert sample['decoderPath'] == observed['path'] and sample['cpuPercentOfDevice'] == 2
    assert sample['audioCallbacks'] == int(callbacks)
    if not fault:
        assert (sample['totalFrames'], sample['droppedFrames']) == (300, 2)
    if decoder == '<private>':
        assert not observed['producing'] and observed['diagnostics']['queries'][0]['status'] == 'redacted'
    else:
        assert observed['producing']
    if codec == 'av1' and browser == 'ladybird':
        assert observed['path'] == 'software-output' and not observed['ohcodecOutputObserved']
    volume = json.loads((folder / 'volume-session.json').read_text())
    silent = volume['silentState']
    assert silent['muted'] and silent['streamMutes']['1'] == '1' and silent['streamLevels']['MUSIC'] == '0'
    assert silent['level'] == 11 and volume['status'] == 'restored'
    assert json.loads((folder/'restored.json').read_text()) == volume['original']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('evidence', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as workspace:
        for codec in ('h264', 'hevc', 'av1'):
            software = 'libdav1d' if codec == 'av1' else codec
            replay(args.evidence, 'ladybird', True, Path(workspace), codec=codec, decoder=software, mode='off')
            replay(args.evidence, 'ladybird', True, Path(workspace), codec=codec, decoder=software if codec == 'av1' else codec+'_ohcodec')
            replay(args.evidence, 'system', True, Path(workspace), codec=codec)
        replay(args.evidence, 'ladybird', False, Path(workspace))
        replay(args.evidence, 'ladybird', True, Path(workspace), 'frame-and-background')
        replay(args.evidence, 'ladybird', True, Path(workspace), 'fallback', decoder='h264')
        replay(args.evidence, 'ladybird', True, Path(workspace), 'private', decoder='<private>')
    print('主机回放通过：两浏览器、私密占位、解码回退、首帧及前后台失败、独立采样与恢复。')
