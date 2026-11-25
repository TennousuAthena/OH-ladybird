"""在项目专用 API 26 平板、手机逐台复验最终双包；replay 只读主机证据。"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid

from PIL import Image


SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
pair = runpy.run_path(str(SCRIPTS/'final-pair-regression.py'))
read, digest, require = (pair[key] for key in ('read','digest','require'))
STUDIO = Path('/Applications/DevEco-Studio.app/Contents')
EMU = STUDIO/'tools/emulator/Emulator'
HDC = STUDIO/'sdk/default/openharmony/toolchains/hdc'
BUNDLE = 'moe.kiwi.ladybird'
TARGETS = {'tablet': ('Ladybird_Tablet_26', 15283), 'phone': ('Ladybird_Phone_26', 15281)}


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def command(*args, timeout=60):
    result = subprocess.run(list(map(str,args)), capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout)
    require(result.returncode == 0 and '[fail]' not in (result.stdout+result.stderr).lower(),
            f'{args[:2]}: {result.stdout} {result.stderr}')
    return result.stdout.strip()


def until(check, seconds):
    deadline = time.monotonic()+seconds
    while True:
        try:
            return check()
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
            if time.monotonic() >= deadline:
                raise RuntimeError(str(error)) from error
            time.sleep(1)


def listener(port):
    result = subprocess.run(['/usr/sbin/lsof','-nP','-t',f'-iTCP:{port}','-sTCP:LISTEN'], capture_output=True, text=True)
    require(result.returncode in (0,1) and not result.stderr.strip(), '无法读取端口占用')
    return set(map(int,result.stdout.split()))


def inventory():
    return json.loads(command(EMU,'-list','-details'))


def idle():
    rows = inventory()
    require(rows and all(str(row['isRunning']).lower() == 'false' for row in rows), '已有模拟器任务')
    require(not any(listener(port) for _,port in TARGETS.values()), '项目模拟器端口已有监听')
    require(not active_launchers(), '已有启动中的模拟器进程')
    for kind,(name,_) in TARGETS.items():
        require(any(row['name']==name and row['deviceType']==kind and row['os.apiVersion'].startswith('26.') for row in rows), '缺少 API 26 实例 '+name)
    return rows


def active_launchers():
    rows = command('ps','-axo','pid=,command=').splitlines()
    return {int(fields[0]) for row in rows if len(fields := row.split()) >= 4 and
            fields[1].endswith('/tools/emulator/Emulator') and '-start' in fields[2:]}


@contextmanager
def instance(kind, directory):
    name, port = TARGETS[kind]
    target = f'127.0.0.1:{port}'
    write(directory/'before.json', idle())
    with (directory/'emulator.log').open('x') as log:
        proc = subprocess.Popen([EMU,'-start',name,'-hdcPort',str(port),'-bootMode','coldboot'], stdout=log, stderr=subprocess.STDOUT)
        def own():
            require(proc.poll() is None, '本轮模拟器启动进程已退出')
            require(active_launchers() == {proc.pid}, '尚未取得独占启动进程或有其他模拟器任务')
            pids = listener(port)
            require(len(pids)==1, '等待本轮 HDC 监听')
            pid = pids.pop()
            while pid > 1 and pid != proc.pid:
                pid = int(command('ps','-p',pid,'-o','ppid='))
            require(pid == proc.pid, '监听者不属于本轮启动进程')
        try:
            until(own,120)
            def hdc(*args):
                own()
                return command(HDC,'-t',target,*args,timeout=180)
            def identity():
                own()
                command(HDC,'tconn',target)
                require(hdc('shell','param get const.product.model')=='emulator' and
                        hdc('shell','param get const.product.devicetype')==kind,'启动中或模拟器身份不符')
                require(hdc('shell','param get bootevent.boot.completed')=='true', '等待系统完成冷启动')
            until(identity,120)
            yield hdc
        finally:
            if proc.poll() is None and proc.pid in active_launchers():
                command(EMU,'-stop',name)
                proc.wait(timeout=90)
            write(directory/'after.json', until(idle,45))


def geometry(kind, report, dump, image):
    focus = re.search(r'^Focus window: (\d+)$',dump,re.M)
    require(focus is not None, '窗口未聚焦')
    frames = {}
    for line in dump.splitlines():
        cols = line.split()
        if len(cols)<15 or '[' not in cols or not cols[7].lstrip('-').isdigit() or int(cols[7])<0:
            continue
        start = cols.index('[')+1
        rect = list(map(int,cols[start:start+4]))
        if cols[0].startswith('ladybird') and cols[2:4] == [str(report['pid']),focus[1]]:
            frames['app'] = rect
        for prefix in ('SCBStatusBar','SCBGestureNavBar'):
            if cols[0].startswith(prefix):
                frames[prefix] = rect
    left,top,width,height = frames['app']
    with Image.open(image) as shot:
        require(shot.size == (width,height) and left==top==0, '焦点窗口与全屏截图不符')
        shot.verify()
    status = frames.get('SCBStatusBar',[0,0,0,0])[3]
    bottom = frames['SCBGestureNavBar'][1]
    require(0 <= status < bottom < height, '系统栏几何不符')
    fallback = kind=='phone' and report['stage']=='native child processes unsupported'
    wins = [w for w in report['windows'] if w.get('class') == ('QWidget' if fallback else 'Ladybird::BrowserWindow')]
    require(len(wins)==1,'缺少唯一 Qt 主窗口')
    win = wins[0]
    if fallback:
        require(win['webContentViews']==0,'手机能力提示不符')
    else:
        require(report['stage']=='executing upstream Qt frontend' and 'Welcome' in win['title'] and win['webContentViews']>0,'浏览器欢迎页未就绪')
    dpr = win['devicePixelRatio']
    require(dpr > 0 and abs(width-win['width']*dpr)<=dpr and abs(bottom-status-win['height']*dpr)<=dpr,
            'Qt 客户区未与系统栏避让范围对齐')
    require(len(win['safeAreaMargins'])==4 and min(win['safeAreaMargins'])>=0 and win['fontHeight']>0,'缺少安全边距或字号')
    return dict(pid=report['pid'],window=focus[1],orientation='landscape' if width>height else 'portrait',
                display=[width,height], top=status,bottom=height-bottom,qt=[win['width'],win['height']],
                dpr=dpr,safeArea=win['safeAreaMargins'],fontHeight=win['fontHeight'],surface='能力提示' if fallback else '浏览器欢迎页')


def verify_phone(image, ocr):
    regions = json.loads(command(ocr,image))['regions']
    words = ''.join(''.join(row['text'].split()) for row in regions)
    require('不支持原生子进程' in words and '无法打开网页' in words,'手机未显示完整能力提示')
    return words


def measure(kind, hdc, hap, directory, ocr):
    name,_ = TARGETS[kind]
    token = uuid.uuid4().hex
    remote = '/data/local/tmp/mobile-'+token+'.jpeg'
    def shell(*args):
        return hdc('shell',shlex.join(list(map(str,args))))
    install = hdc('install','-r',hap)
    (directory/'install.log').write_text(install)
    require('install bundle successfully' in install.lower(),'覆盖安装失败')
    shell('aa','force-stop',BUNDLE)
    def start():
        reply = shell('aa','start','-b',BUNDLE,'-a','QAbility','-m','entry','--ps','io.qt.appArgsJson',
                      json.dumps(['--diagnostic-run-id='+token,'--diagnostic-snapshots']))
        with (directory/'start.log').open('a') as log:
            print(token,reply,file=log)
        require('start ability successfully' in reply.lower(), '启动未成功 '+reply)
    until(start,45)
    def capture(label, initial=None):
        loader = directory/(label+'-loader.json')
        hdc('file','recv','-b',BUNDLE,'/data/storage/el2/base/files/browser-loader-report.json',loader)
        report = read(loader)
        require(report.get('diagnosticRunId')==token and str(report['pid'])==shell('pidof',BUNDLE),'非当前启动报告')
        dump = shell('hidumper','-s','WindowManagerService','-a','-a')
        (directory/(label+'-windows.txt')).write_text(dump)
        shell('snapshot_display','-f',remote)
        image = directory/(label+'.jpeg')
        hdc('file','recv',remote,image)
        row = geometry(kind,report,dump,image)
        if initial:
            require((row['pid'],row['window'])==(initial['pid'],initial['window']), '旋转跨越进程或窗口')
            require(row['display']==(initial['display'][::-1] if label=='rotated' else initial['display']), '方向尚未就绪')
        if row['surface']=='能力提示':
            row['prompt'] = verify_phone(image,ocr)
        return row
    try:
        first = until(lambda:capture('initial'),60)
        command(EMU,'-instance',name,'-rotation','left')
        try:
            rotated = until(lambda:capture('rotated',first),45)
        finally:
            command(EMU,'-instance',name,'-rotation','right')
            restored = until(lambda:capture('restored',first),45)
    finally:
        shell('rm','-f',remote)
    write(directory/'geometry.json',[first,rotated,restored])
    if kind=='tablet':
        with (directory/'appearance.log').open('x') as log:
            task = subprocess.Popen([sys.executable,SCRIPTS/'tablet-appearance/run.py',directory/'appearance'],
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            try:
                require(task.wait(timeout=600)==0, '平板外观专项失败，见 appearance.log')
            finally:
                if task.poll() is None:
                    task.terminate()
                    task.wait(timeout=120)
        result = read(directory/'appearance/result.json')
        require(result['original']==result['restoredReadback'] and all(result[key] is True for key in ('sameWindow','pagePassed','toolbarPassed')), '平板外观或恢复未通过')
    return first['surface']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('run','replay'))
    parser.add_argument('--pair',type=Path)
    parser.add_argument('--handoff',type=Path,default=ROOT/'build/tablet-appearance-coordination/gauss-ready.txt')
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--ocr',type=Path,default=ROOT/'build/read-device-screenshot')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(mode=0o700,parents=True)
    if args.mode=='replay':
        samples = ROOT/'build/mobile-adaptation-0045'
        rows = {}
        for kind in TARGETS:
            rows[kind] = []
            for orientation in ('landscape','portrait'):
                base = kind+'-'+orientation
                image = samples/(base+'.jpeg')
                row = geometry(kind,read(samples/(base+'-loader.json')),(samples/(base+'-windows.txt')).read_text(),image)
                require(row['orientation']==orientation,'历史方向不符')
                if row['surface']=='能力提示':
                    row['prompt'] = verify_phone(image,args.ocr)
                rows[kind].append(row)
            require(len({(r['pid'],r['window']) for r in rows[kind]})==1,'历史窗口身份不符')
        write(out/'replay.json',rows)
        return
    if not args.pair:
        parser.error('run 需要 --pair 正式双包目录')
    for tool in (args.ocr, EMU, HDC):
        require(tool.is_file() and os.access(tool,os.X_OK), '缺少主机程序 '+str(tool))
    packages = {}
    latest = 0
    for edition,preset in [('normal','ohos-browser'),('gpu','ohos-browser-webgl-shared-gpu')]:
        root = args.pair/preset
        proof = root/'qt-plugin.json'
        hap = Path(shutil.copyfile(root/pair['SIGNED'],out/(edition+'.hap')))
        sha = digest(hap)
        require(sha==read(proof)['hapSha256'],'实包与正式回执不符')
        packages[edition] = (hap,sha)
        latest = max(latest,proof.stat().st_mtime)
    require(packages['normal'][1]!=packages['gpu'][1],'两包相同')
    handoff = args.handoff.read_text()
    current = handoff.strip().split('\n\n')[0]
    require((args.handoff.stat().st_mtime>=latest or '最终双包' in current) and '释放' in current and
            ('全部模拟器' in current or all(str(port) in current for _,port in TARGETS.values())) and
            not any(word in current for word in ('尚未释放','未释放','待释放')),
            '需要本轮 Gauss 对两台或全部模拟器的释放回执')
    (out/'handoff.txt').write_text(handoff)
    def interrupt(*unused):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    coordination = ROOT/'build/tablet-appearance-coordination'
    coordination.mkdir(parents=True, exist_ok=True)
    with (coordination/'final-mobile.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        results = {kind:{edition:dict(status='未执行',hapSha256=sha) for edition,(_,sha) in packages.items()} for kind in TARGETS}
        write(out/'summary.json',results)
        for kind in TARGETS:
            directory = out/kind
            directory.mkdir()
            try:
                with instance(kind,directory) as hdc:
                    for edition,(hap,sha) in packages.items():
                        run = directory/edition
                        run.mkdir()
                        row = results[kind][edition]
                        try:
                            row['surface'] = measure(kind,hdc,hap,run,args.ocr)
                            row['status'] = '通过'
                        except BaseException as error:
                            row.update(status='失败',reason=str(error) or type(error).__name__)
                            raise
                        finally:
                            write(out/'summary.json',results)
            except BaseException as error:
                results[kind]['instanceError'] = str(error) or type(error).__name__
                write(out/'summary.json',results)
                raise


if __name__ == '__main__':
    main()
