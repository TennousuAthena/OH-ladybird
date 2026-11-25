#!/usr/bin/env python3
"""0052 普通签名包验收。run 在设备放行后执行；replay 完全离线；restore 重试恢复。"""
import argparse
from contextlib import ExitStack
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import parse_qs, urlsplit

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from ladybird_focus import focused_window
SDK = Path(os.environ.get('OHOS_SDK_ROOT', '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony'))
BUNDLE = 'moe.kiwi.ladybird'
PRIVATE = '/data/storage/el2/base/files/'
PERF = 'browser-performance-options.json'
EXPERIMENT = 'browser-experimental.json'
REPORT = 'browser-loader-report.json'
LOG = 'browser-startup.log'
spec = importlib.util.spec_from_file_location('browser_device', SCRIPTS / 'collect-browser-device.py')
browser_device = importlib.util.module_from_spec(spec)
spec.loader.exec_module(browser_device)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1048576), b''):
            result.update(block)
    return result.hexdigest()


def stage_result(directory, enabled):
    identity = read(directory/'identity.json')
    pid, run = identity['pid'], identity['run']
    report = read(directory/REPORT)
    require(report.get('pid') == pid and report.get('diagnosticRunId') == run, '启动身份不匹配')
    require_menu(report)
    require(report.get('performanceOptionsCommandLineOverride') is False and
            report['performanceOptionsRequested'].get('javascriptJit') is enabled, 'JIT 启动请求不匹配')
    ui = report['webContentJit']
    child = ui['pid']
    require(type(child) is int and child > 0 and child != pid, 'WebContent PID 无效')
    records = [json.loads(line.split('OHLadybird.NativeReady ', 1)[1]) for line in (directory/LOG).read_text(errors='replace').splitlines()
               if 'OHLadybird.NativeReady ' in line]
    matches = [row for row in records if row.get('role') == 'WebContent' and row.get('parentPid') == pid
               and row.get('pid') == child and row.get('startupTokenVerified') is True and row.get('isolationVerified') is True]
    require(matches, '缺少同一父子 PID 的已验证 READY')
    jit = matches[-1]['libJsJit']
    require(ui == dict(jit, pid=child) and jit['requested'] is enabled and jit['active'] is False
            and report['performanceOptionsActive'].get('javascriptJit') is False, 'UI 与引擎回执不符')
    require(jit['reason'] == ('acl-denied' if enabled else 'disabled') and type(jit['errno']) is int and jit['errno'] == 0,
            f'实际回执 {jit}；普通签名验收要求 disabled / acl-denied')
    require(page_ready(report, run), '缺少本轮 JS 生成的标题或窗口截图回执')
    require(browser_device.complete_png((directory/'page.png').read_bytes()), '页面 PNG 不完整')
    return dict(parentPid=pid, **ui)


def page_ready(report, run):
    return any(w.get('class') == 'Ladybird::BrowserWindow' and 'JIT0052-' + run in w.get('title', '') and
               w.get('webContentViews', 0) > 0 and w.get('snapshotSaved') is True and w.get('snapshotPid') == report['pid']
               for w in report.get('windows', []))


def require_menu(report):
    require(report.get('performanceOptionsMenuInstalled') is True,
            '当前候选的窗口报告缺少 performanceOptionsMenuInstalled=true，停止 JIT 专项')


def replay(out):
    session = read(out/'session.json')
    menu = read(out/'menu-report.json')
    require(menu.get('diagnosticRunId') == session['menuRun'] and menu.get('qtEventLoopObserved') is True
            and any(w.get('class') == 'Ladybird::BrowserWindow' for w in menu['windows']), '菜单预检报告不匹配')
    require_menu(menu)
    signing = read(out/'signing.json')
    require(signing == dict(bundle=BUNDLE, variant=False, granted=False, declared=False), '需要当前无 LibJS JIT ACL 的普通签名')
    require('verify-app success' in (out/'signature.log').read_text() and
            'install bundle successfully' in (out/'install.log').read_text().lower(), '缺少验签或安装回执')
    results = {stage: stage_result(out/stage, stage == 'on') for stage in ('off', 'on')}
    off_report = read(out/'off'/REPORT)
    require(type(off_report.get('performanceOptionsFilePresent')) is bool, '缺少默认设置文件状态')
    if off_report['performanceOptionsFilePresent']:
        default = read(out/'off'/PERF)
        require('javascriptJit' not in default.get('options', {}) and 'javascriptJitConsentVersion' not in default,
                '默认关闭阶段仍有 JIT 配置字段')
    saved = read(out/'on'/PERF)
    require(saved['options'].get('javascriptJit') is True and type(saved.get('javascriptJitConsentVersion')) is int
            and saved['javascriptJitConsentVersion'] == 1, '未保存用户同意版本')
    off = read(out/'off/identity.json')
    require(results['off']['parentPid'] != results['on']['parentPid'] and off['run'] != read(out/'on/identity.json')['run'], '缺少独立冷启动')
    confirm = read(out/'confirmed.json')
    require(confirm.get('pid') == off['pid'] and confirm.get('diagnosticRunId') == off['run']
            and confirm.get('javascriptJitConsentConfirmed') is True and confirm.get('performanceOptionsRestartRequired') is True
            and confirm['performanceOptionsSaved'].get('javascriptJit') is True
            and confirm['performanceOptionsRequested'].get('javascriptJit') is False, '没有重启前真实 UI 确认')
    dialog = read(out/'dialog.json')
    require(dialog.get('diagnosticRunId') == off['run'] and dialog.get('pid') == off['pid'] and consent_visible(dialog), '缺少风险确认窗口回执')
    image = (out/'consent.jpeg').read_bytes()
    require(image.startswith(b'\xff\xd8') and image.endswith(b'\xff\xd9'), '风险确认截图不完整')
    require(set(session['original']) == {EXPERIMENT, PERF}, '设置备份不完整')
    for name, original in session['original'].items():
        if original is None:
            if name == EXPERIMENT:
                for phase in ('before', 'installed', 'restored'):
                    require(missing_file((out/(phase+'-experimental-absent.txt')).read_text(), name), '缺少实验设置不存在的回执')
                continue
            report = read(out/'restored/report.json')
            require(name == PERF and report.get('performanceOptionsFilePresent') is False and report.get('performanceOptionsTestResetPerformed') is True,
                    '缺少恢复不存在的证明')
        else:
            require(digest(out/'before'/name) == original and (out/'before'/name).read_bytes() == (out/'restored'/name).read_bytes(),
                    name + ' 恢复后的字节不一致')
    if session.get('uiClicks'):
        with tempfile.TemporaryDirectory() as scratch:
            manual_screens(out, Path(scratch), results['off']['pid'], results['on']['pid'])
        for stage, labels in [('off', ['toolbar', 'menu-open', 'settings-off', 'jit-consent']),
                              ('on', ['toolbar', 'menu-restarted'])]:
            clicks = read(out/(stage + '-clicks.json'))
            identity = read(out/stage/'identity.json')
            require(clicks['pid'] == identity['pid'] and clicks['run'] == identity['run'] and
                    [entry['control'] for entry in clicks['events']] == labels, '点击顺序或进程身份不符')
    return dict(passed=True, device=session['device'], hapSha256=session['hapSha256'], stages=results, restored=session['original'], uiClicks=session.get('uiClicks', False))


def consent_visible(report):
    return any(w.get('title') == '开启 JavaScript 即时编译？' for w in report.get('windows', []))


def missing_file(reply, name):
    return 'error opening file: no such file or directory' in reply.lower() and reply.strip().endswith('/'+name)


class Device:
    def __init__(self, args):
        self.args = args
        self.out = args.output

    def hdc(self, *args):
        result = subprocess.run([self.args.hdc, '-t', self.args.device, *map(str, args)], capture_output=True, text=True, timeout=120)
        text = result.stdout + result.stderr
        require(not result.returncode and '[fail]' not in text.lower(), text.strip() or 'HDC 命令失败')
        return text.strip()

    def shell(self, *args):
        return self.hdc('shell', shlex.join(args))

    def recv(self, name, dest):
        temp = dest.with_suffix('.part')
        temp.unlink(missing_ok=True)
        self.hdc('file', 'recv', '-b', BUNDLE, PRIVATE + name, temp)
        temp.replace(dest)

    def stop(self):
        self.shell('aa', 'force-stop', BUNDLE)
        for _ in range(40):
            if not self.hdc('shell', 'pidof ' + BUNDLE + ' || true'):
                return
            time.sleep(.25)
        raise RuntimeError('浏览器没有停止')

    def read_experiment(self, destination, phase):
        try:
            self.recv(EXPERIMENT, destination)
        except ValueError as error:
            if not missing_file(str(error), EXPERIMENT):
                raise
            (self.out/(phase+'-experimental-absent.txt')).write_text(str(error))
            return False
        return True

    def launch(self, run, *options):
        self.stop()
        self.shell('aa', 'start', '-a', 'QAbility', '-b', BUNDLE, '-m', 'entry', '--ps', 'io.qt.appArgsJson',
                   json.dumps(['--diagnostic-run-id=' + run, '--diagnostic-snapshots', *options]))

    def wait(self, run, predicate, limit=75):
        until = time.monotonic() + limit
        last = '尚无匹配回执'
        while time.monotonic() < until:
            try:
                path = self.out/'latest-report.json'
                self.recv(REPORT, path)
                report = read(path)
                if report.get('diagnosticRunId') == run and str(report['pid']) == self.shell('pidof', BUNDLE) and predicate(report):
                    return report
            except (ValueError, KeyError, OSError) as error:
                last = str(error)
            time.sleep(.7)
        raise RuntimeError('等待当前进程回执超时：' + last)

    def restore(self):
        data = read(self.out/'session.json')
        require(data['device'] == self.args.device, '恢复设备必须与备份一致')
        before = self.out/'before'
        restored = self.out/'restored'
        restored.mkdir(exist_ok=True)
        for name in (PERF, EXPERIMENT):
            value = data['original'][name]
            if value is None and name == EXPERIMENT:
                require(missing_file((self.out/'before-experimental-absent.txt').read_text(), name), '原始缺失回执无效')
            else:
                require(value is None or digest(before/name) == value, '原始备份缺失或损坏')
        run = uuid.uuid4().hex
        self.launch(run)
        self.wait(run, lambda r: r.get('qtEventLoopObserved') is True)
        for name in (PERF, EXPERIMENT):
            if data['original'][name] is None:
                continue
            if name == EXPERIMENT:
                self.recv(name, restored/name)
                if digest(restored/name) == data['original'][name]:
                    continue
            self.hdc('file', 'send', '-b', BUNDLE, before/name, PRIVATE + name)
        run = uuid.uuid4().hex
        present = data['original'][PERF] is not None
        self.launch(run, *([] if present else ['--reset-performance-test-settings']))
        report = self.wait(run, lambda r: r.get('qtEventLoopObserved') is True and r.get('performanceOptionsFilePresent') is present)
        write(restored/'report.json', report)
        for name, value in data['original'].items():
            if name == EXPERIMENT and value is None:
                require(not self.read_experiment(restored/name, 'restored'), '实验设置原先不存在，恢复后出现')
            if value is not None:
                self.recv(name, restored/name)
                require((restored/name).read_bytes() == (before/name).read_bytes(), name + ' 恢复校验失败')

    def stage(self, stage, port):
        directory = self.out/stage
        directory.mkdir()
        run = uuid.uuid4().hex
        self.launch(run, f'http://127.0.0.1:{port}/{run}')
        report = self.wait(run, lambda r: page_ready(r, run) and bool(r.get('webContentJit')))
        write(directory/REPORT, report)
        write(directory/'identity.json', dict(pid=int(self.shell('pidof', BUNDLE)), run=run))
        self.recv(LOG, directory/LOG)
        self.recv('browser-window.png', directory/'page.png')
        if report.get('performanceOptionsFilePresent') is True:
            self.recv(PERF, directory/PERF)
        stage_result(directory, stage == 'on')
        return run

    def confirm(self, run, stack):
        print('请在浏览器菜单中打开「性能优化（实验性）」，勾选「JavaScript 即时编译（JIT）」。停在风险确认框，等终端提示。', flush=True)
        write(self.out/'dialog.json', self.wait(run, consent_visible, 180))
        remote = '/data/local/tmp/jit-consent-' + run + '.jpeg'
        stack.callback(self.shell, 'rm', '-f', remote)
        self.shell('snapshot_display', '-f', remote)
        self.hdc('file', 'recv', remote, self.out/'consent.jpeg')
        print('已采集确认框。现在请点击「确认开启」，脚本将自动重启浏览器。', flush=True)
        report = self.wait(run, lambda r: r.get('javascriptJitConsentConfirmed') is True and r.get('performanceOptionsRestartRequired') is True, 180)
        write(self.out/'confirmed.json', report)

    def click_settings(self, stage, stack):
        report = read(self.out/stage/REPORT)
        pid = report['pid']
        run = report['diagnosticRunId']
        initial = focused_window(self.shell, pid)
        require(initial, 'Ladybird 当前 PID 的窗口未获得焦点')
        left, top, width, height = initial[1]
        scale = next(w for w in report['windows'] if w.get('class') == 'Ladybird::BrowserWindow')['devicePixelRatio']
        clicks = dict(pid=pid, run=run, events=[])

        def click(control, x, y, observed):
            current = focused_window(self.shell, pid, qt_dialog=True)
            if current != observed:
                with (self.out/'focus-retries.jsonl').open('a') as log:
                    print(json.dumps(dict(control=control, pid=pid, run=run, observed=observed, current=current)), file=log)
                return False
            rect = observed[1]
            require(rect[0] <= x < rect[0]+rect[2] and rect[1] <= y < rect[1]+rect[3], '点击超出焦点窗口')
            self.shell('uitest', 'uiInput', 'click', str(round(x)), str(round(y)))
            clicks['events'].append(dict(control=control, point=[round(x), round(y)], focusedRect=rect, windowId=observed[0]))
            write(self.out/(stage + '-clicks.json'), clicks)
            return True

        def screen(label, anchor, press=False):
            image = self.out/(label + '.jpeg')
            remote = '/data/local/tmp/jit-ui-' + run + '-' + label + '.jpeg'
            stack.callback(self.shell, 'rm', '-f', remote)
            for attempt in range(8):
                time.sleep(.5)
                observed = focused_window(self.shell, pid, qt_dialog=True)
                if not observed:
                    continue
                left, top, width, height = observed[1]
                self.shell('snapshot_display', '-f', remote)
                self.hdc('file', 'recv', remote, image)
                data = json.loads(subprocess.check_output([self.args.ui_ocr, image], timeout=30))
                write(self.out/(label + '.json'), data)
                (self.out/f'{label}-attempt-{attempt}.jpeg').write_bytes(image.read_bytes())
                write(self.out/f'{label}-attempt-{attempt}.json', data)
                matches = []
                visible = []
                for row in data['regions']:
                    x1, y1, x2, y2 = row['bounds']
                    if not (left <= (x1+x2)/2 < left + width and top <= (y1+y2)/2 < top + height):
                        continue
                    word = ''.join(row['text'].split())
                    visible.append(word)
                    matched = anchor in word
                    if label == 'settings-off':
                        matched = re.fullmatch(r'[^a-zA-Z]{0,2}Ja[a-z]{5,10}.{1}时编.{1}[（(][a-z0-9]{2,3}[）)]', word, re.I) is not None
                    elif label == 'jit-consent':
                        matched = word == anchor
                    if matched:
                        matches.append(((x1 + x2)/2, (y1 + y2)/2))
                words = ''.join(visible)
                write(self.out/(label+'-focus.json'), dict(observed=observed, texts=visible, matches=matches))
                if label == 'settings-requested' and anchor in words and not press and focused_window(self.shell, pid, qt_dialog=True) == observed:
                    return
                if label == 'settings-off' and not all(term in words for term in ('性能优化（实验性）', '本次启动请求关闭', str(report['webContentJit']['pid']))):
                    continue
                if label == 'jit-consent' and not all(term in words for term in ('可执行内存','风险','签名权限','取消')):
                    continue
                if len(matches) == 1:
                    if press and click(label, *matches[0], observed):
                        return
                    if not press and focused_window(self.shell, pid, qt_dialog=True) == observed:
                        return
            raise ValueError(label + ' 未找到唯一控件或状态 ' + anchor)

        require(click('toolbar', left + 32 * scale, top + 20 * scale, initial), '打开菜单前焦点窗口已变化')
        screen('menu-open' if stage == 'off' else 'menu-restarted', '性能优化（实验性）', True)
        if stage == 'on':
            screen('settings-requested', '网页进程缺少可执行内存权限')
            return
        screen('settings-off', 'JavaScript即时编译', True)
        write(self.out/'dialog.json', self.wait(run, lambda r: r.get('pid') == pid and consent_visible(r)))
        screen('jit-consent', '确认开启', True)
        (self.out/'consent.jpeg').write_bytes((self.out/'jit-consent.jpeg').read_bytes())
        write(self.out/'confirmed.json', self.wait(run, lambda r: r.get('javascriptJitConsentConfirmed') is True
                                                  and r.get('performanceOptionsRestartRequired') is True))
        screen('jit-saved', '设置已保存')


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        token = self.path[1:]
        if len(token) != 32 or any(c not in '0123456789abcdef' for c in token):
            self.send_error(404)
            return
        body = (f'<!doctype html><meta charset=utf-8><h1>0052 JavaScript</h1><p id=result></p><script>'
                f'let total=Array.from({{length:100}},(_,i)=>i+1).reduce((a,b)=>a+b,0);'
                f'if(total===5050){{result.textContent="JIT0052-{token} / "+total;document.title="JIT0052-{token}"}}</script>').encode()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def verify_package(hap, out):
    java = Path(os.environ.get('JAVA_HOME', '/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home'))/'bin/java'
    with (out/'signature.log').open('w') as log:
        subprocess.run([java, '-jar', SDK/'toolchains/lib/hap-sign-tool.jar', 'verify-app', '-inFile', hap,
                        '-outCertChain', out/'chain.cer', '-outProfile', out/'profile.p7b'], stdout=log, stderr=subprocess.STDOUT, check=True)
    require('verify-app success' in (out/'signature.log').read_text(), 'HAP 验签失败')
    env = os.environ.copy()
    env.pop('OH_LADYBIRD_JIT_SIGNING_PROFILE', None)
    signing = json.loads(subprocess.check_output(['node', SCRIPTS/'verify-jit-signing.cjs', 'package', out/'profile.p7b', hap], env=env))
    write(out/'signing.json', signing)
    require(signing == dict(bundle=BUNDLE, granted=False, declared=False, variant=False), '请选择无 LibJS JIT ACL 的普通签名包')


def run(args):
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    verify_package(args.hap, out)
    device = Device(args)
    with ExitStack() as stack:
        server = ThreadingHTTPServer(('127.0.0.1', 0), Page)
        stack.callback(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        port = server.server_port
        endpoint = f'tcp:{port}'
        require(endpoint not in device.hdc('fport', 'ls').split(), '回环端口已占用')
        device.hdc('rport', endpoint, endpoint)
        stack.callback(device.hdc, 'fport', 'rm', endpoint, endpoint)
        token = uuid.uuid4().hex
        device.launch(token, f'http://127.0.0.1:{port}/{token}')
        initial = device.wait(token, lambda r: type(r.get('performanceOptionsFilePresent')) is bool)
        before = out/'before'
        before.mkdir()
        original = {PERF: None, EXPERIMENT: None}
        for name in (EXPERIMENT, PERF):
            if name == PERF and not initial['performanceOptionsFilePresent']:
                continue
            if name == EXPERIMENT:
                if not device.read_experiment(before/name, 'before'):
                    continue
            else:
                device.recv(name, before/name)
            original[name] = digest(before/name)
        menu_run = uuid.uuid4().hex
        automatic = bool(getattr(args, 'ui_ocr', None))
        write(out/'session.json', dict(device=args.device, hapSha256=digest(args.hap), original=original, menuRun=menu_run, uiClicks=automatic))
        install = device.hdc('install', '-r', args.hap)
        (out/'install.log').write_text(install)
        require('install bundle successfully' in install.lower(), '覆盖安装未获成功回执')
        device.launch(menu_run, f'http://127.0.0.1:{port}/{menu_run}')
        menu = device.wait(menu_run, lambda r: r.get('qtEventLoopObserved') is True and
                           any(w.get('class') == 'Ladybird::BrowserWindow' for w in r.get('windows', [])))
        write(out/'menu-report.json', menu)
        require_menu(menu)
        # Verify the update preserved the old settings before authorizing any setting changes.
        stack.callback(device.restore)
        require(menu.get('performanceOptionsFilePresent') is (original[PERF] is not None), '覆盖安装后性能设置文件存在性改变')
        for name, value in original.items():
            if name == EXPERIMENT and value is None:
                require(not device.read_experiment(out/('installed-' + name), 'installed'), '覆盖安装生成了原先不存在的实验设置')
            if value is not None:
                device.recv(name, out/('installed-' + name))
                require(digest(out/('installed-' + name)) == value, '覆盖安装后原设置改变：' + name)
        # A true default run also covers users who previously stored an explicit choice.
        if original[PERF] is not None:
            prefs = read(before/PERF)
            if 'javascriptJit' in prefs.get('options', {}) or 'javascriptJitConsentVersion' in prefs:
                prefs['options'].pop('javascriptJit', None)
                prefs.pop('javascriptJitConsentVersion', None)
                write(out/'default-settings.json', prefs)
                device.hdc('file', 'send', '-b', BUNDLE, out/'default-settings.json', PRIVATE + PERF)
        off = device.stage('off', port)
        if automatic:
            device.click_settings('off', stack)
        else:
            device.confirm(off, stack)
        device.stage('on', port)
        if automatic:
            device.click_settings('on', stack)
    return replay(out)


def manual_engine(report, requested, saved):
    require_menu(report)
    ui = report['webContentJit']
    require(type(report['pid']) is int and type(ui.get('pid')) is int and 0 < ui['pid'] != report['pid']
            and ui.get('requested') is requested and ui.get('active') is False and type(ui.get('errno')) is int and ui['errno'] == 0
            and ui.get('reason') == ('acl-denied' if requested else 'disabled'), 'WebContent 实际状态或原因不匹配')
    for key, value in [('Saved', saved), ('Requested', requested), ('Active', False)]:
        require(report['performanceOptions' + key].get('javascriptJit') is value, '设置和引擎状态不符：' + key)
    require(report.get('performanceOptionsCommandLineOverride') is False and report.get('qtEventLoopObserved') is True,
            '启动存在覆盖或缺少窗口观察')
    return dict(parentPid=report['pid'], **ui)


def manual_page(out, report):
    run = report.get('diagnosticRunId')
    require(isinstance(run, str) and re.fullmatch('[0-9a-f]{32}', run), 'HTTP 轮标识无效')
    url = urlsplit(report['initialUrl'])
    require(url.scheme == 'http' and url.hostname == '127.0.0.1' and url.path == '/upstream-regression.html'
            and parse_qs(url.query).get('run') == [run], '网页与 HTTP 轮标识不匹配')
    result = read(out/'js-results'/(run + '.json'))
    require(result['runId'] == run and result['page'] == url.path, '网页回传与启动不匹配')
    rows = result['result']
    js = [row for row in rows if row['name'] == '0005-js']
    require(len(js) == 1 and js[0]['pass'] is True and js[0]['detail'] == 22, 'JavaScript 计算回传不匹配')
    title = f"上游专项 {sum(row['pass'] is True for row in rows)}/{len(rows)}"
    require(any(w.get('class') == 'Ladybird::BrowserWindow' and title in w.get('title', '') and w.get('webContentViews', 0) > 0
                for w in report['windows']), '浏览器标题与网页回传不匹配')
    return dict(runId=run, javascript=js[0], pageTitle=title, failedItems=[r['name'] for r in rows if r['pass'] is False])


def manual_screens(out, temp, off, on):
    reader = temp/'read-device-screenshot'
    subprocess.run(['xcrun', 'swiftc', SCRIPTS/'read-device-screenshot.swift', '-o', reader], check=True)
    checks = {'menu-open': ['性能优化（实验性）'], 'settings-off': ['启动请求关闭', str(off) + '）实际关闭', '本次启动未请求开启'],
              'jit-consent': ['可执行内存', '风险', '签名权限', '确认开启', '取消'], 'jit-saved': ['设置已保存，重启后生效'],
              'settings-requested': ['启动请求开启', str(on) + '）实际关闭', '网页进程缺少可执行内存权限']}
    for name, anchors in checks.items():
        archived = read(out/(name + '.json'))
        actual = json.loads(subprocess.check_output([reader, out/(name + '.jpeg')], timeout=45))
        require(all(actual[k] == archived[k] for k in ('width', 'height')), name + ' 截图与 OCR 尺寸不匹配')
        for ocr in (archived, actual):
            words = ''.join(''.join(r['text'].split()) for r in ocr['regions'])
            require(all(anchor in words for anchor in anchors), name + ' 缺少预期 OCR 锚点')
    return list(checks)


def replay_manual(out, hap):
    default = read(out/'default-report.json')
    off = manual_engine(default, False, False)
    confirmed = read(out/'requested-report.json')
    require(manual_engine(confirmed, False, True) == off and confirmed.get('javascriptJitConsentConfirmed') is True
            and confirmed.get('performanceOptionsRestartRequired') is True, '同一进程未确认保存重启请求')
    restarted = read(out/'plain-report.json')
    on = manual_engine(restarted, True, True)
    require(off['parentPid'] != on['parentPid'] == int((out/'plain-pid.txt').read_text()), '请求开启后未证实重启')
    native = [json.loads(line.split('OHLadybird.NativeReady ', 1)[1]) for line in (out/'requested-startup.log').read_text().splitlines()
              if 'OHLadybird.NativeReady ' in line]
    require(any(r.get('role') == 'WebContent' and r.get('parentPid') == off['parentPid'] and r.get('pid') == off['pid']
                and r.get('startupTokenVerified') is True and r.get('isolationVerified') is True
                and dict(r['libJsJit'], pid=r['pid']) == default['webContentJit'] for r in native), '默认阶段缺少匹配的 READY')
    http = read(out/'http-report.json')
    browsing = manual_engine(http, True, True)
    page = manual_page(out, http)
    final = read(out/'restored/report.json')
    restored = manual_engine(final, False, False)
    require(restored['parentPid'] == int((out/'restored/pid.txt').read_text()) and
            len({r['pid'] for r in (default, restarted, http, final)}) == 4, '恢复或 HTTP 阶段进程身份不匹配')
    stamps = [r['capturedAt'] for r in (default, confirmed, restarted, http, final)]
    require(all(a < b for a, b in zip(stamps, stamps[1:])), '报告时序不匹配')
    originals = {}
    for name in (PERF, EXPERIMENT):
        before = out/'before'/name
        require(before.read_bytes() == (out/'after'/name).read_bytes() == (out/'restored'/name).read_bytes(), name + ' 字节不一致')
        originals[name] = digest(before)
    prefs = read(out/'before'/PERF)
    require('javascriptJit' not in prefs['options'] and 'javascriptJitConsentVersion' not in prefs, '旧设置已有 JIT 字段')
    prefs['options']['javascriptJit'] = True
    prefs['javascriptJitConsentVersion'] = 1
    require(prefs == read(out/'requested-settings.json') == read(out/'restored/before-restore.json'), '用户确认后的设置不匹配')
    fingerprint, path = (out/'package.sha256').read_text().strip().split(None, 1)
    require(hap.name == Path(path).name and digest(hap) == fingerprint, '提供的 HAP 与手工记录不一致')
    install = (out/'install.log').read_text()
    require(hap.name in install and 'install bundle successfully' in install.lower(), '缺少该包安装回执')
    with tempfile.TemporaryDirectory() as scratch:
        temp = Path(scratch)
        verify_package(hap, temp)
        screenshots = manual_screens(out, temp, off['pid'], on['pid'])
    return dict(passed=True, source='manual', hapSha256=fingerprint, default=off, afterRestart=on, http=browsing,
                page=page, screenshots=screenshots, restored=restored, settingsSha256=originals)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='mode', required=True)
    for name in ('run', 'restore', 'replay', 'replay-manual'):
        command = commands.add_parser(name)
        command.add_argument('--output', required=True, type=Path, help='run 使用新目录；restore/replay 使用原证据目录')
        if name in ('run', 'restore'):
            command.add_argument('--device', required=True)
            command.add_argument('--hdc', default=os.environ.get('HDC', str(SDK/'toolchains/hdc')))
        if name == 'run':
            command.add_argument('--ui-ocr', type=Path, help='以真实系统点击和 OCR 验证风险确认和重启后的拒绝原因')
            command.add_argument('--hap', required=True, type=Path, help='将以 install -r 安装的普通签名 HAP')
        if name == 'replay-manual':
            command.add_argument('--hap', required=True, type=Path, help='原始签名 HAP，仅在主机验签和计算摘要')
    args = parser.parse_args()
    if args.mode == 'replay-manual':
        result = replay_manual(args.output, args.hap)
    elif args.mode == 'replay':
        result = replay(args.output)
    elif args.mode == 'restore':
        Device(args).restore()
        result = dict(restored=True, device=args.device)
    else:
        def terminate(signum, frame):
            raise KeyboardInterrupt('收到终止信号')
        signal.signal(signal.SIGTERM, terminate)
        result = run(args)
        write(args.output/'acceptance.json', result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
