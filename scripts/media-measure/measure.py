#!/usr/bin/env python3
import argparse
import json
import re
import runpy
import shlex
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
BROWSERS = [('moe.kiwi.ladybird', 'QAbility'), ('com.huawei.hmos.browser', 'MainAbility')]


def one(pattern, contents):
    matches = re.findall(pattern, contents, re.M)
    if len(matches) != 1:
        raise ValueError(f'{pattern} 匹配数为 {len(matches)}')
    return matches[0]


def snapshot(policy, routes):
    level = int(one(r'^ - MUSIC: (\d+)\s*$', policy))
    route = one(r'^Highest priority output device: (\w+)\s*$', routes)
    one(r'^- (1) output Devices \(s\) available$', routes.split('Input distributed Devices:')[0])
    routed = int(one(r'^ - DeviceType: ' + re.escape(route) + r'\s+AudioStreamType: MUSIC\s+VolumeValue: (\d+)\s*$', routes))
    if routed != level:
        raise ValueError('路由音量与流音量不一致')
    output = routes.split('Output local Devices:', 1)[1].split('Input distributed Devices:', 1)[0]
    device_id = int(one(r'^  - device id:(\d+)\s*$', output))
    device_name = one(r'^  - device name:(\S+)\s*$', output)
    if device_name != route:
        raise ValueError('输出设备身份不匹配')
    return dict(route=route, deviceId=device_id, level=level)


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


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
    directory = args.output
    directory.mkdir(parents=True, exist_ok=False)
    prefix = [args.hdc, '-t', args.device, 'shell']

    def command(script):
        reply = subprocess.run([*prefix, script], capture_output=True, text=True, timeout=30, check=True)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout.strip()

    def shell(*words):
        return command(shlex.join(words))

    def state(label):
        policy = shell('hidumper', '-s', 'AudioPolicyService', '-a', args.policy_arg)
        routes = shell('hidumper', '-s', 'AudioPolicyService', '-a', args.routes_arg)
        (directory / (label + '-policy.txt')).write_text(policy)
        (directory / (label + '-routes.txt')).write_text(routes)
        value = snapshot(policy, routes)
        native = json.loads(shell(args.reader))
        if native['level'] != value['level'] or type(native['muted']) is not bool:
            raise ValueError('SDK 回读与服务不一致')
        value['muted'] = native['muted']
        save(directory / (label + '.json'), value)
        return value

    @contextmanager
    def trace(path, duration, tags):
        with path.open('w') as output:
            proc = subprocess.Popen([*prefix, f'hitrace --text -b 65536 -t {duration} {tags}'], stdout=output, stderr=output)
            try:
                time.sleep(1)
                yield
            finally:
                if proc.wait(timeout=duration + 15):
                    raise RuntimeError('HiTrace 采集失败')

    if shell('param', 'get', 'const.product.model') != 'HAD-W32':
        raise ValueError('设备型号不匹配')
    baseline = state('original')
    missing = []

    def silent(label):
        value = state(label)
        if (value['route'], value['deviceId']) != (baseline['route'], baseline['deviceId']) or (value['level'] and not value['muted']):
            raise ValueError('未证实同路由媒体静音')

    def receipt(key, url, wait):
        path = args.results / (key + '.json')
        deadline = time.monotonic() + wait
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(.15)
        value = json.loads(path.read_text())
        if value['runId'] != key or value['url'] != url:
            raise ValueError('回传与本次 URL 不符')
        return value

    try:
        if baseline['level'] and not baseline['muted']:
            input(f'已保存 {baseline}。请在系统音量面板将媒体静音，回车核验。')
        for bundle, ability in BROWSERS:
            dest = directory / bundle
            dest.mkdir()
            silent(bundle + '-before')
            run_id, start_id = (uuid.uuid4().hex for _ in range(2))
            url = args.page + '?' + urlencode(dict(run=run_id, start=start_id, src=args.source))
            start = ['aa', 'start', '-b', bundle, '-a', ability]
            if ability == 'QAbility':
                start += ['-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([url])]
            else:
                start += ['-A', 'ohos.want.action.viewData', '-U', url]
            save(dest / 'launch.json', dict(bundle=bundle, url=url, argv=start))
            shell('aa', 'force-stop', bundle)
            if command(f'pidof {bundle} || true'):
                raise RuntimeError('旧进程仍在')
            try:
                with trace(dest / 'startup.trace', 12, 'graphic window'):
                    launch = command('date +%s%3N && ' + shlex.join(start))
                    (dest / 'launch.txt').write_text(launch)
                    epoch = int(launch.splitlines()[0])
                pid = int(shell('pidof', bundle))
                tree = shell('hidumper', '-s', 'RenderService', '-a', 'RSTree')
                (dest / 'tree.txt').write_text(tree)
                root = bundle.rsplit('.', 1)[1] + '0'
                content = 'Surface' if ability == 'QAbility' else 'RosenWeb'
                nodes = re.findall(r'SURFACE_NODE\[(\d+)\], hasRenderNode: 1, [^\n]*?Name \[(?:' + root + '|' + content + r')\], hasConsumer: 1', tree)
                try:
                    owned = {int(item) for item in nodes if int(item) >> 32 == pid}
                    if not owned:
                        raise ValueError('渲染树没有目标应用表面')
                    frame = first_frame(dest / 'startup.trace', owned, epoch)
                except ValueError as error:
                    frame = dict(error=str(error))
                save(dest / 'first-frame.json', frame)
                silent(bundle + '-play')
                with trace(dest / 'audio.trace', 28, 'zaudio'):
                    print('请在当前浏览器点击“播放并测量 10 秒”。', flush=True)
                    receipt(start_id, url, 16)
                    def family(label):
                        table = shell('ps', '-A', '-o', 'PID,PPID,UID,NAME')
                        (dest / (label + '.txt')).write_text(table)
                        classify = runpy.run_path(str(HERE.parent / 'collect-browser-pss.py'))['processes']
                        return classify(table, bundle)
                    initial = family('processes-start')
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
                    before = counters('cpu-start')
                    time.sleep(4)
                    after = counters('cpu-end')
                    audio_end = int(shell('date', '+%s%3N'))
                    final = family('processes-end')
                    owners = {owner for owner in initial if initial[owner] == final.get(owner)}
                    if (args.results / (run_id + '.json')).exists():
                        raise ValueError('CPU 窗口已超出播放区间')
                    if final != initial or after[1] <= before[1] or any(before[0][owner][0] != after[0][owner][0] or before[0][owner][1] > after[0][owner][1] for owner in initial):
                        raise ValueError('CPU 样本无效')
                    result = receipt(run_id, url, 15)
                    result['uiPid'] = pid
                    result['cpuPercentOfDevice'] = {owner: 100 * (after[0][owner][1] - before[0][owner][1]) / (after[1] - before[1]) for owner in initial}
                    result['browserCpuPercentOfDevice'] = sum(result['cpuPercentOfDevice'].values())
                    save(dest / 'media.json', result)
                audio = (dest / 'audio.trace').read_text(errors='replace')
                sync = re.findall(r'(\d+\.\d+): tracing_mark_write: trace_event_clock_sync: realtime_ts=(\d+)', audio)
                callbacks = []
                if len(sync) == 1:
                    offset = float(sync[0][0]) - int(sync[0][1]) / 1000
                    for stamp, owner, event in re.findall(r'(\d+\.\d+): tracing_mark_write: B\|(\d+)\|([^\n|]*OnWriteData[^\n|]*)', audio):
                        if int(owner) in owners and audio_begin / 1000 + offset <= float(stamp) <= audio_end / 1000 + offset:
                            callbacks.append(dict(seconds=float(stamp), pid=int(owner), event=event))
                save(dest / 'audio-callbacks.json', dict(pid=pid, beginEpochMs=audio_begin, endEpochMs=audio_end, callbacks=callbacks))
                if not callbacks:
                    missing.append(bundle + ': 没有可归属到浏览器进程树的写回调')
                if 'error' in frame:
                    missing.append(bundle + ': ' + frame['error'])
                if not (type(result['total']) is int and type(result['dropped']) is int and 0 <= result['dropped'] <= result['total'] and result['total'] > 0):
                    missing.append(bundle + ': 视频帧计数不可用')
                silent(bundle + '-end')
                if result['source'] != args.source or result['end'] <= result['start'] or not result['width'] or result['muted'] or result['volume'] <= 0:
                    raise ValueError('视频或有声音轨的播放条件未满足')
            finally:
                shell('aa', 'force-stop', bundle)
    finally:
        try:
            unchanged = state('before-restore') == baseline
        except (RuntimeError, ValueError, subprocess.SubprocessError):
            unchanged = False
        if not unchanged:
            input(f'请在系统面板恢复 {baseline}，回车核验。')
        if state('restored') != baseline:
            raise RuntimeError(f'恢复核验失败，原值 {baseline}')
    save(directory / 'summary.json', dict(complete=not missing, missing=missing))
    return int(bool(missing))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    for name in ('device', 'reader', 'page', 'source', 'policy-arg', 'routes-arg'):
        parser.add_argument('--' + name, required=True)
    for name in ('output', 'results'):
        parser.add_argument('--' + name, type=Path, required=True)
    raise SystemExit(run(parser.parse_args()))
