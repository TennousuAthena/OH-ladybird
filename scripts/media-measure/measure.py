#!/usr/bin/env python3
import argparse
import json
import os
import re
import runpy
import shlex
import signal
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode
from volume import VolumeSession
from decoder import output_instances, read_decoder_log, service_instances

HERE = Path(__file__).resolve().parent
Timeline = runpy.run_path(str(HERE.parent / 'command_timing.py'))['Timeline']
BROWSERS = [('moe.kiwi.ladybird', 'QAbility'), ('com.huawei.hmos.browser', 'MainAbility')]


def one(pattern, contents):
    matches = re.findall(pattern, contents, re.M)
    if len(matches) != 1:
        raise ValueError(f'{pattern} 匹配数为 {len(matches)}')
    return matches[0]


def local_outputs(routes):
    output = one(r'^Output local Devices:\n((?s:.*?))^Input distributed Devices:', routes)
    count = int(one(r'^- (\d+) output Devices \(s\) available$', output))
    pattern = (r'^  - device name:(\w+)\n  - device type:(\d+)\n'
               r'  - device id:(\d+)\n  - device role:2$')
    devices = sorted((name, int(kind), int(identity)) for name, kind, identity in re.findall(pattern, output, re.M))
    if not count or len(devices) != count or len({device[2] for device in devices}) != count:
        raise ValueError('本地输出设备清单不完整或身份重复')
    one(r'^Output distributed Devices:\n- (0) output Devices \(s\) available$', routes)
    return devices


def route_snapshot(routes, streams=None):
    route = one(r'^Highest priority output device: (\w+)\s*$', routes)
    routed = int(one(r'^ - DeviceType: ' + re.escape(route) + r'\s+AudioStreamType: MUSIC\s+VolumeValue: (\d+)\s*$', routes))
    devices = local_outputs(routes)
    selected = [device for device in devices if device[0] == route]
    if len(selected) != 1:
        raise ValueError('优先输出身份不唯一')
    _, kind, identity = selected[0]
    value = dict(route=route, deviceId=identity, level=routed)
    if len(devices) > 1:
        renderer = one(r'^AudioRenderer stream:\n((?s:.*?))^AudioCapturer stream:', streams or '')
        one(r'^ - audiorenderer stream size : (1)$', renderer)
        one(r'^ - streamUsage : (1)$', renderer)
        if int(one(r'^ - deviceType : (\d+)$', renderer)) != kind or sum(d[1] == kind for d in devices) != 1:
            raise ValueError('媒体渲染流不能确认唯一优先输出')
        value['availableOutputs'] = [dict(name=name, type=kind, id=identity) for name, kind, identity in devices]
    return value


def snapshot(policy, routes):
    value = route_snapshot(routes)
    effective = int(one(r'^ - MUSIC: (\d+)\s*$', policy))
    if effective != value['level'] and (effective or one(r'^ MUSIC: mute = ([01])\s+minLevel', policy) != '1'):
        raise ValueError('路由音量与流音量不一致')
    return value


def service_snapshot(policy, routes, streams=None):
    value = route_snapshot(routes, streams)

    def section(contents, title):
        return one(r'^' + re.escape(title) + r'\n((?:[ \t][^\n]*(?:\n|$))+)', contents)

    def rows(lines, pattern):
        result = []
        for line in lines:
            match = re.fullmatch(pattern, line.strip())
            if not match:
                raise ValueError('无法解析音量表记录 ' + line)
            result.append(list(match.groups()))
        return result

    def mapping(records):
        if not records or len(dict(records)) != len(records):
            raise ValueError('流记录缺失或重复')
        return dict(records)

    names = section(policy, 'Stream Volumes:').splitlines()
    if names[0].strip() != '[StreamName]: [Volume]':
        raise ValueError('缺少命名流表头')
    levels = mapping(rows(names[1:], r'- (\w+): (\d+)'))
    safe = section(policy, 'SafeVolume info:')
    entries = safe.splitlines()
    numeric = mapping(rows([line for line in entries if 'volumeLevel' in line or 'samplingAudioStreamTypeate' in line],
                           r'- (?:samplingAudioStreamTypeate|AudioStreamType): (\d+)\s+volumeLevel: (\d+)'))
    mutes = mapping(rows([line for line in entries if 'streamMuteStatus' in line],
                         r'- AudioStreamType: (\d+)\s+streamMuteStatus: ([01])'))
    devices = sorted(rows(section(routes, 'Volume Info for all devices:').splitlines(),
                          r'- DeviceType: (\w+)\s+AudioStreamType: (\w+)\s+VolumeValue: (\d+)'))
    required_names = {'VOICE_CALL', 'MUSIC', 'RING', 'VOICE_ASSISTANT', 'SYSTEM', 'WAKEUP', 'VOICE_COMMUNICATION', 'CAMCORDER'}
    required_types = {'0', '1', '2', '4', '5', '6', '7', '12', '18'}
    required_routes = {'MUSIC', 'RING', 'SYSTEM', 'NOTIFICATION', 'ALARM', 'DTMF', 'VOICE_CALL', 'VOICE_ASSISTANT',
                       'ACCESSIBILITY', 'ULTRASONIC', 'WAKEUP'}
    if not required_names.issubset(levels) or not required_types.issubset(numeric):
        raise ValueError('HAD-W32 流快照不完整')
    inputs = one(r'^Highest priority input device: (\w+)\s*$', routes)
    available = {device['name'] for device in value.get('availableOutputs', [])}
    for device in {inputs, value['route']} | available | {row[0] for row in devices}:
        streams = [row[1] for row in devices if row[0] == device]
        if not required_routes.issubset(streams) or streams.count('UNKNOWN') < 2:
            raise ValueError('HAD-W32 设备流表不完整 ' + device)
    routed = [row[2] for row in devices if row[:2] == [value['route'], 'MUSIC']]
    named_mute = one(r'^ MUSIC: mute = ([01])\s+minLevel', policy)
    if (numeric.keys() != mutes.keys() or '1' not in numeric or int(numeric['1']) != value['level']
            or named_mute != mutes['1'] or routed != [numeric['1']]
            or (levels['MUSIC'] != numeric['1'] and (named_mute != '1' or levels['MUSIC'] != '0'))):
        raise ValueError('MUSIC 命名音量、数值流、静音位或输出路由读数不一致')
    value.update(muted=mutes['1'] == '1', streamLevels=levels, numericLevels=numeric, streamMutes=mutes,
                 deviceLevels=devices, ringerMode=one(r'^  - ringerMode: (\d+)\s*$', safe))
    return value


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


class PlaybackBlocked(Exception):
    pass


def require_speaker(value):
    if value['route'] != 'SPEAKER' or value.get('availableOutputs'):
        raise PlaybackBlocked('仅允许单一 SPEAKER 进入测量，多输出快照仅归档，禁止发键或播放')


def require_quiet_playback(value):
    require_speaker(value)
    if (value['muted'] is not True or value['streamMutes'].get('1') != '1'
            or value['streamLevels'].get('MUSIC') != '0'):
        raise PlaybackBlocked('单一 SPEAKER 的 MUSIC 静音位和有效音量零未同时证实')


def first_frame(trace, nodes, epoch_ms):
    contents = trace.read_text(errors='replace')
    if re.search(r'LOST\s+\d+\s+EVENTS', contents, re.I):
        raise ValueError('系统轨迹丢失事件')
    stamp, epoch = one(r'(\d+\.\d+): tracing_mark_write: trace_event_clock_sync: realtime_ts=(\d+)', contents)
    start = float(stamp) + (epoch_ms - int(epoch)) / 1000
    earliest = re.search(r'(\d+\.\d+): tracing_mark_write:', contents)
    if not earliest or not float(earliest[1]) < start < float(stamp):
        raise ValueError('启动不在系统轨迹范围内')
    alternatives = '|'.join(str(node) for node in nodes)
    target = re.search(r'(\d+\.\d+): tracing_mark_write: [^\n]*?surfaceHandler\(id: (' + alternatives + r')\) AcquireBuffer success[^\n]*?acquireTimeStamp = (\d+)', contents)
    if not target or float(target[1]) < start:
        raise ValueError('首个应用缓冲区缺失或早于冷启动')
    analyze = runpy.run_path(str(HERE.parent / 'analyze-present-fences.py'))['analyze']
    node = int(target[2])
    frames = analyze(trace, node)['frames']
    if not frames or frames[0]['acquireNs'] != int(target[3]) or frames[0]['waitEndSeconds'] < float(target[1]):
        raise ValueError('首个缓冲区缺少对应的显示栅栏')
    return dict(node=node, startTraceSeconds=start, first=frames[0],
                ms=round((frames[0]['waitEndSeconds'] - start) * 1000, 2))


def run(args):
    guard = runpy.run_path(str(HERE.parent / 'input_guard.py'))
    directory = args.output
    if args.action != 'restore':
        directory.mkdir(parents=True, exist_ok=False)
    prefix = [args.hdc, '-t', args.device, 'shell']
    timeline = Timeline(directory, args.device)

    def command(script):
        reply = timeline.run([*prefix, script], timeout=30)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout.strip()

    def shell(*words):
        return command(shlex.join(words))

    service_volume = getattr(args, 'volume_backend', 'sdk') == 'service'

    def state(label):
        policy = shell('hidumper', '-s', 'AudioPolicyService', '-a', args.policy_arg)
        routes = shell('hidumper', '-s', 'AudioPolicyService', '-a', args.routes_arg)
        (directory / (label + '-policy.txt')).write_text(policy)
        (directory / (label + '-routes.txt')).write_text(routes)
        if service_volume:
            streams = None
            if len(local_outputs(routes)) > 1:
                streams = shell('hidumper', '-s', 'AudioPolicyService', '-a', '-s')
                (directory / (label + '-streams.txt')).write_text(streams)
            value = service_snapshot(policy, routes, streams)
            if streams is not None:
                confirm = shell('hidumper', '-s', 'AudioPolicyService', '-a', args.routes_arg)
                (directory / (label + '-routes-confirm.txt')).write_text(confirm)
                if value != service_snapshot(policy, confirm, streams):
                    raise ValueError('渲染流采样前后输出或音量表发生变化')
            save(directory / (label + '.json'), value)
            require_speaker(value)
            return value
        if 'Output local Devices:' in routes and len(local_outputs(routes)) != 1:
            raise PlaybackBlocked('SDK 测量拒绝多输出，请用服务快照归档')
        try:
            value = snapshot(policy, routes)
        except (ValueError, IndexError):
            policy = shell('hidumper', '-s', 'AudioPolicyService')
            (directory / (label + '-full.txt')).write_text(policy)
            value = snapshot(policy, policy)
            if 'Output local Devices:' in routes and local_outputs(routes) != local_outputs(policy):
                raise PlaybackBlocked('SDK 两次输出读取之间发生切换')
        native = json.loads(shell(args.reader))
        if native['level'] != value['level'] or type(native['muted']) is not bool:
            raise ValueError('SDK 回读与服务不一致')
        value['muted'] = native['muted']
        levels = re.findall(r'^ - ([A-Z_]+): (\d+)\s*$', policy, re.M)
        mutes = re.findall(r'AudioStreamType: (\d+)\s+streamMuteStatus: ([01])', policy)
        if len(levels) != len(dict(levels)) or not mutes or len(mutes) != len(dict(mutes)):
            raise ValueError('服务流快照不完整或有歧义')
        value.update(streamLevels=dict(levels), streamMutes=dict(mutes), ringerMode=one(r'^\s*- ringerMode: (\d+)', policy))
        save(directory / (label + '.json'), value)
        require_speaker(value)
        return value

    @contextmanager
    def trace(path, duration, tags):
        with path.open('w') as output:
            try:
                proc = subprocess.Popen([*prefix, f'hitrace --text -b 65536 -t {duration} {tags}'], stdout=output, stderr=output)
            except OSError as error:
                path.with_suffix('.trace-error.txt').write_text(str(error))
                yield
                return
            try:
                time.sleep(1)
                yield
            except PlaybackBlocked:
                proc.kill()
                raise
            finally:
                try:
                    if proc.wait(timeout=duration + 15):
                        path.with_suffix('.trace-error.txt').write_text('HiTrace 采集失败')
                except subprocess.TimeoutExpired as error:
                    proc.kill()
                    proc.wait()
                    path.with_suffix('.trace-error.txt').write_text(str(error))

    if shell('param', 'get', 'const.product.model') != 'HAD-W32':
        raise ValueError('设备型号不匹配')
    if args.action == 'mute':
        guard['require_measurement_guard']('HAD-W32')
        shell('date', '+%s%3N')
    def toggle_mute(key):
        if key != '22':
            raise RuntimeError('音量状态无法用静音键还原，请核查恢复记录')
        words = ('uitest', 'uiInput', 'keyEvent', key)
        if session.restoring and os.environ.get('OH_LADYBIRD_INPUT_GUARD') and guard['request']('restore-status', device=args.device)['aborted']:
            return shell(*words)
        guard['guarded_input'](lambda: shell(*words), args.device, words,
                               power=lambda: shell('hidumper','-s','PowerManagerService','-a','-s'))

    session = VolumeSession(directory, args.device, state, toggle_mute)
    if args.action == 'restore':
        original = json.loads(session.path.read_text())['original']
        if ('numericLevels' in original) != service_volume:
            raise ValueError('恢复必须使用原会话音量后端')
        session.restore()
        return 0
    if getattr(args, 'volume_parent', None):
        parent = json.loads(args.volume_parent.read_text())
        if parent['device'] != args.device or parent['status'] != 'silent' or state('parent-check') != parent['silentState']:
            raise RuntimeError('主会话静音状态或路由已改变')
    if args.action == 'check':
        if not args.volume_parent:
            raise ValueError('静音核验需要原会话日志')
        require_quiet_playback(parent['silentState'])
        return 0
    session.begin('toggle')
    if args.action == 'mute':
        try:
            require_quiet_playback(session.record['silentState'])
        except PlaybackBlocked:
            session.restore()
            raise
        return 0
    missing = []
    measurements = {}

    def silent(label):
        try:
            value = state(label)
            require_quiet_playback(value)
            if value != session.record['silentState']:
                raise PlaybackBlocked('播放期间输出身份或音量表变化')
        except (ValueError, IndexError, OSError, RuntimeError, subprocess.SubprocessError) as error:
            raise PlaybackBlocked('播放期间无法确认静音状态') from error

    def receipt(key, url, wait, playing=False):
        path = args.results / (key + '.json')
        deadline = time.monotonic() + wait
        next_check = 0
        while not path.exists() and time.monotonic() < deadline:
            if playing and time.monotonic() >= next_check:
                silent('playback-' + uuid.uuid4().hex)
                next_check = time.monotonic() + 1
            time.sleep(.15)
        if playing:
            silent('playback-' + key)
        value = json.loads(path.read_text())
        if value['runId'] != key or value['url'] != url:
            raise ValueError('回传与本次 URL 不符')
        return value

    try:
        for bundle, ability in BROWSERS:
            if args.browser != 'both' and (ability == 'QAbility') != (args.browser == 'ladybird'):
                continue
            dest = directory / bundle
            dest.mkdir()
            silent(bundle + '-before')
            run_id, start_id, ready_id, seek_id = (uuid.uuid4().hex for _ in range(4))
            url = args.page + '?' + urlencode(dict(run=run_id, start=start_id, ready=ready_id, seek=seek_id, src=args.source))
            start = ['aa', 'start', '-b', bundle, '-a', ability]
            if ability == 'QAbility':
                options = ['--diagnostic-run-id=' + run_id]
                if args.hardware:
                    options.append('--performance-hardware-video=' + args.hardware)
                start += ['-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([*options, url])]
            else:
                start += ['-A', 'ohos.want.action.viewData', '-U', url]
            save(dest / 'launch.json', dict(bundle=bundle, url=url, argv=start))
            shell('aa', 'force-stop', bundle)
            for _ in range(30):
                if not command(f'pidof {bundle} || true'):
                    break
                time.sleep(.1)
            else:
                raise RuntimeError('旧进程仍在')
            try:
                log_start = shell('date', '+%m-%d %H:%M:%S.%3N')
                with trace(dest / 'startup.trace', 12, 'graphic window'):
                    launch = command('date +%s%3N && ' + shlex.join(start))
                    (dest / 'launch.txt').write_text(launch)
                    epoch_text = launch.splitlines()[:1]
                pid = int(shell('pidof', bundle))
                root = bundle.rsplit('.', 1)[1] + '0'
                try:
                    if not epoch_text or not epoch_text[0].isdecimal():
                        raise ValueError('首帧缺少启动时间戳')
                    epoch = int(epoch_text[0])
                    if (dest / 'startup.trace-error.txt').exists():
                        raise ValueError('启动 HiTrace 采集失败')
                    tree = shell('hidumper', '-s', 'RenderService', '-a', 'RSTree')
                    (dest / 'tree.txt').write_text(tree)
                    content = 'Surface' if ability == 'QAbility' else 'RosenWeb'
                    nodes = re.findall(r'SURFACE_NODE\[(\d+)\], hasRenderNode: 1, [^\n]*?Name \[(?:' + root + '|' + content + r')\], hasConsumer: 1', tree)
                    owned = {int(item) for item in nodes if int(item) >> 32 == pid}
                    if not owned:
                        raise ValueError('渲染树没有目标应用表面')
                    frame = first_frame(dest / 'startup.trace', owned, epoch)
                except (ValueError, IndexError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                    frame = dict(error=str(error))
                save(dest / 'first-frame.json', frame)
                if ability == 'QAbility':
                    report = dest / 'browser-loader-report.json'
                    subprocess.run([args.hdc, '-t', args.device, 'file', 'recv', '-b', bundle,
                                             '/data/storage/el2/base/files/browser-loader-report.json', str(report)], capture_output=True, check=True)
                    settings = json.loads(report.read_text())
                    if settings.get('diagnosticRunId') != run_id or str(settings.get('pid')) != str(pid):
                        raise ValueError('浏览器设置报告与冷启动身份不符')
                    active = settings.get('performanceOptionsActive', {}).get('hardwareVideoDecode')
                    if type(active) is not bool or (args.hardware and active != (args.hardware == 'on')):
                        raise ValueError('0046 硬解开关与本轮预期不符')
                    if args.hardware and (settings.get('hardwareVideoDecodeCommandLineOverride') is not active or settings.get('performanceOptionsRequested', {}).get('hardwareVideoDecode') is not active):
                        raise ValueError('0046 启动覆盖回执不匹配')
                service = None
                if ability != 'QAbility':
                    try:
                        listing = shell('hidumper', '-ls')
                    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                        listing = ''
                        (dest / 'services-error.txt').write_text(str(error))
                    (dest / 'services.txt').write_text(listing)
                    names = set(re.findall(r'\b\w*(?:AVCodec|CodecServer|CodecService)\w*\b', listing, re.I))
                    if args.codec_service or len(names) == 1:
                        service = args.codec_service or names.pop()
                def codec_dump(label):
                    if not service:
                        return ''
                    try:
                        data = shell('hidumper', '-s', service)
                    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
                        (dest / (label + '-error.txt')).write_text(str(error))
                        return ''
                    (dest / (label + '.txt')).write_text(data)
                    return data
                receipt(ready_id, url, 20)
                with trace(dest / 'audio.trace', 32, 'zaudio'):
                    windows = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
                    (dest / 'focused-window.txt').write_text(windows)
                    focus = one(r'^Focus window: (\d+)', windows)
                    rect, = [line.split('[', 1)[1].split(']')[0].split() for line in windows.splitlines()
                             if line.startswith(root + ' ') and line.split()[2:4] == [str(pid), focus]]
                    left, top, width, height = map(int, rect)
                    save(dest / 'screen-rect.json', [left, top, width, height])
                    silent(bundle + '-play')
                    play = ('uitest', 'uiInput', 'click', str(left + width // 2), str(top + height // 2))
                    guard['guarded_input'](lambda: shell(*play), args.device, play, target=pid,
                                           power=lambda: shell('hidumper','-s','PowerManagerService','-a','-s'))
                    receipt(start_id, url, 16, playing=True)
                    def family(label):
                        table = shell('ps', '-A', '-o', 'PID,PPID,UID,NAME')
                        (dest / (label + '.txt')).write_text(table)
                        classify = runpy.run_path(str(HERE.parent / 'collect-browser-pss.py'))['processes']
                        return classify(table, bundle)
                    initial = family('processes-start')
                    first_dump = codec_dump('codec-before')
                    audio_begin = int(shell('date', '+%s%3N'))
                    def counters(label):
                        paths = ' '.join(f'/proc/{owner}/stat' for owner in initial)
                        data = command(f'cat {paths} && head -1 /proc/stat')
                        (dest / (label + '.txt')).write_text(data)
                        *rows, cpu = data.splitlines()
                        counts = {}
                        for row in rows:
                            owner = int(row.split(' ', 1)[0])
                            fields = row.rsplit(')', 1)[1].split()
                            counts[owner] = (int(fields[19]), int(fields[11]) + int(fields[12]))
                        if counts.keys() != initial.keys() or cpu.split()[0] != 'cpu':
                            raise ValueError('CPU 采样缺进程或系统总量')
                        return counts, sum(map(int, cpu.split()[1:9]))
                    cpu = {}
                    def sample_cpu(label):
                        silent(bundle + '-' + label)
                        try:
                            return counters(label)
                        except (ValueError, IndexError, OSError, RuntimeError, subprocess.SubprocessError) as error:
                            cpu['error'] = label + ': ' + str(error)
                            return None
                    before = sample_cpu('cpu-start')
                    for sample in range(4):
                        time.sleep(1)
                        silent(bundle + '-playing-' + str(sample))
                    after = sample_cpu('cpu-end')
                    audio_end = int(shell('date', '+%s%3N'))
                    last_dump = codec_dump('codec-after')
                    final = family('processes-end')
                    owners = {owner for owner in initial if initial[owner] == final.get(owner)}
                    try:
                        if before is None or after is None:
                            raise ValueError(cpu['error'])
                        if (args.results / (seek_id + '.json')).exists() or (args.results / (run_id + '.json')).exists():
                            raise ValueError('CPU 窗口已超出播放区间')
                        if final != initial or after[1] <= before[1] or any(before[0][owner][0] != after[0][owner][0] or before[0][owner][1] > after[0][owner][1] for owner in initial):
                            raise ValueError('CPU 样本无效')
                        cpu['cpuPercentOfDevice'] = {owner: 100 * (after[0][owner][1] - before[0][owner][1]) / (after[1] - before[1]) for owner in initial}
                        cpu['browserCpuPercentOfDevice'] = sum(cpu['cpuPercentOfDevice'].values())
                    except ValueError as error:
                        cpu['error'] = str(error)
                        missing.append(bundle + ': ' + str(error))
                    save(dest / 'cpu.json', cpu)
                    result = {}
                    seek = {}
                    try:
                        seek = receipt(seek_id, url, 20, playing=True)
                        save(dest / 'seek.json', seek)
                        if abs(seek['landed'] - 16) > .5 or seek['steadyEnd'] < 5:
                            raise ValueError('播放进度或 seek 落点不匹配')
                        home = ('uitest', 'uiInput', 'keyEvent', '1')
                        guard['guarded_input'](lambda: shell(*home), args.device, home)
                        time.sleep(2)
                        silent(bundle + '-background')
                        (dest / 'background-windows.txt').write_text(shell('hidumper', '-s', 'WindowManagerService', '-a', '-a'))
                        shell('aa', 'start', '-b', bundle, '-a', ability)
                        result = receipt(run_id, url, 24, playing=True)
                        if result.get('error'):
                            raise ValueError(result['error'])
                        states = [item['state'] for item in result['visibility']]
                        if 'hidden' not in states or states[-1] != 'visible' or result['end'] <= result['resumedAt'] or shell('pidof', bundle) != str(pid):
                            missing.append(bundle + ': 未验证同页前后台恢复播放')
                    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
                        result['error'] = str(error)
                        missing.append(bundle + ': seek/前后台 ' + str(error))
                    result['uiPid'] = pid
                    if 'error' not in cpu:
                        result.update(cpu)
                    save(dest / 'media.json', result)
                log_end = shell('date', '+%m-%d %H:%M:%S.%3N')
                diagnostics = {}
                if ability == 'QAbility':
                    native_log = dest / 'browser-startup.log'
                    decoder_log, diagnostics['queries'] = read_decoder_log(prefix, dest)
                    (dest / 'decoder.hilog').write_text(decoder_log)
                    media_owners = {}
                    try:
                        subprocess.run([args.hdc, '-t', args.device, 'file', 'recv', '-b', bundle,
                                        '/data/storage/el2/base/files/browser-startup.log', str(native_log)], capture_output=True, check=True, timeout=30)
                        for line in native_log.read_text(errors='replace').splitlines():
                            if 'OHLadybird.NativeReady ' not in line:
                                continue
                            item = json.loads(line.split('OHLadybird.NativeReady ', 1)[1])
                            owner = item.get('pid')
                            if (item.get('role') == 'MediaServer' and item.get('parentPid') == pid and owner in owners
                                    and item.get('uid') == initial[owner][1] and item.get('startupTokenVerified') is True):
                                media_owners[owner] = item['uid']
                    except (ValueError, OSError, subprocess.SubprocessError) as error:
                        diagnostics['identityError'] = str(error)
                    diagnostics.update(mediaServiceUids=media_owners, privatePlaceholders=decoder_log.lower().count('<private>'))
                    instances = output_instances(decoder_log, media_owners, log_start, log_end)
                else:
                    diagnostics.update(service=service, privatePlaceholders=(first_dump + last_dump).lower().count('<private>'))
                    earlier = service_instances(first_dump, owners, args.codec)
                    later = service_instances(last_dump, owners, args.codec)
                    instances = [dict(pid=owner, id=number, decoder=name, output=later[key]-earlier[key])
                                 for key in earlier.keys() & later.keys() for owner, number, name in [key]
                                 if later[key] > earlier[key]]
                evidence = [row['decoder'] for row in instances if row['output'] > 0]
                if not evidence:
                    observed = 'unverified'
                elif ability != 'QAbility':
                    observed = 'system-video-decoder'
                elif all(name.endswith('_ohcodec') for name in evidence):
                    observed = 'ohcodec'
                elif any(name.endswith('_ohcodec') for name in evidence):
                    observed = 'mixed-output'
                else:
                    observed = 'software-output' if set(evidence) <= {'av1', 'libdav1d', 'libaom-av1', 'hevc', 'h264'} else 'other-decoder'
                save(dest / 'decoder.json', dict(start=log_start, end=log_end, instances=instances, producing=evidence, path=observed,
                                                 diagnostics=diagnostics, ohcodecOutputObserved=any(name.endswith('_ohcodec') for name in evidence)))
                if not evidence:
                    missing.append(bundle + ': 缺少可归属的解码器出帧证据')
                elif args.hardware and args.codec:
                    expected = args.codec + ('_ohcodec' if args.hardware == 'on' and args.codec != 'av1' else '')
                    if (args.codec != 'av1' and set(evidence) != {expected}) or (args.codec == 'av1' and any(name not in ('av1', 'libdav1d', 'libaom-av1') for name in evidence)):
                        missing.append(bundle + ': 实际出帧解码器未匹配预期，见 decoder.json')
                audio = (dest / 'audio.trace').read_text(errors='replace')
                sync = re.findall(r'(\d+\.\d+): tracing_mark_write: trace_event_clock_sync: realtime_ts=(\d+)', audio)
                callbacks = []
                if len(sync) == 1 and not (dest / 'audio.trace-error.txt').exists() and not re.search(r'LOST\s+\d+\s+EVENTS', audio, re.I):
                    offset = float(sync[0][0]) - int(sync[0][1]) / 1000
                    for stamp, owner, event in re.findall(r'(\d+\.\d+): tracing_mark_write: B\|(\d+)\|([^\n|]*\bOnWriteData\b[^\n|]*)', audio):
                        if int(owner) in owners and audio_begin / 1000 + offset <= float(stamp) <= audio_end / 1000 + offset:
                            callbacks.append(dict(seconds=float(stamp), pid=int(owner), uid=initial[int(owner)][1], event=event))
                save(dest / 'audio-callbacks.json', dict(pid=pid, beginEpochMs=audio_begin, endEpochMs=audio_end, callbacks=callbacks))
                if not callbacks:
                    missing.append(bundle + ': 没有可归属到浏览器进程树的写回调')
                if 'error' in frame:
                    missing.append(bundle + ': ' + frame['error'])
                counts = result if 'total' in result else seek
                measurements[bundle] = dict(decoderPath=observed, producing=evidence, totalFrames=counts.get('total'),
                                            droppedFrames=counts.get('dropped'), cpuPercentOfDevice=cpu.get('browserCpuPercentOfDevice'),
                                            audioCallbacks=len(callbacks), firstFrameMs=frame.get('ms'))
                if not (type(counts.get('total')) is int and type(counts.get('dropped')) is int and 0 <= counts['dropped'] <= counts['total'] and counts['total'] > 0):
                    missing.append(bundle + ': 视频帧计数不可用')
                silent(bundle + '-end')
                if result.get('source') != args.source or result.get('end', 0) <= result.get('start', 0) or not result.get('width') or result.get('muted') or result.get('volume', 0) <= 0:
                    missing.append(bundle + ': 视频或有声音轨的播放条件未满足')
            finally:
                try:
                    shell('aa', 'force-stop', bundle)
                finally:
                    silent(bundle + '-after-stop')
    finally:
        session.restore()
    save(directory / 'summary.json', dict(complete=not missing, missing=missing, measurements=measurements))
    return int(bool(missing))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('action', nargs='?', choices=('measure','mute','restore','check'), default='measure')
    parser.add_argument('--browser', choices=('ladybird','system','both'), default='both')
    parser.add_argument('--hardware', choices=('on','off'))
    parser.add_argument('--codec', choices=('h264','hevc','av1'))
    parser.add_argument('--codec-service', help='明确指定系统浏览器的活动解码实例服务名或编号')
    parser.add_argument('--volume-method', choices=('toggle',), default='toggle')
    parser.add_argument('--volume-parent', type=Path)
    parser.add_argument('--page')
    parser.add_argument('--source')
    parser.add_argument('--results', type=Path)
    parser.add_argument('--volume-backend', choices=('sdk', 'service'), default='sdk')
    parser.add_argument('--reader')
    for name in ('device', 'policy-arg', 'routes-arg'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.volume_backend == 'sdk' and not args.reader:
        parser.error('SDK 模式需要 --reader')
    if args.action == 'measure' and not all((args.page, args.source, args.results)):
        parser.error('measure 需要 --page --source --results')
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(run(args))
