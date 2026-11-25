#!/usr/bin/env python3
import argparse
from collections import Counter
from contextlib import ExitStack
from functools import partial
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
from threading import Thread
import time
import uuid

from PIL import Image, ImageStat

HERE = Path(__file__).resolve().parent
BUNDLE = 'moe.kiwi.ladybird'
HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'
COLORS = {'ready': [(40, 160, 120), (180, 72, 112)], 'returned': [(80, 80, 200), (200, 144, 48)]}


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def focus(dump):
    match = re.search(r'^Focus window:[ \t]*(\d+)[ \t]*$', dump, re.M)
    if match:
        rows = re.findall(r'^\S+[ \t]+\d+[ \t]+(\d+)[ \t]+' + match[1] +
                          r'[ \t]+[^\n\[]*\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]', dump, re.M)
        if len(rows) == 1:
            pid, *rect = map(int, rows[0])
            return pid, int(match[1]), rect
    raise ValueError('无法确认焦点窗口归属及几何')


def pixels(path, rect, stage):
    left, top, width, height = rect
    with Image.open(path) as image:
        image = image.convert('RGB')
        observed = []
        for fraction in (.25, .75):
            x, y = left + round(width * fraction), top + height // 2
            if not (2 <= x < image.width-2 and 2 <= y < image.height-2):
                raise ValueError('窗口采样点不在屏幕内')
            observed.append(ImageStat.Stat(image.crop((x-2, y-2, x+3, y+3))).median)
    return dict(rgb=observed, matched=all(max(abs(a-b) for a,b in zip(got, want)) <= 18
                                         for got,want in zip(observed, COLORS[stage])))


def notices(raw, pid, level):
    pattern = re.compile(r'^\s*\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+(?:\d+\s+)?' + str(pid) +
                         r'\s+\d+\s+[DIWEF]\s+.*Ladybird memory pressure: dispatched cache trim, level\s+'
                         + str(level) + r'\s*$')
    return [line for line in raw.splitlines() if pattern.match(line)]


def capability(code, help_text):
    if code == 0 and 'send-memory-level' in help_text and all(re.search(r'(?<!\w)-'+flag+r'\b', help_text) for flag in 'pl'):
        if not re.search(r'unknown (?:command|option)|not supported|permission denied', help_text, re.I):
            return 'available'
    if re.search(r'unknown command|unrecognized command|invalid command|not supported|command not found', help_text, re.I):
        return 'unsupported'
    return 'unverified'


def service_records(dev, pid):
    owner = re.compile(r'\bpid\s*[:= ]\s*' + str(pid) + r'\b|' + re.escape(BUNDLE) + r'(?![\w.])', re.I)
    event = re.compile(r'memory[\s_-]*(?:level|pressure|warning)|low[\s_-]*memory', re.I)
    result = {}
    for tag in ('AbilityManagerService', 'MemMgrService'):
        code, output = dev.shell('hilog','-x','-T',tag,check=False)
        rows = output.splitlines()
        diagnostics = [line for line in rows if line.strip() and not re.match(r'^\s*(?:\d\d-\d\d |---)',line)]
        result[tag] = dict(code=code, diagnostics=diagnostics, matches=[line for line in rows
                           if owner.search(line) and event.search(line)])
    return result


def compare_pss(samples):
    first = samples['before']
    def identities(sample):
        return sorted((row['pid'],row['ppid'],row['uid'],row['name']) for row in sample['processes'])
    return {stage: sample['attributedPssKiB'] - first['attributedPssKiB']
            if identities(first) == identities(sample) and first['attributedPssKiB'] is not None
            and sample['attributedPssKiB'] is not None else None for stage,sample in samples.items() if stage != 'before'}


class Device:
    def __init__(self, args):
        self.args = args

    def command(self, *args, check=True):
        reply = subprocess.run([self.args.hdc, '-t', self.args.device, *map(str,args)], capture_output=True, text=True, timeout=35)
        output = (reply.stdout + reply.stderr).strip()
        code = reply.returncode or int('[Fail]' in output)
        if check and code:
            raise RuntimeError(f'{args[0]} 失败 ({code}): {output}')
        return code, output

    def shell(self, *args, check=True):
        return self.command('shell', shlex.join(list(map(str,args))), check=check)

    def pid(self):
        value = self.shell('pidof', BUNDLE)[1]
        if not value.isdecimal() or int(value) <= 1:
            raise RuntimeError('无法唯一确认 Ladybird 主进程')
        return int(value)

    def window(self):
        return focus(self.shell('hidumper','-s','WindowManagerService','-a','-a')[1])

    def pss(self, stage):
        folder = self.args.output / ('pss-' + stage)
        subprocess.run([sys.executable, str(HERE.parent/'collect-browser-pss.py'), '--device', self.args.device,
                        '--hdc', self.args.hdc, '--bundle', BUNDLE, '--output-dir', str(folder)],
                       stdout=subprocess.DEVNULL, timeout=180)
        return json.loads((folder/'summary.json').read_text())

    def capture(self, stage, rect):
        path = self.args.output / (stage + '.jpeg')
        remote = '/data/local/tmp/memory-0051-' + uuid.uuid4().hex + '.jpeg'
        try:
            self.shell('snapshot_display','-f',remote)
            self.command('file','recv',remote,path)
        finally:
            self.shell('rm','-f',remote)
        return pixels(path, rect, stage)


def wait_file(path, timeout):
    end = time.monotonic() + timeout
    while not path.exists() and time.monotonic() < end:
        time.sleep(.1)
    if not path.exists():
        raise TimeoutError('缺少本轮页面回执 ' + path.name)
    return json.loads(path.read_text())


def measure(args, dev, report, url, keys):
    def shell(*words): return dev.shell(*words)[1]
    def snapshot(stage):
        page = wait_file(args.output/(keys[stage]+'.json'), 20)
        pid, win, rect = dev.window()
        if pid != dev.pid() or (stage != 'ready' and (pid,win) != identity):
            raise RuntimeError('前台窗口或主进程变化')
        for attempt in range(3):
            screen = dev.capture(stage, rect)
            if screen['matched']: break
            time.sleep(.3)
        report['pages'][stage] = dict(page=page, pid=pid, window=win, rect=rect, screen=screen)
        return pid,win

    level = args.level
    code, help_text = dev.shell('aa','send-memory-level','-h',check=False)
    status = capability(code, help_text)
    if status == 'unverified':
        list_code, commands = dev.shell('aa','help',check=False)
        if list_code == 0 and re.search(r'^\s*start\s', commands, re.M) and 'send-memory-level' not in commands:
            status = 'unsupported'
        report['aaHelp'] = commands
    report['injection'] = dict(capability=status, help=help_text, level=level, state='not-sent')
    shell('aa','start','-b',BUNDLE,'-a','QAbility','-m','entry','--ps','io.qt.appArgsJson',json.dumps([url]))
    try:
        wait_file(args.output/(keys['ready']+'.json'), 5)
    except TimeoutError:
        # Warm QAbility can ignore launch arguments. Navigate a fresh tab using numeric loopback keys.
        owner = dev.pid()
        def require_focus():
            if dev.window()[0] != owner or dev.pid() != owner:
                raise RuntimeError('地址输入前的应用焦点已变化')
        require_focus()
        shell('uitest','uiInput','keyEvent',2072,2036)
        require_focus()
        shell('uitest','uiInput','keyEvent',2072,2017)
        for char in url.removeprefix('http://'):
            code = 2000 + int(char) if char.isdecimal() else {'.':2044, ':':2062}[char]
            keys_down = ['-d',2047,'-d',code,'-u',code,'-u',2047] if char == ':' else ['-d',code,'-u',code]
            shell('uinput','-K',*keys_down)
        require_focus()
        shell('uitest','uiInput','keyEvent',2054)
    identity = snapshot('ready')
    pid, window = identity
    if not report['pages']['ready']['screen']['matched'] or not report['pages']['ready']['page']['secure']:
        raise RuntimeError('初始画面或安全上下文未确认')
    report['serviceLogs'] = {'before': service_records(dev,pid)}
    report['pss']['before'] = dev.pss('before')
    def logs(stage):
        code, raw = dev.shell('hilog','-x','-P',pid,check=False)
        records = notices(raw,pid,level)
        diagnostic = [line for line in raw.splitlines() if line.strip() and not re.match(r'^\s*(?:\d\d-\d\d |---)',line)]
        related = [line for line in raw.splitlines() if re.search(r'onMemoryLevel|memory pressure|notifyMemoryLevel',line,re.I)]
        entry = dict(code=code, diagnostics=diagnostic, matches=records, related=related, lines=len(raw.splitlines()))
        report['logs'][stage] = entry
        return Counter(records), code == 0 and not diagnostic
    previous, baseline_readable = logs('before')
    if status == 'available':
        table = shell('ps','-A','-o','PID,NAME')
        owners = re.findall(r'^\s*' + str(pid) + r'[ \t]+(\S+)\s*$',table,re.M)
        if owners != [BUNDLE] or dev.window()[:2] != identity or dev.pid() != pid:
            raise RuntimeError('注入前 PID、包名或窗口校验失败')
        code, response = dev.shell('aa','send-memory-level','-p',pid,'-l',level,check=False)
        accepted = code == 0 and bool(re.search(r'^send memory level successfully\.?$',response,re.I|re.M))
        report['injection'].update(pid=pid, reply=response, code=code, state='accepted' if accepted else 'rejected')
    for attempt in range(5):
        current, readable = logs('after')
        fresh = list((current-previous).elements()) if baseline_readable and readable else []
        if fresh or report['injection']['state'] != 'accepted': break
        time.sleep(.4)
    report['freshTrimRecords'] = fresh
    report['serviceLogs']['after'] = service_records(dev,pid)
    report['pss']['afterNotice'] = dev.pss('afterNotice')
    if dev.window()[:2] != identity or dev.pid() != pid:
        raise RuntimeError('回桌面前窗口已变化')
    try:
        shell('uitest','uiInput','keyEvent','1')
        for attempt in range(20):
            try:
                other = dev.window()
                if other[0] != pid and other[1] != window: break
            except ValueError:
                pass
            time.sleep(.2)
        else: raise RuntimeError('未观察到其他进程获得焦点')
        report['backgroundFocus'] = other[:2]
    finally:
        shell('aa','start','-b',BUNDLE,'-a','QAbility')
    snapshot('returned')
    report['pss']['returned'] = dev.pss('returned')
    first, last = (report['pages'][name] for name in ('ready','returned'))
    before, after = first['page'], last['page']
    report['samePageRepaint'] = (all(item['screen']['matched'] for item in (first,last)) and
        before['stage'] == 'ready' and after['stage'] == 'returned' and before['secure'] and after['secure'] and
        bool(before['doc']) and before['doc'] == after['doc'] and before['visibility'] == ['visible'] and
        after['visibility'] == ['visible','hidden','visible'] and before['scrollY'] > 0 and before['scrollY'] == after['scrollY'])
    report['pssDeltaKiB'] = compare_pss(report['pss'])
    main_present = all(any(row['pid'] == pid and row['name'] == BUNDLE for row in sample['processes'])
                       for sample in report['pss'].values())
    if not main_present or not report['samePageRepaint'] or None in report['pssDeltaKiB'].values(): return 1
    if status == 'unsupported': return 2
    return 0 if report['injection']['state'] == 'accepted' and fresh else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--device', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--level', type=int, choices=[0,1,2], default=0)
    parser.add_argument('--hdc', default=HDC)
    args = parser.parse_args()
    if not args.device.strip() or args.device.startswith('-') or args.device == 'any': parser.error('需要明确的设备标识')
    args.output.mkdir(parents=True, exist_ok=False)
    dev = Device(args)
    keys = {name:uuid.uuid4().hex for name in ('ready','returned')}
    report = dict(bundle=BUNDLE, device=args.device, pages={}, logs={}, pss={}, exitCode=1)
    try:
        with ExitStack() as cleanup:
            root = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
            page = (HERE/'repaint.html').read_text().replace('READY_TOKEN',keys['ready']).replace('RETURN_TOKEN',keys['returned'])
            (root/'index.html').write_text(page)
            (root/'lifecycle.js').write_bytes((HERE.parent/'window-acceptance/lifecycle.js').read_bytes())
            handler = runpy.run_path(str(HERE.parent/'serve-browser-acceptance.py'))['IsolatedPageHandler']
            server = cleanup.enter_context(ThreadingHTTPServer(('127.0.0.1',0), partial(handler,directory=root,results_dir=args.output)))
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            cleanup.callback(thread.join)
            cleanup.callback(server.shutdown)
            port = f'tcp:{server.server_port}'
            if port in dev.command('fport','ls')[1].split(): raise RuntimeError('回环端口已有转发')
            dev.command('rport',port,port)
            cleanup.callback(dev.command,'fport','rm',port,port)
            result = measure(args,dev,report,f'http://127.0.0.1:{server.server_port}',keys)
        report['exitCode'] = result
    except Exception as error:
        report['error'] = str(error)
    finally:
        report['status'] = {0:'passed', 1:'failed-or-inconclusive', 2:'targeted-injection-unsupported'}[report['exitCode']]
        write(args.output/'summary.json',report)
    print(args.output/'summary.json', 'exit', report['exitCode'])
    return report['exitCode']


if __name__ == '__main__':
    raise SystemExit(main())
