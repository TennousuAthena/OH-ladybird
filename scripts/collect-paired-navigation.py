#!/usr/bin/env python3
import argparse
import json
import os
import re
import runpy
import shlex
import subprocess
import sys
import time
import uuid
from contextlib import nullcontext
from pathlib import Path


def host_load_sample():
    sample = {'unixTime': time.time()}
    try:
        sample['oneMinute'], sample['fiveMinutes'], sample['fifteenMinutes'] = os.getloadavg()
    except (OSError, AttributeError) as error:
        sample['error'] = str(error)
    return sample


def finish_host_load(load):
    load['after'] = host_load_sample()
    before, after = (load[key].get('oneMinute') for key in ('before', 'after'))
    load['markedRise'] = None if before is None or after is None else after - before >= max(1.0, 0.25 * before)


def restore_prompt_visible(regions):
    labels = {region['text'].strip() for region in regions}
    return ('Ladybird quit unexpectedly' in labels or
            ('Restore tabs' in labels and any(re.fullmatch(r'Restore the [0-9]+ tabs? you had open[?？]', label) for label in labels)))


def visible_suite_crash(regions, port, run_id, suite):
    expected = f'127.0.0.1:{port}/{run_id}/{suite}/index.html'
    headings = [region for region in regions if ' '.join(region['text'].lower().split()) == 'this tab crashed']
    for region in regions:
        url = ''.join(region['text'].split()).removeprefix('http://')
        if headings and url == expected:
            return dict(heading=headings[0], url=region, expectedUrl=expected)
    return None


condition_tools = runpy.run_path(str(Path(__file__).resolve().parent / 'media-measure' / 'conditions.py'))
Timeline = runpy.run_path(str(Path(__file__).with_name('command_timing.py')))['Timeline']
read_conditions = condition_tools['read_conditions']


def archive_renderer_exit(directory, shell, hdc):
    errors = []

    def snapshot(name, *command):
        try:
            data = shell(*command)
            (directory / name).write_text(data)
            return data
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            errors.append(f'{name}: {error}')
            return ''

    snapshot('exit-hilog.txt', 'hilog', '-z', '20000')
    snapshot('exit-processes.txt', 'ps', '-A', '-o', 'PID,PPID,UID,RSS,NAME')
    fault_dir = '/data/log/faultlog/faultlogger'
    files = snapshot('exit-faultlogger.txt', 'ls', '-1', fault_dir)
    startup = directory / 'browser-startup.log'
    identities = set()
    if startup.exists():
        for line in startup.read_text(errors='replace').splitlines():
            if 'OHLadybird.NativeReady ' not in line:
                continue
            try:
                process = json.loads(line.split('OHLadybird.NativeReady ', 1)[1])
                if process['role'] in ('WebContent', 'RequestServer'):
                    identities.add((str(process['pid']), str(process['uid'])))
            except (KeyError, TypeError, ValueError):
                continue
    uids = {uid for _, uid in identities}
    for name in files.splitlines():
        match = re.fullmatch(r'cppcrash-[^/]+-([0-9]+)-[0-9]{14,}[.]log', name)
        if match and match[1] in uids:
            try:
                remote = fault_dir + '/' + name
                header = shell('head', '-n', '32', remote)
                pid = re.search(r'^Pid: *([0-9]+)$', header, re.M)
                uid = re.search(r'^Uid: *([0-9]+)$', header, re.M)
                if pid and uid and (pid[1], uid[1]) in identities:
                    hdc('file', 'recv', remote, directory / name)
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                errors.append(f'{name}: {error}')
    if errors:
        with (directory / 'exit-capture-errors.txt').open('w') as stream:
            for error in errors:
                print(error, file=stream)


def main(argv=None, *, before_start=None, after_result=None, manage_port=True, setup_conditions=None, audio_guard=None):
    parser = argparse.ArgumentParser(description='在已启用的本地回传服务上交替采集两个浏览器的加载与 PSS')
    parser.add_argument('--device', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--ocr', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--pairs', type=int, choices=range(1, 11), default=5)
    parser.add_argument('--browser', choices=('ladybird', 'system'), help='仅采集指定浏览器的独立样本')
    parser.add_argument('--first-pair', type=int, default=1, choices=range(1, 11), help='从指定轮次补采，保留原有交替顺序')
    parser.add_argument('--scroll', action='store_true', help='在回传与内存采样后，滚动同一份长页面并记录应用绘制表面')
    parser.add_argument('--painting', choices=('cpu','immediate','gpu','shared','high-refresh'), help='仅本次启动覆盖窗口提交或页面绘制；从应用报告核实生效值')
    parser.add_argument('--high-refresh-window', choices=('on', 'off'), help='单次覆盖 0050，绑定本轮软件窗口与前后设置哈希')
    parser.add_argument('--early-vsync', choices=('on', 'off'))
    parser.add_argument('--stride-copy', choices=('on', 'off'), help='单次覆盖 Qt 连续像素复制')
    parser.add_argument('--suite', choices=['navigation','mirror','Speedometer3.1','JetStream2.2','MotionMark1.2'], default='navigation')
    parser.add_argument('--mirror', choices=['go','lua','python'])
    parser.add_argument('--mirror-port', type=int)
    parser.add_argument('--mirror-pss', action='store_true', help='镜像完成加载后采集当前浏览器进程组的 PSS')
    parser.add_argument('--warm-project', type=Path, help='两侧已预热的独立镜像项目标签会话')
    parser.add_argument('--pages', type=Path, help='Mac 本地服务的页面目录')
    parser.add_argument('--benchmark-source', type=Path, help='锁定的 browserbench.org 资源根目录')
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--frame-ids', action='store_true')
    args = parser.parse_args(argv)
    if args.suite == 'Speedometer3.1' and not (before_start and after_result):
        parser.error('Speedometer 需要正式基准入口的音频核验')
    if args.warm_project and (not (args.suite in ('mirror','Speedometer3.1') or (args.suite == 'navigation' and args.scroll)) or args.painting or args.high_refresh_window or args.early_vsync or args.stride_copy):
        parser.error('暖项目标签仅适用于不覆盖启动设置的镜像测量')
    if args.painting == 'high-refresh' and args.high_refresh_window is None:
        args.high_refresh_window = 'on'
    if (args.stride_copy or args.early_vsync) and args.high_refresh_window is None:
        args.high_refresh_window = 'off'
    if args.high_refresh_window and args.painting in ('immediate', 'shared'):
        parser.error('0050 对照需要软件窗口的 VSync 提交路径')
    if args.high_refresh_window:
        helpers = runpy.run_path(str(Path(__file__).with_name('refresh_window_capture.py')))
        settings_hashes = helpers['settings_hashes']
        verify_window = helpers['verify_window']
    external_suite = args.suite not in ('navigation', 'mirror')
    if args.suite == 'mirror' and (not args.mirror or not args.mirror_port or args.port == args.mirror_port or args.scroll):
        parser.error('镜像对照需指定独立的 --mirror-port 和站点 --mirror')
    if args.mirror_pss and args.suite != 'mirror':
        parser.error('--mirror-pss 仅用于镜像页')
    if external_suite and (not args.pages or not args.benchmark_source or args.scroll):
        parser.error('基准套件需要 --pages 和 --benchmark-source，滚动测试使用 navigation')
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=False)
    browsers = {'ladybird': ('moe.kiwi.ladybird', 'QAbility'), 'system': ('com.huawei.hmos.browser', 'MainAbility')}
    port = 'tcp:' + str(args.port)
    timeline = Timeline(output, args.device)

    def hdc(*command):
        reply = timeline.run([args.hdc, '-t', args.device, *map(str, command)], timeout=30)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout

    gated = bool(os.environ.get('OH_LADYBIRD_SCROLL_CONDITIONS'))
    guard = runpy.run_path(str(Path(__file__).with_name('input_guard.py')))
    guard['require_measurement_guard'](hdc('shell','param','get','const.product.model'))
    hdc('shell', 'date +%s%3N')
    if gated:
        scroll_check = runpy.run_path(str(Path(__file__).with_name('scroll_conditions.py')))['active_check']
    def shell(*command):
        nonlocal input_index
        input_event = gated and command[:2] == ('uitest', 'uiInput')
        if input_event:
            input_index += 1
            prefix = directory / f'conditions-input-{input_index:03d}'
            scroll_check(prefix.with_suffix('.before.txt'))
        def dispatch():
            return hdc('shell', shlex.join(list(map(str, command))))
        if command[:2] == ('uitest', 'uiInput') and 'OH_LADYBIRD_INPUT_GUARD' in os.environ:
            target = hdc('shell', 'pidof', bundle).strip() if command[2] == 'click' else None
            reply = guard['guarded_input'](dispatch, args.device, command, target=target,
                                           power=lambda: hdc('shell','hidumper','-s','PowerManagerService','-a','-s'))
        else:
            reply = dispatch()
        if input_event:
            scroll_check(prefix.with_suffix('.after.txt'), after_input=True)
        return reply

    def focus_rect(prefix):
        dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
        focus = re.search(r'^Focus window: ([0-9]+)', dump, re.M)[1]
        window = next(line for line in dump.splitlines() if line.startswith(prefix) and line.split()[3] == focus)
        return list(map(int, window.split('[')[1].split(']')[0].split()))

    def capture(directory, sequence):
        remote = '/data/local/tmp/ohlb-navigation-' + uuid.uuid4().hex + '.jpeg'
        image = directory / ('screen-' + str(sequence) + '.jpeg')
        try:
            shell('snapshot_display', '-f', remote)
            hdc('file', 'recv', remote, image)
        finally:
            shell('rm', '-f', remote)
        regions = json.loads(subprocess.check_output([args.ocr, image]))['regions']
        image.with_suffix('.json').write_text(json.dumps(regions, ensure_ascii=False, indent=2))
        return regions

    rows = []
    initial_conditions = setup_conditions
    idle_after_exit = setup_conditions['lastRefresh'] if setup_conditions is not None else None
    refresh = None
    pending_load = None

    def finish_row(aborted=False):
        nonlocal refresh, pending_load
        evidence, refresh = refresh, None
        try:
            if evidence is not None:
                evidence['settingsAfter'] = settings_hashes(hdc)
                evidence['changedSettings'] = [name for name, value in evidence['settingsBefore'].items()
                                               if value != evidence['settingsAfter'][name]]
                if evidence['changedSettings']:
                    raise ValueError('0050 采集前后设置文件不同')
                if not aborted:
                    evidence['end'] = verify_window(hdc, directory, rid, args.high_refresh_window == 'on', 'end', args.early_vsync)
                    if evidence['start'] != evidence['end']:
                        raise ValueError('0050 采集期间进程或配置发生变化')
                evidence['verified'] = not aborted
        except Exception as exc:
            row.update(valid=False, refreshError=str(exc))
            raise
        finally:
            if pending_load is not None:
                finish_host_load(pending_load)
                pending_load = None
            (output / 'summary.json').write_text(json.dumps(rows, indent=2, ensure_ascii=False))
    def collect_mirror_result():
        result = mirror_result
        for attempt in range(90):
            if result.exists():
                break
            time.sleep(.5)
        if not result.exists():
            if not args.warm_project:
                capture(directory, 'missing-mirror-result')
            raise RuntimeError('镜像页没有回传本轮 Navigation Timing')
        data = json.loads(result.read_bytes())
        if (data['browser'], data['pair'], data['page'], data.get('runId')) != (browser, str(pair + 1), args.mirror, rid):
            raise RuntimeError('镜像回传的浏览器、轮次、页面或 runId 与请求不符')
        if args.warm_project and ('Ladybird/' if browser=='ladybird' else 'HuaweiBrowser/') not in data['userAgent']:
            raise RuntimeError('项目页所属浏览器与实测 UA 不符')
        row.update(page=data['page'], valid=data['valid'], api=data['api'], viewport=data['viewport'], timing=data['timing'])
        if args.mirror_pss and row['valid']:
            idle = read_conditions(shell, directory / 'conditions-before-pss.txt', initial_conditions)['lastRefresh']
            subprocess.run([sys.executable, str(Path(__file__).with_name('collect-browser-pss.py')),
                            '--device', args.device, '--hdc', args.hdc, '--bundle', bundle,
                            '--output-dir', str(directory / 'pss')], check=True, stdout=subprocess.DEVNULL)
            row['pssKiB'] = json.loads((directory / 'pss/summary.json').read_bytes())['attributedPssKiB']
            read_conditions(shell, directory / 'conditions-after-pss.txt', initial_conditions, idle_since=idle)
        read_conditions(shell, directory / 'conditions-end.txt', initial_conditions)

    if manage_port:
        if port in hdc('fport', 'ls').split():
            raise RuntimeError('端口已有转发')
        hdc('rport', port, port)
    mirror_port = None
    try:
        if args.suite == 'mirror':
            target_port = 'tcp:' + str(args.mirror_port)
            if target_port in hdc('fport','ls').split():
                raise RuntimeError('镜像端口已占用')
            hdc('rport', target_port, target_port)
            mirror_port = target_port
        for pair in range(args.first_pair - 1, args.first_pair - 1 + args.pairs):
            order = list(browsers) if pair % 2 == 0 else list(reversed(browsers))
            for browser in ([args.browser] if args.browser else order):
                bundle, ability = browsers[browser]
                rid = uuid.uuid4().hex
                mirror_result = args.results / f'{args.mirror}-{pair+1}-{browser}.json'
                if args.suite == 'mirror' and mirror_result.exists():
                    raise RuntimeError(f'本轮镜像输出目录已有样本 {mirror_result}')
                if external_suite:
                    entry = subprocess.check_output([sys.executable, str(Path(__file__).with_name('prepare-browserbench-run.py')), '--source', str(args.benchmark_source), '--directory', str(args.pages), '--suite', args.suite], text=True).strip()
                    rid = entry.split('/')[1]
                directory = output / (str(pair + 1) + '-' + browser)
                directory.mkdir()
                timeline = Timeline(directory, args.device)
                input_index = 0
                url = f'http://127.0.0.1:{args.port}/benchmark-launcher.html?run={rid}&suite={args.suite}'
                if external_suite:
                    url = f'http://127.0.0.1:{args.port}/{rid}/benchmark-launcher.html?run={rid}&suite={args.suite}'
                if args.suite == 'mirror':
                    url += f'&mirror={args.mirror}&port={args.mirror_port}&pair={pair+1}&browser={browser}'
                row = dict(browser=browser, pair=pair+1, runId=rid, suite=args.suite)
                rows.append(row)
                if args.suite == 'mirror':
                    row['page'] = args.mirror
                    pending_load = row['hostLoadAverage'] = {'before': host_load_sample()}
                conditions = (scroll_check(directory / 'conditions.txt') if gated else
                              read_conditions(shell, directory / 'conditions.txt', initial_conditions, idle_since=idle_after_exit))
                if initial_conditions is None:
                    initial_conditions = conditions
                row.update(conditions)
                idle_after_exit = None
                if args.warm_project and args.suite == 'Speedometer3.1':
                    warm = runpy.run_path(str(Path(__file__).with_name('warm_speedometer.py')))
                    try:
                        with audio_guard(directory) if audio_guard else nullcontext() as running:
                            before_start(bundle, directory)
                            try:
                                warm['collect'](args, browser, bundle, ability, rid, url, row, directory, shell,
                                    capture, read_conditions, initial_conditions, audio_guard=running)
                            finally:
                                after_result(bundle, directory)
                        if audio_guard:
                            row['audioProtocol'] = 'audited-zero-hit-v2'
                    except BaseException as error:
                        row.update(valid=False, completed=False, error=str(error) or type(error).__name__)
                        finish_row(aborted=True)
                        raise
                    finish_row()
                    continue
                if args.warm_project and args.scroll:
                    project = runpy.run_path(str(Path(__file__).with_name('mirror_project.py')))
                    url = f'http://127.0.0.1:{args.port}/navigation-comparison.html?run={rid}&warm=1'
                    protected = (args.warm_project/'before-system-windows.txt').read_text() if browser == 'system' else None
                    with project['project_arm'](args.warm_project, args.device, shell, bundle, ability, browser, url, rid, row, args.results, protected_windows=protected):
                        result = args.results / (rid + '.json')
                        for attempt in range(8):
                            time.sleep(1)
                            regions = capture(directory, attempt)
                            buttons = [r for r in regions if '记录首次交互' in r['text'].replace(' ', '')]
                            if len(buttons) == 1 and any(rid[-8:] in r['text'].replace(' ', '').lower() for r in regions):
                                pid, windows, focus = project['window_state'](shell, bundle)
                                if (int(pid), focus, windows.get(focus)) != (row['browserPid'], row['projectWindow'], row['screenRect']):
                                    raise RuntimeError('项目窗口焦点或几何变化')
                                left, top, right, bottom = buttons[0]['bounds']
                                x, y, width, height = row['screenRect']
                                if not (x <= left < right <= x+width and y <= top < bottom <= y+height):
                                    raise RuntimeError('交互按钮未完全落在项目窗口内')
                                shell('uitest','uiInput','click',(left+right)//2,(top+bottom)//2)
                                break
                        for _ in range(20):
                            if result.exists(): break
                            time.sleep(.2)
                        data = json.loads(result.read_bytes())
                        if data['runId'] != rid or ('Ladybird/' if browser=='ladybird' else 'HuaweiBrowser/') not in data['userAgent']:
                            raise RuntimeError('滚动页交互回执与本轮浏览器不符')
                        row['viewport'] = data['viewport']
                        subprocess.run([sys.executable, str(Path(__file__).with_name('collect-browser-scroll.py')), '--device', args.device,
                            '--hdc', args.hdc, '--browser', browser, '--project-window', row['projectWindow'], '--project-pid', str(row['browserPid']),
                            '--output-dir', str(directory/'scroll')], check=True)
                        row['scroll'] = json.loads((directory/'scroll/summary.json').read_bytes())
                    read_conditions(shell, directory/'conditions-end.txt', initial_conditions)
                    row['valid'] = True
                    finish_row()
                    continue
                if args.warm_project:
                    project_arm = runpy.run_path(str(Path(__file__).with_name('mirror_project.py')))['project_arm']
                    mirror_url = f'http://127.0.0.1:{args.mirror_port}/{args.mirror}.html?browser={browser}&pair={pair+1}&run={rid}&warm=1'
                    with project_arm(args.warm_project, args.device, shell, bundle, ability, browser, mirror_url, rid, row, args.results):
                        collect_mirror_result()
                    read_conditions(shell, directory / 'conditions-returned.txt', initial_conditions, idle_since=conditions['lastRefresh'])
                    finish_row()
                    if not row['valid']:
                        return 1
                    continue
                if (args.suite == 'mirror' or args.scroll) and browser == 'system':
                    system_pid = shell('pidof', bundle).strip()
                    if system_pid:
                        raise RuntimeError('系统浏览器正在运行，镜像冷测已停止；两侧请使用 --warm-project')
                def stop_prior_process():
                    if (args.suite == 'mirror' or args.scroll) and browser == 'system':
                        if shell('pidof', bundle).strip():
                            raise RuntimeError('系统浏览器已启动，取消冷测')
                        return
                    shell('aa', 'force-stop', bundle)
                settled = condition_tools['stop_and_settle'](shell, bundle, directory / 'prior-exit', initial_conditions,
                    stop_prior_process, idle_since=conditions['lastRefresh'])
                if gated:
                    scroll_check(directory / 'conditions-after-exit.txt', settled_exit=settled)
                command = ['aa', 'start', '-a', ability, '-b', bundle]
                if browser == 'ladybird':
                    launch_args = ['--diagnostic-run-id='+rid]
                    if args.high_refresh_window:
                        refresh = dict(runId=rid, requested=args.high_refresh_window, verified=False,
                                       settingsBefore=settings_hashes(hdc))
                        row['windowRefresh0050'] = refresh
                        launch_args.append('--performance-high-refresh=' + args.high_refresh_window)
                    if args.early_vsync:
                        launch_args.append('--performance-early-vsync=' + args.early_vsync)
                    if args.stride_copy:
                        launch_args.append('--performance-stride-copy=' + args.stride_copy)
                    if args.painting:
                        launch_args += ['--performance-quiet', '--performance-partial-repaint=on',
                            '--performance-frame-scheduling=' + ('on' if args.painting == 'immediate' else 'off'),
                            '--performance-page-gpu=' + ('on' if args.painting in ('gpu','shared') else 'off'),
                            '--performance-gpu-image-sharing=' + ('on' if args.painting == 'shared' else 'off')]
                    command += ['-m', 'entry', '--ps', 'io.qt.appArgsJson', json.dumps([*launch_args, url])]
                else:
                    command += ['-A', 'ohos.want.action.viewData', '-U', url]
                if before_start:
                    before_start(bundle, directory)
                read_conditions(shell, directory / 'conditions-pre-launch.txt', initial_conditions, idle_since=settled)
                started = time.monotonic()
                (directory / 'start.txt').write_text(shell(*command))
                cold_project_window = None
                result = args.results / (rid + '.json')
                prefix = 'ladybird' if browser == 'ladybird' else 'browser0'
                for attempt in range(8):
                    time.sleep(1)
                    gate = capture(directory, 'gate-' + str(attempt))
                    if browser == 'ladybird' and restore_prompt_visible(gate):
                        dismiss = [region for region in gate if region['text'].strip() == 'Not now']
                        if len(dismiss) == 1:
                            x, y, width, height = focus_rect(prefix)
                            left, top, right, bottom = dismiss[0]['bounds']
                            if x <= left < right <= x+width and y <= top < bottom <= y+height:
                                shell('uitest', 'uiInput', 'click', (left+right)//2, (top+bottom)//2)
                        continue
                    trigger = next((r for r in gate if '开始本轮测量' in r['text'].replace(' ', '')), None)
                    if not trigger:
                        if attempt == 4 and browser == 'ladybird' and args.suite != 'navigation' and any(
                                url.split('?', 1)[0].removeprefix('http://') in r['text'] for r in gate):
                            focus_rect(prefix)
                            shell('uitest', 'uiInput', 'keyEvent', '2072', '2017')
                            focus_rect(prefix)
                            shell('uitest', 'uiInput', 'keyEvent', '2054')
                            row['launcherRenavigated'] = True
                        continue
                    rect = focus_rect(prefix)
                    if rect != [0, 0, 3120, 2080]:
                        if browser != 'ladybird' or rect[2:] != [2280, 1710]:
                            raise RuntimeError('当前窗口不符合本设备已验证的几何')
                        shell('uitest', 'uiInput', 'click', rect[0]+rect[2]-106, rect[1]+42)
                        continue
                    row['screenRect'] = rect
                    if args.suite == 'mirror' and browser == 'system':
                        window_state = runpy.run_path(str(Path(__file__).with_name('mirror_project.py')))['window_state']
                        cold_project_window = window_state(shell, bundle)
                        if list(cold_project_window[1]) != [cold_project_window[2]]:
                            raise RuntimeError('冷启动带回多个窗口，保留现场并停止')
                    if refresh is not None:
                        refresh['start'] = verify_window(hdc, directory, rid, args.high_refresh_window == 'on', 'start', args.early_vsync)
                        if args.stride_copy and refresh['start']['strideCopyRequested'] is not (args.stride_copy == 'on'):
                            raise RuntimeError('连续复制开关回读不符')
                    left, top, right, bottom = trigger['bounds']
                    shell('uitest', 'uiInput', 'click', (left+right)//2, (top+bottom)//2)
                    if external_suite:
                        ready = args.pages / rid / 'start-state.json'
                        staged = ready.with_suffix('.tmp')
                        staged.write_text(json.dumps(dict(runId=rid, suite=args.suite, ready=True)))
                        staged.replace(ready)
                    break
                else:
                    raise RuntimeError('未在匹配窗口中找到测量入口')
                if browser == 'ladybird' and args.painting:
                    report_path = directory/'settings-report.json'
                    hdc('file','recv','-b',bundle,'/data/storage/el2/base/files/browser-loader-report.json',report_path)
                    report = json.loads(report_path.read_bytes())
                    expected = dict(frameScheduling=args.painting == 'immediate', pageGpuPainting=args.painting in ('gpu','shared'), gpuImageSharing=args.painting == 'shared', partialRepaint=True)
                    active = report.get('performanceOptionsActive', {})
                    if report.get('diagnosticRunId') != rid or any(active.get(key) != value for key,value in expected.items()):
                        raise RuntimeError('实际绘制选项与请求不匹配')
                    row['painting'] = args.painting
                    row['active'] = active
                if args.suite == 'mirror':
                    collect_mirror_result()
                    if cold_project_window and row['valid']:
                        def release_cold_window():
                            if window_state(shell, bundle) != cold_project_window:
                                raise RuntimeError('冷测新建窗口已发生变化，保留现场')
                            shell('aa', 'force-stop', bundle)
                        idle_after_exit = condition_tools['stop_and_settle'](shell, bundle, directory / 'project-exit',
                            initial_conditions, release_cold_window)
                    finish_row()
                    if not row['valid']:
                        return 1
                    continue
                if external_suite:
                    (directory/'run-id.txt').write_text(rid)
                    idle = read_conditions(shell, directory / 'conditions-after-input.txt', initial_conditions)['lastRefresh']
                    deadline = time.monotonic() + (5400 if args.suite == 'JetStream2.2' else 1800)
                    next_probe = time.monotonic() + 30
                    while not result.exists() and time.monotonic() < deadline:
                        time.sleep(2)
                        if time.monotonic() < next_probe or result.exists():
                            continue
                        read_conditions(shell, directory / 'conditions-running.txt', initial_conditions, idle_since=idle)
                        gate = capture(directory, 'suite-probe')
                        crash = visible_suite_crash(gate, args.port, rid, args.suite)
                        if crash and not result.exists():
                            for suffix in ('jpeg', 'json'):
                                (directory / ('screen-suite-probe.' + suffix)).rename(directory / ('screen-crash.' + suffix))
                            row.update(error='本轮基准 URL 显示 This tab crashed', completed=False, valid=False)
                            (directory/'crash.json').write_text(json.dumps(dict(**row, **crash), ensure_ascii=False, indent=2))
                            (output/'summary.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))
                            if browser == 'ladybird':
                                try:
                                    hdc('file','recv','-b',bundle,'/data/storage/el2/base/files/browser-startup.log',directory/'browser-startup.log')
                                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                                    (directory/'startup-log-error.txt').write_text(str(error))
                                archive_renderer_exit(directory, shell, hdc)
                            if after_result:
                                after_result(bundle, directory)
                            return 1
                        if browser == 'ladybird':
                            log = directory/'browser-startup.log'
                            hdc('file','recv','-b',bundle,'/data/storage/el2/base/files/browser-startup.log',log)
                            if any('WebContent process crashed!' in line and rid in line for line in log.read_text(errors='replace').splitlines()):
                                row['error'] = '当前基准页的 WebContent 进程已终止'
                                row.update(completed=False, valid=False)
                                (directory/'crash.json').write_text(json.dumps(row, ensure_ascii=False, indent=2))
                                (output/'summary.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))
                                archive_renderer_exit(directory, shell, hdc)
                                if after_result:
                                    after_result(bundle, directory)
                                return 1
                        next_probe = time.monotonic() + 90
                    capture(directory, 'suite-end')
                    read_conditions(shell, directory / 'conditions-before-cleanup.txt', initial_conditions, idle_since=idle)
                    if after_result:
                        idle_after_exit = condition_tools['stop_and_settle'](shell, bundle, directory / 'suite-exit', initial_conditions,
                            lambda: after_result(bundle, directory), idle_since=idle)
                    read_conditions(shell, directory / 'conditions-end.txt', initial_conditions,
                                    idle_since=idle_after_exit if after_result else idle)
                    row['completed'] = result.exists()
                    if result.exists():
                        data = json.loads(result.read_bytes())
                        if refresh is not None and (data.get('runId') != rid or data.get('suite') != args.suite):
                            raise ValueError('0050 基准回传的 run ID 或套件不匹配')
                        row.update(score=data.get('score'), valid=data.get('valid'), viewport=data.get('viewport'))
                    finish_row()
                    if not row.get('valid'):
                        return 1
                    print(row, flush=True)
                    continue
                for attempt in range(8):
                    time.sleep(1)
                    regions = capture(directory, attempt)
                    button = next((r for r in regions if '记录首次交互' in r['text'].replace(' ', '')), None)
                    if button:
                        left, top, right, bottom = button['bounds']
                        shell('uitest', 'uiInput', 'click', (left+right)//2, (top+bottom)//2)
                        for poll in range(10):
                            if result.exists(): break
                            time.sleep(.2)
                    if result.exists(): break
                (directory / 'windows.txt').write_text(shell('hidumper', '-s', 'WindowManagerService', '-a', '-a'))
                if not result.exists():
                    row['error'] = '网页没有回传本次点击记录'
                    finish_row(aborted=True)
                    return 1
                data = json.loads(result.read_bytes())
                row.update(hostReceiptMs=round((time.monotonic()-started)*1000), loadMs=data['navigation']['loadEventEnd'], domMs=data['navigation']['domContentLoadedEventEnd'], viewport=data['viewport'], dpr=data['dpr'], inputMs=data['firstInputHandledMs'])
                subprocess.run([sys.executable, str(Path(__file__).with_name('collect-browser-pss.py')), '--device', args.device, '--hdc', args.hdc, '--bundle', bundle, '--output-dir', str(directory/'pss')], stdout=subprocess.DEVNULL)
                row['pssKiB'] = json.loads((directory/'pss/summary.json').read_bytes())['attributedPssKiB']
                if args.scroll:
                    scroll = subprocess.run([sys.executable, str(Path(__file__).with_name('collect-browser-scroll.py')), *(['--frame-ids'] if args.frame_ids else []), '--device', args.device, '--hdc', args.hdc, '--browser', browser, '--output-dir', str(directory/'scroll')])
                    if scroll.returncode:
                        raise RuntimeError('滚动采样未得到有效的应用表面时间戳')
                    row['scroll'] = json.loads((directory/'scroll/summary.json').read_bytes())
                if gated:
                    row['scrollConditionsEnd'] = scroll_check(directory / 'conditions-end.txt')
                else:
                    read_conditions(shell, directory / 'conditions-end.txt', initial_conditions)
                finish_row()
                print(row, flush=True)
    except BaseException:
        if refresh is not None or pending_load is not None:
            row['valid'] = False
            finish_row(aborted=True)
        raise
    finally:
        timeline = Timeline(output, args.device)
        if mirror_port:
            hdc('fport', 'rm', mirror_port, mirror_port)
        if manage_port:
            hdc('fport', 'rm', port, port)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
