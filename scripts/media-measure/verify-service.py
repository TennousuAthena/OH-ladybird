"""在主机回放 HAD-W32 服务快照，禁止调用实际设备传输。"""
import argparse
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from measure import service_snapshot
from volume import VolumeSession

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('volume', type=Path)
parser.add_argument('samples', type=Path)
parser.add_argument('--speed-volume', type=Path, help='19-before/speed-volume/volume 原始回执目录')
args = parser.parse_args()
policy = (args.volume / 'original-policy.txt').read_text()
routes = (args.volume / 'original-routes.txt').read_text()
full = (args.volume / 'preflight-full.txt').read_text()
original = service_snapshot(policy, routes)
assert original == service_snapshot(full, full)
assert (original['route'], original['level'], original['muted']) == ('SPEAKER', 11, False)
mute_line = '  - AudioStreamType: 1   streamMuteStatus: 0'
level_line = 'samplingAudioStreamTypeate: 1   volumeLevel: 11'
route_line = 'SPEAKER	AudioStreamType: MUSIC	VolumeValue: 11'
for bad_policy, bad_routes in [(policy.replace(mute_line, ''), routes),
                               (policy.replace(mute_line, mute_line + '\n' + mute_line), routes),
                               (policy.replace(mute_line, mute_line[:-1]+'2'), routes),
                               (policy.replace(level_line, level_line[:-1]), routes),
                               (policy, routes.replace(route_line, route_line[:-1])),
                               (policy, routes.replace(' - DeviceType: SPEAKER\tAudioStreamType: UNKNOWN\tVolumeValue: 11', '', 1))]:
    try:
        service_snapshot(bad_policy, bad_routes)
    except ValueError:
        pass
    else:
        raise AssertionError('无效快照通过')


class StopAfterMute(Exception):
    pass


def exercise(entry, initially_muted, directory, matrix=False, guarded=True):
    level, muted = 11, initially_muted
    keys = []
    guard_events = []
    refresh = 70916094
    load = runpy.run_path

    def guard_request(action, *, device, **fields):
        nonlocal refresh
        assert guarded and device == 'fixture'
        if action == 'restore-status':
            assert guard_events[-1:] == ['checkpoint']
            return {'aborted': False}
        if action == 'begin':
            assert not guard_events or guard_events[-1] == 'checkpoint'
            assert fields['command'] == ['uitest', 'uiInput', 'keyEvent', '22']
        elif action == 'end':
            assert guard_events[-1] == 'dispatch' and fields['sampling'] and not fields['defer']
            refresh += 100
        elif action == 'settle':
            assert guard_events[-1] == 'end'
            refresh += 1000
        elif action == 'checkpoint':
            assert guard_events[-1] == 'settle'
        else:
            raise AssertionError(action)
        guard_events.append(action)
        if action == 'settle':
            return {'pulses': [refresh-1000, refresh]}

    def load_fixture(path, *args, **kwargs):
        namespace = load(path, *args, **kwargs)
        if Path(path).resolve() == HERE.parent / 'input_guard.py':
            namespace['guarded_input'].__globals__['request'] = guard_request
            namespace['request'] = guard_request
        return namespace

    def transport(argv, **kwargs):
        nonlocal level, muted
        argv = list(map(str, argv))
        data = ''
        if len(argv) > 1 and Path(argv[1]).name == 'measure.py':
            assert '--reader' not in argv and '--volume-backend' in argv
            if matrix and '--browser' in argv:
                folder = Path(argv[argv.index('--output') + 1])
                folder.mkdir()
                (folder/'volume-session.json').write_text(json.dumps(dict(status='restored')))
                status = int(folder.name == 'ladybird-off-h264')
                missing = ['首帧与前后台模拟失败'] if status else []
                (folder/'summary.json').write_text(json.dumps(dict(missing=missing)))
                return subprocess.CompletedProcess(argv, status)
            with patch.object(sys, 'argv', argv[1:]):
                try:
                    runpy.run_path(argv[1], run_name='__main__')
                except SystemExit as result:
                    assert result.code == 0
        else:
            assert Path(argv[0]).name == 'hdc' and argv[1:3] == ['-t', 'fixture'], argv
            command = argv[3:]
            if command == ['shell', 'param get const.product.model']:
                data = 'HAD-W32'
            elif command == ['shell', 'date +%s%3N']:
                data = '1795593840188'
            elif command in (['shell', 'hidumper -s PowerManagerService -a -a'], ['shell', 'hidumper -s PowerManagerService -a -s']):
                data = chr(10).join(('Current State: AWAKE', 'ScreenOffTime: Timeout=-1ms', 'Last Screen Off: 23440592', f'Last Refresh: {refresh}'))
            elif command == ['shell', 'hidumper -s BatteryService -a -i']:
                data = chr(10).join(('pluggedType: 1', 'temperature: 275'))
            elif command == ['shell', 'hidumper -s DisplayPowerManagerService -a -a']:
                data = 'DeviceBrightness=68\nAuto Adjust Brightness: OFF'
            elif command == ['shell', 'hidumper -s AudioPolicyService -a -v']:
                data = policy.replace(' - MUSIC: 11', f' - MUSIC: {0 if muted else level}').replace(level_line, level_line[:-2]+str(level)).replace(mute_line, mute_line[:-1]+str(int(muted))).replace(' MUSIC: mute = 0', f' MUSIC: mute = {int(muted)}')
            elif command == ['shell', 'hidumper -s AudioPolicyService -a -d']:
                data = routes.replace(route_line, route_line[:-2]+str(level))
            elif command[0] == 'shell' and command[1].startswith('uitest uiInput keyEvent '):
                assert guard_events[-1:] == ['begin']
                guard_events.append('dispatch')
                key = int(command[1].split()[-1])
                keys.append(key)
                if key == 22:
                    muted = not muted
                else:
                    assert key in (16, 17)
                    level += 1 if key == 16 else -1
                    muted = level == 0
            elif command[0] == 'rport':
                assert guarded
                assert level == 11 and muted and keys == ([] if initially_muted else [22])
                if not matrix:
                    raise StopAfterMute
            elif command[:2] == ['fport', 'rm']:
                assert matrix
            else:
                assert command == ['fport', 'ls'], command
        return subprocess.CompletedProcess(argv, 0, data, '')

    argv = ['--volume-backend', 'service', '--device', 'fixture', '--output', str(directory)]
    script = HERE / entry
    try:
        with patch.dict(os.environ), patch('runpy.run_path', load_fixture), patch('subprocess.run', transport), patch('time.sleep'), patch.object(sys, 'argv', [str(script), *argv, '--samples', str(args.samples)]):
            if guarded:
                os.environ['OH_LADYBIRD_INPUT_GUARD'] = 'host-fixture'
            else:
                os.environ.pop('OH_LADYBIRD_INPUT_GUARD', None)
            if entry == 'suite.py':
                status = runpy.run_path(str(script))['main']()
                assert matrix and status == 1
            else:
                main = runpy.run_path(str(script))['main']
                with patch.dict(main.__globals__, preflight=lambda *args: None):
                    main(['run', *argv, '--ocr', sys.executable])
    except InterruptedError as error:
        assert not guarded and str(error) == 'HAD-W32 测量需要 run-input-guard.py'
        assert not keys and not guard_events and not (directory/'volume/volume-session.json').exists()
        return
    except StopAfterMute:
        assert guarded
        pass
    else:
        assert matrix
        rows = json.loads((directory/'results-summary.json').read_text())
        assert [row['status'] for row in rows] == [1] + [0]*8
        assert [(row['browser'], row['hardware'], row['codec']) for row in rows] == [
            (browser, hardware, codec) for codec in ('h264', 'hevc', 'av1')
            for browser, hardware in [('ladybird','off'), ('ladybird','on'), ('system',None)]]
    log = json.loads((directory/'volume/volume-session.json').read_text())
    assert log['status'] == 'restored' and log['silentState']['muted']
    assert log['original'] == json.loads((directory/'volume/restored.json').read_text())
    assert keys == ([] if initially_muted else [22, 22])
    assert guard_events == ['begin', 'dispatch', 'end', 'settle', 'checkpoint'] * len(keys)


def verify_recovery_failures(directory):
    value = original.copy()
    keys = []

    def press(code):
        keys.append(code)
        if code == '17':
            value.update(service_snapshot(policy.replace(' - MUSIC: 11', ' - MUSIC: 10').replace(level_line, level_line[:-2]+'10'),
                                          routes.replace(route_line, route_line[:-2]+'10')))
            raise TimeoutError('模拟按键已生效但回执丢失')
        assert code == '16'
        value.update(original)

    session = VolumeSession(directory, 'fixture', lambda label: value.copy(), press)
    with patch('time.sleep'):
        try:
            session.begin('levels')
        except TimeoutError:
            pass
        else:
            raise AssertionError('丢失回执时未报告失败')
        assert keys == ['17', '16'] and session.record['status'] == 'restored'
        session.store('key-verified')
        value.update(service_snapshot(policy, routes.replace('UNKNOWN\tVolumeValue: 7', 'UNKNOWN\tVolumeValue: 6', 1)))
        try:
            session.restore()
        except RuntimeError as error:
            assert '其他按键关联流' in str(error)
        else:
            raise AssertionError('忽略了其他流的变化')
        assert keys == ['17', '16']


def replay_speed_volume(source, temp):
    def read(label):
        return service_snapshot((source / (label + '-policy.txt')).read_text(), (source / (label + '-routes.txt')).read_text())

    baseline = read('original')
    silent = read('manual-before')
    assert baseline == read('manual-restored') == read('manual-confirmed')
    assert baseline['route'] == silent['route'] == 'SPEAKER' and baseline['deviceId'] == silent['deviceId'] == 1
    assert baseline['level'] == silent['level'] == 11 and not baseline['muted'] and silent['muted']
    assert baseline['streamLevels']['MUSIC'] == '11' and silent['streamLevels']['MUSIC'] == '0'
    for label in ('volume-227601ccd2b446de9b4e927b02fe7cab', 'volume-8bc5b7b461e9446b81d2ccbd2f4c0086', 'volume-f3f8ebb84d0941c0a27a509c1995e7a6'):
        assert read(label) == silent

    policy = (source / 'manual-before-policy.txt').read_text()
    routes = (source / 'manual-before-routes.txt').read_text()
    for bad_policy, bad_routes in ((policy.replace(' MUSIC: mute = 1', ' MUSIC: mute = 0'), routes),
                                   (policy.replace('1   streamMuteStatus: 1', '1   streamMuteStatus: 0'), routes),
                                   (policy.replace(' - MUSIC: 0', ' - MUSIC: 3'), routes),
                                   (policy.replace(' MUSIC: mute = 1', ' MUSIC: mute = 0').replace('1   streamMuteStatus: 1', '1   streamMuteStatus: 0'), routes),
                                   (policy, routes.replace(route_line, route_line[:-2]+'10'))):
        try:
            service_snapshot(bad_policy, bad_routes)
        except ValueError:
            continue
        raise AssertionError('接受了矛盾的静音读数')

    keys = []
    def toggle(key):
        assert key == '22'
        keys.append(key)

    actual = json.loads((source / 'volume-session.json').read_text())
    assert actual['original'] == baseline and actual['keys'][0]['code'] == 22
    session = VolumeSession(temp, actual['device'], lambda label: baseline if keys else silent, toggle)
    session.record = dict(actual, keys=[dict(code=22, before=baseline)])
    session.store('key-pending')
    with patch('time.sleep'):
        session.restore()
        session.restore()
    assert keys == ['22'] and session.record['status'] == 'restored'


with TemporaryDirectory() as workspace:
    if args.speed_volume:
        with TemporaryDirectory() as journal:
            replay_speed_volume(args.speed_volume, journal)
    verify_recovery_failures(workspace)
    exercise('suite.py', False, Path(workspace)/'matrix', matrix=True)
    for entry in ('suite.py', 'quiet-browserbench.py'):
        exercise(entry, False, Path(workspace)/(entry+'-unguarded'), guarded=False)
        for muted in (False, True):
            exercise(entry, muted, Path(workspace) / (entry + str(muted)))
print('服务回放通过。两入口均在缺守卫时拒绝；带守卫时核对按键登记、MUSIC 静音与恢复，九项调度符合预期。')
