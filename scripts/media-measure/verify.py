#!/usr/bin/env python3
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from measure import first_frame, run, snapshot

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
    args = SimpleNamespace(output=output, hdc='offline', device='fixture', reader='/reader',
                           policy_arg='volume', routes_arg='routes', page='http://localhost/page', source='clip')
    changes = []

    def operator(prompt):
        changes.append(prompt)

    def transport(argv, **kwargs):
        muted = len(changes) == 1
        answers = {'param get const.product.model': 'HAD-W32',
                   'hidumper -s AudioPolicyService -a volume': muted_policy if muted else policy,
                   'hidumper -s AudioPolicyService -a routes': muted_routes if muted else routes,
                   '/reader': json.dumps(dict(level=0 if muted else 11, muted=muted))}
        if argv[-1].startswith('aa force-stop '):
            raise RuntimeError('模拟采集失败')
        return subprocess.CompletedProcess(argv, 0, answers[argv[-1]], '')

    with patch('measure.subprocess.run', transport), patch('builtins.input', operator):
        try:
            run(args)
        except RuntimeError as error:
            assert str(error) == '模拟采集失败'
        else:
            raise AssertionError('未传播采集失败')
    assert len(changes) == 2
    assert json.loads((output / 'restored.json').read_text()) == json.loads((output / 'original.json').read_text())
print(json.dumps(dict(original=original, replayFence=frame['first']['fence'], simulatedRecovery=True, verified=True)))
