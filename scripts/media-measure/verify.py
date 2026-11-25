#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from measure import first_frame, run, snapshot
from volume import VolumeSession
from decoder import output_instances, read_decoder_log, service_instances

parser = argparse.ArgumentParser(description='离线回放 HAD-W32 音频快照和已有显示栅栏样本')
parser.add_argument('evidence', type=Path)
root = parser.parse_args().evidence
policy = (root / 'audio-before-readonly.txt').read_text()
routes = (root / 'audio-routes-readonly.txt').read_text()
original = snapshot(policy, routes)
assert original == dict(route='SPEAKER', deviceId=1, level=11)
muted_policy = policy.replace(' - MUSIC: 11\n', ' - MUSIC: 0\n')
muted_routes = routes.replace('SPEAKER\tAudioStreamType: MUSIC\tVolumeValue: 11', 'SPEAKER\tAudioStreamType: MUSIC\tVolumeValue: 0')
assert snapshot(muted_policy, muted_routes)['level'] == 0
for invalid in [routes, muted_routes.replace('Highest priority output device: SPEAKER', 'Highest priority output device: MIC')]:
    try:
        snapshot(muted_policy, invalid)
    except ValueError:
        continue
    raise AssertionError('错误快照被接受')
assert snapshot(policy, routes) == original
fixture = root / 'scroll-ladybird-trace'
reference = json.loads((fixture / 'present.json').read_text())
frame = first_frame(fixture / 'trace.txt', [reference['node']], 1795553488975)
assert frame['first'] == reference['frames'][0]
try:
    first_frame(fixture / 'trace.txt', [reference['node']], 1795553492975)
except ValueError:
    pass
else:
    raise AssertionError('错误起点被接受')
with TemporaryDirectory() as temporary:
    output = Path(temporary) / 'run'
    args = SimpleNamespace(output=output, hdc='offline', device='fixture', reader='/reader', action='measure', browser='both', hardware='on', volume_method='toggle',
                           policy_arg='volume', routes_arg='routes', page='http://localhost/page', source='clip')
    changes = []

    def transport(argv, **kwargs):
        if argv[-1] == 'uitest uiInput keyEvent 22':
            changes.append(22)
            return subprocess.CompletedProcess(argv, 0, '', '')
        muted = len(changes) == 1
        answers = {'param get const.product.model': 'HAD-W32',
                   'hidumper -s AudioPolicyService -a volume': muted_policy if muted else policy,
                   'hidumper -s AudioPolicyService -a routes': muted_routes if muted else routes,
                   '/reader': json.dumps(dict(level=0 if muted else 11, muted=muted))}
        if argv[-1].startswith('aa force-stop '):
            raise RuntimeError('模拟采集失败')
        return subprocess.CompletedProcess(argv, 0, answers[argv[-1]], '')

    with patch('measure.subprocess.run', transport), patch('volume.time.sleep'):
        try:
            run(args)
        except RuntimeError as error:
            assert str(error) == '模拟采集失败'
        else:
            raise AssertionError('未传播采集失败')
    assert len(changes) == 2
    assert json.loads((output / 'restored.json').read_text()) == json.loads((output / 'original.json').read_text())
with TemporaryDirectory() as temporary, patch('volume.time.sleep'):
    base = dict(original, muted=False)
    current = base.copy()
    keys = []
    def key(code):
        keys.append(code)
        if code == '22':
            current['muted'] = not current['muted']
        else:
            current['level'] += 1 if code == '16' else -1
    session = VolumeSession(temporary, 'HAD-fixture', lambda label: current.copy(), key)
    session.begin()
    current['deviceId'] = 2
    try:
        session.restore()
    except RuntimeError:
        pass
    else:
        raise AssertionError('跨路由恢复')
    assert keys == ['22']
    current.update(deviceId=1, level=8)
    session.restore()
    session.restore()
    assert current == base and keys == ['22','22','16','16','16']

with TemporaryDirectory() as temporary, patch('volume.time.sleep'):
    current = dict(original, muted=False)
    base = current.copy()
    def level_key(code):
        assert code in ('16','17')
        current['level'] += 1 if code == '16' else -1
        current['muted'] = current['level'] == 0
    session = VolumeSession(temporary, 'fixture', lambda label: current.copy(), level_key)
    session.begin('levels')
    assert current['level'] == 0 and current['muted']
    session.restore()
    assert current == base

for level, muted in [(0, False), (8, True), (0, True)]:
    with TemporaryDirectory() as temporary:
        preset = dict(original, level=level, muted=muted)
        session = VolumeSession(temporary, 'fixture', lambda label: preset.copy(), lambda code: (_ for _ in ()).throw(AssertionError(code)))
        session.begin()
        session.restore()

with TemporaryDirectory() as temporary, patch('volume.time.sleep'):
    current = dict(original, muted=False)
    def lost_ack(code):
        current['muted'] = not current['muted']
        if current['muted']:
            raise TimeoutError('已执行但回执丢失')
    session = VolumeSession(temporary, 'fixture', lambda label: current.copy(), lost_ack)
    try:
        session.begin()
    except TimeoutError:
        pass
    else:
        raise AssertionError('未传播失败')
    assert not current['muted'] and json.loads(session.path.read_text())['status'] == 'restored'

with TemporaryDirectory() as temporary:
    with patch('decoder.subprocess.run', side_effect=[subprocess.CompletedProcess([], 0, 'Invalid combination of options', ''),
                                                     subprocess.CompletedProcess([], 1, '', 'permission denied')]) as query:
        contents, attempts = read_decoder_log(['fake'], Path(temporary))
        assert not contents and [entry['status'] for entry in attempts] == ['query-error']*2
        assert [call.args[0][-1] for call in query.call_args_list] == ['hilog -x -T OHVideoDecode', 'hilog -z 5000 -T OHVideoDecode']
    assert 'permission denied' in (Path(temporary)/'hilog-z.txt').read_text()
block = 'Client PID: 100\nInstance ID: 8\nCodec Name: OH.Audio.Decoder.AAC\nOutput Frames: 41'
assert not service_instances(block, {100}, 'h264')
assert not service_instances(block.replace('Audio.Decoder.AAC', 'Video.Decoder.HEVC'), {100}, 'av1')
prefix = '11-25 01:02:03.000 100 123 I A00000/OHVideoDecode: '
log = '\n'.join(prefix + f'event={event} id=5 decoder=h264_ohcodec decoded={count} output={count}' for event, count in [('open',0),('frame',120)])
assert output_instances(log, {100}, '11-25 01:00', '11-25 02:00')[0]['output'] == 120
assert not output_instances(log, {200}, '11-25 01:00','11-25 02:00')
assert not output_instances(log.replace(' 100 123 ', ' 880 100 123 '), {100:881}, '11-25 01:00','11-25 02:00')
assert not output_instances(log, {100}, '11-25 04:00','11-25 05:00')
assert not output_instances(log.splitlines()[1], {100}, '11-25 01:00','11-25 02:00')
print(json.dumps(dict(original=original, replayFence=frame['first']['fence'], simulatedRecovery=True, verified=True)))
