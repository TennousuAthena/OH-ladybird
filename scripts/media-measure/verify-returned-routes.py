"""只读回放 #33 音频交还和 #36 播放门槛。"""
import json
import shlex
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from measure import PlaybackBlocked, Timeline, require_quiet_playback, run, service_snapshot


def reject(error, operation, *args):
    try:
        operation(*args)
    except error:
        return
    raise AssertionError('本应拒绝的输入通过')


holder = Path(sys.argv[1])
live = holder / 'live'
returned = holder / 'resume33/batch-end-33'
policy, routes, streams = [(returned / ('returned-' + name + '.txt')).read_text() for name in ('volume', 'routes', 'streams')]
before = service_snapshot((live / 'entry-volume.txt').read_text(), (live / 'entry-routes.txt').read_text())
assert before == json.loads((live / 'before-volume.json').read_text())
after = service_snapshot(policy, routes, streams)
assert (after['route'], after['deviceId'], after['level'], after['muted']) == ('SPEAKER', 1, 11, False)
assert [item['name'] for item in after['availableOutputs']] == ['BLUETOOTH_A2DP', 'BLUETOOTH_SCO', 'SPEAKER']
old = Counter(map(tuple, before['deviceLevels']))
new = Counter(map(tuple, after['deviceLevels']))
added = Counter(row[0] for row in (new - old).elements())
assert not old - new and added == {'BLUETOOTH_SCO': 26, 'BLUETOOTH_A2DP': 13, 'BT_SPP': 13}
assert {key for key in after if after[key] != before.get(key)} == {'availableOutputs', 'deviceLevels'}
for changed in ('', streams.replace('deviceType : 2', 'deviceType : 7'), streams.replace('stream size : 1', 'stream size : 0'),
                streams.replace('streamUsage : 1', 'streamUsage : 2')):
    reject(ValueError, service_snapshot, policy, routes, changed)
for changed in (routes.replace('device type:8', 'device type:2'), routes.replace('device id:8', 'device id:1'),
                routes.replace('3 output Devices', '2 output Devices')):
    reject(ValueError, service_snapshot, policy, changed, streams)
quiet = service_snapshot((live / 'silent-volume.txt').read_text(), (live / 'silent-routes.txt').read_text())
require_quiet_playback(quiet)
reject(PlaybackBlocked, require_quiet_playback, before)
reject(PlaybackBlocked, require_quiet_playback, service_snapshot((live / 'silent-volume.txt').read_text(), routes, streams))

with TemporaryDirectory() as temp:
    folder = Path(temp) / 'probe'
    args = SimpleNamespace(device='fixture', hdc='offline', action='measure', volume_backend='service',
                           policy_arg='-v', routes_arg='-d', output=folder)
    replies = {'param get const.product.model': 'HAD-W32', 'hidumper -s AudioPolicyService -a -v': policy,
               'hidumper -s AudioPolicyService -a -d': routes, 'hidumper -s AudioPolicyService -a -s': streams}
    with patch.object(Timeline, 'run', side_effect=lambda argv, **kw: SimpleNamespace(stdout=replies[argv[-1]], stderr='')):
        reject(PlaybackBlocked, run, args)
    assert json.loads((folder / 'original.json').read_text()) == after
    assert not (folder / 'volume-session.json').exists()
    for suffix, expect in [('policy', policy), ('routes', routes), ('streams', streams), ('routes-confirm', routes)]:
        assert (folder / ('original-' + suffix + '.txt')).read_text() == expect.strip()
    args.output = Path(temp) / 'switch'
    route_reads = iter([routes, (live / 'entry-routes.txt').read_text()])

    def switched(argv, **kwargs):
        cmd = argv[-1]
        return SimpleNamespace(stdout=next(route_reads) if cmd.endswith(' -d') else replies[cmd], stderr='')

    with patch.object(Timeline, 'run', side_effect=switched):
        reject(ValueError, run, args)
    assert not (args.output / 'volume-session.json').exists()

    args.output = Path(temp) / 'during-playback'
    args.results = Path(temp)
    args.browser = 'system'
    args.page = 'http://fixture/media.html'
    args.source = 'fixture.mp4'
    args.codec_service = None
    events = []
    quiet_policy = (live / 'silent-volume.txt').read_text()
    single_routes = (live / 'entry-routes.txt').read_text()
    bundle = 'com.huawei.hmos.browser'

    def playback(argv, **kwargs):
        cmd = argv[-1]
        events.append(cmd)
        playing = 'uitest uiInput click 50 50' in events and events[-1] != 'aa force-stop ' + bundle
        muted = events.count('uitest uiInput keyEvent 22') == 1
        if cmd.startswith('date +%s%3N && aa start'):
            url = shlex.split(cmd)[-1]
            ready = parse_qs(urlsplit(url).query)['ready'][0]
            (args.results / (ready + '.json')).write_text(json.dumps(dict(url=url, runId=ready)))
            reply = '1000'
        elif cmd.endswith('AudioPolicyService -a -d'):
            reply = routes if playing and events.count('aa force-stop ' + bundle) == 1 else single_routes
        elif cmd.endswith('AudioPolicyService -a -v'):
            reply = quiet_policy if muted else policy
        else:
            reply = {**replies, 'uitest uiInput keyEvent 22': '', 'aa force-stop '+bundle: '',
                     'pidof '+bundle+' || true': '', 'pidof '+bundle: '12', 'hidumper -ls': '',
                     'hidumper -s RenderService -a RSTree': '', "date '+%m-%d %H:%M:%S.%3N'": 'time',
                     'hidumper -s WindowManagerService -a -a': 'Focus window: 7\nbrowser0 0 12 7 [0 0 100 100]',
                     'uitest uiInput click 50 50': ''}[cmd]
        return SimpleNamespace(stdout=reply, stderr='')

    with (patch.object(Timeline, 'run', side_effect=playback), patch('measure.time.sleep'),
          patch('measure.subprocess.Popen') as trace, patch.dict('os.environ', clear=True)):
        trace.return_value.wait.return_value = 0
        reject(PlaybackBlocked, run, args)
    assert events.count('aa force-stop '+bundle) == 2
    click = events.index('uitest uiInput click 50 50')
    stop = events.index('aa force-stop '+bundle, click)
    assert all(command.startswith('hidumper -s AudioPolicyService') for command in events[click+1:stop])
    assert events.count('uitest uiInput keyEvent 22') == 2 and events.index('uitest uiInput keyEvent 22', click) > stop
    assert json.loads((args.output/'volume-session.json').read_text())['status'] == 'restored'
    assert list(args.output.glob('playback-*-routes.txt')) and (args.output/(bundle+'-after-stop-policy.txt')).is_file()

print(json.dumps(dict(active=after['route'], id=after['deviceId'], level=after['level'], muted=after['muted'],
                      available=after['availableOutputs'], deviceRows=[old.total(), new.total()], added=added,
                      removed=0, fullTableEqual=False, playbackAuthorized=False), ensure_ascii=False, indent=2))
