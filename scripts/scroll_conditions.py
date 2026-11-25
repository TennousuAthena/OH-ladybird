"""Read-only checks for the scroll runner and its child collectors."""
import hashlib
import json
import os
import runpy
import sys
import time
from pathlib import Path


conditions = runpy.run_path(str(Path(__file__).parent / 'media-measure/conditions.py'))
HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'


def write_state(path, state):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, indent=2))
    temporary.replace(path)


def open_gate(root, device, proof):
    evidence = json.loads(proof.read_bytes())
    last_off = evidence.get('lastScreenOff', evidence.get('lastOff'))
    if not (evidence.get('device') == device and type(last_off) is int
            and evidence.get('keepAwakeVerified') is True and evidence.get('idleForProject') is True
            and evidence.get('plugged', 1) == 1):
        raise ValueError('需要同设备已确认空闲和保活的回执')
    path = root / ('scroll-conditions-' + hashlib.sha256(device.encode()).hexdigest() + '.json')
    state = json.loads(path.read_bytes()) if path.exists() else {}
    interruptions = [state[key] for key in ('disconnectedAt', 'unexplainedSince') if key in state]
    if interruptions:
        if not (evidence.get('scrollReady') is True and evidence.get('previousTime', 0) >= max(interruptions)
                and evidence['time'] - evidence['previousTime'] >= 300):
            raise InterruptedError('供电或空闲状态中断后须完成两次相隔至少五分钟的接电空闲回读')
    if not state or interruptions:
        write_state(path, dict(device=device, lastRefresh=evidence.get('refresh'), lastScreenOff=last_off,
                               brightness=evidence.get('brightness'), blocked=False))
    return path


def checkpoint(path, destination, *, after_input=False, settled_exit=None, shell=None):
    state = json.loads(path.read_bytes())
    if state.get('disconnectedAt') is not None:
        raise InterruptedError('等待接电恢复回执')
    if state.get('unexplainedSince') is not None:
        raise InterruptedError('等待五分钟空闲回执')
    if shell is None:
        timeline = runpy.run_path(str(Path(__file__).with_name('command_timing.py')))['Timeline'](destination.parent, state['device'])
        def shell(*command):
            return timeline.run([HDC, '-t', state['device'], 'shell', *command], timeout=30).stdout
    try:
        fields = conditions['read_conditions'](shell, destination, None)
        if fields['lastScreenOff'] != state['lastScreenOff'] or state['brightness'] not in (None, fields['brightness']):
            raise InterruptedError(f'亮度或最近熄屏时间改变，见 {destination}')
        prior = state['lastRefresh']
        expected_refresh = prior if settled_exit is None else settled_exit
        if prior is not None and (fields['lastRefresh'] < prior or (not after_input and fields['lastRefresh'] != expected_refresh)):
            state.setdefault('unexplainedSince', time.time())
            raise InterruptedError(f'Last Refresh 从 {prior} 变为 {fields["lastRefresh"]}，项目输入无法解释，见 {destination}')
    except BaseException as error:
        if isinstance(error, conditions['PowerDisconnected']):
            state['disconnectedAt'] = time.time()
        state['blocked'] = True
        write_state(path, state)
        raise
    state.update(fields, blocked=False)
    state.pop('unexplainedSince', None)
    write_state(path, state)
    return fields


def active_check(destination, *, after_input=False, settled_exit=None):
    path = os.environ.get('OH_LADYBIRD_SCROLL_CONDITIONS')
    if path:
        return checkpoint(Path(path), destination, after_input=after_input, settled_exit=settled_exit)


if __name__ == '__main__':
    active_check(Path(sys.argv[1]))
