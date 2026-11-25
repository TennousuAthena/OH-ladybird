"""Collect browser chrome and matchMedia evidence on an explicitly selected 2in1."""

import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid

from PIL import Image, ImageStat
import run as tablet


SETTINGS = 'com.huawei.hmos.settings'
DARK = 'Setting.DarkMode.open_all_day.switch.result'
SCHEDULE = 'Setting.DarkMode.timed_on.timeOn.result'


def write(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temp.replace(path)


def focused(bundle):
    pid = tablet.hdc('shell', 'pidof ' + bundle + ' || true')
    dump = tablet.shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
    focus = re.search(r'^Focus window:\s*(\d+)$', dump, re.M)
    if pid.isdecimal() and focus:
        rows = re.findall(r'^\S+\s+\d+\s+' + pid + r'\s+' + focus[1] +
                          r'\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+\[\s*([-\d ]+)\]', dump, re.M)
        if len(rows) == 1:
            return dict(pid=pid, window=focus[1], rect=list(map(int, rows[0].split())))
    raise RuntimeError('当前焦点窗口不属于 ' + bundle)


def foreground(bundle):
    ability = 'QAbility' if bundle == tablet.BUNDLE else SETTINGS + '.MainAbility'
    tablet.shell('aa', 'start', '-b', bundle, '-a', ability)
    time.sleep(.6)
    for _ in range(12):
        try:
            return focused(bundle)
        except RuntimeError:
            time.sleep(.25)
    return focused(bundle)


def system_mode(out, label, remote):
    foreground(SETTINGS)
    for _ in range(10):
        focused(SETTINGS)
        tablet.shell('uitest', 'dumpLayout', '-b', SETTINGS, '-p', remote)
        tree = json.loads(tablet.shell('cat', remote))
        def flatten(node):
            yield node['attributes']
            for child in node['children']:
                yield from flatten(child)
        items = list(flatten(tree))
        def unique(key):
            found = [row for row in items if row.get('id') == key]
            return found[0] if len(found) == 1 else None
        scheduled, all_day = unique(SCHEDULE), unique(DARK)
        if scheduled and all_day:
            if any(row['type'] != 'Toggle' or row['checked'] not in ('true','false') for row in (scheduled, all_day)):
                raise ValueError('无法核对系统开关')
            state = {'scheduled': scheduled['checked'], 'allDay': all_day['checked']}
            write(out / (label + '-system.json'), state)
            if state['scheduled'] == 'true':
                raise ValueError('系统已启用定时外观，保留原配置')
            return 'dark' if state['allDay'] == 'true' else 'light'
        entry = unique('Setting.Display.display_setting.dark_mode.title') or unique('display_settings.title')
        if entry:
            left, top, right, bottom = map(int, re.findall(r'-?\d+',entry['bounds']))
            focused(SETTINGS)
            tablet.shell('uitest','uiInput','click',(left+right)//2,(top+bottom)//2)
        time.sleep(.4)
    raise RuntimeError('2in1 系统设置未显示两个可核对的外观开关')


def main():
    parser = argparse.ArgumentParser()
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument('--had', metavar='TARGET')
    target.add_argument('--own-emulator', action='store_true')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--recover', action='store_true', help='恢复现有证据目录中记录的系统外观和前台')
    parser.add_argument('--ocr', type=Path, default=Path('build/read-device-screenshot'))
    parser.add_argument('--install-hap', type=Path, help='在已确认空闲且系统设置位于前台后覆盖安装本轮实包')
    parser.add_argument('--baseline', type=Path, help='本轮覆盖安装前的两份设置原件')
    args = parser.parse_args()
    if bool(args.install_hap) != bool(args.baseline) or (args.install_hap and (not args.had or args.recover)):
        parser.error('正式包验收需要 --had、--install-hap、--baseline')
    tablet.TARGET = args.had or '127.0.0.1:15285'
    model = tablet.shell('param','get','const.product.model')
    if model != ('HAD-W32' if args.had else 'emulator') or tablet.shell('param','get','const.product.devicetype') != '2in1':
        raise RuntimeError('设备身份不符')
    if args.own_emulator:
        lines = subprocess.check_output(['ps','-axo','command='], text=True).splitlines()
        if not any(re.search(r'/tools/emulator/Emulator -start Ladybird_2in1_26 .*?-hdcPort 15285(?: |$)', line) for line in lines):
            raise RuntimeError('自有 2in1 实例未运行')
    out = args.output
    path = out / 'result.json'
    if args.recover:
        report = json.loads(path.read_text())
        if report['target'] != tablet.TARGET or report['model'] != model:
            raise ValueError('恢复记录与设备不符')
    else:
        out.mkdir(parents=True,exist_ok=False)
        if tablet.hdc('shell', 'pidof ' + tablet.BUNDLE + ' || true'):
            print('请保存并正常退出 Ladybird，在系统设置前台开始，以保留原会话')
            raise SystemExit(3)
        try:
            original_focus = focused(SETTINGS)
        except RuntimeError:
            print('请让系统设置处于前台，再运行外观专项')
            raise SystemExit(3)
        report = dict(model=model,target=tablet.TARGET,originalBundle=SETTINGS,
                      originalFocus=original_focus,stages={},events=[])
        if args.install_hap:
            names = ('browser-experimental.json', 'browser-performance-options.json')
            originals = {name: (args.baseline/name).read_bytes() for name in names}
            with args.install_hap.open('rb') as stream:
                report['hapSha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
    original = report['originalFocus']
    def save():
        write(path,report)
    def check_files(label):
        directory = out / label
        directory.mkdir()
        for name, original_bytes in originals.items():
            tablet.hdc('file','recv','-b',tablet.BUNDLE,'/data/storage/el2/base/files/'+name,directory/name)
            if (directory/name).read_bytes() != original_bytes:
                raise RuntimeError('设置与安装前原件不同：' + name)
    def browser():
        now = focused(tablet.BUNDLE)
        if any(now[key] != report['browserFocus'][key] for key in ('pid','window')):
            raise RuntimeError('前台已离开原浏览器窗口')
        return now['rect']
    remote = '/data/local/tmp/appearance-' + uuid.uuid4().hex
    def shot(label, markers):
        file = out / (label+'.jpeg')
        for _ in range(8):
            time.sleep(.4)
            x,y,w,h = browser()
            tablet.shell('snapshot_display','-f',remote+'.jpeg')
            tablet.hdc('file','recv',remote+'.jpeg',file)
            browser()
            with Image.open(file) as image:
                crop = out / 'window.png'
                image.crop((x,y,x+w,y+h)).save(crop)
            try:
                regions = json.loads(subprocess.check_output([args.ocr,crop],timeout=20))['regions']
            finally:
                crop.unlink(missing_ok=True)
            for row in regions:
                row['bounds'] = [coord + (x if i%2==0 else y) for i,coord in enumerate(row['bounds'])]
            write(out/(label+'-ocr.json'),regions)
            matched = [[r for r in regions if re.search(pattern,r['text'],re.I)] for pattern in markers]
            if all(len(group)==1 for group in matched):
                return [group[0]['bounds'] for group in matched]
        raise RuntimeError(f'{label} 缺少唯一可见文字 {markers}')
    def color(label, rect):
        with Image.open(out/(label+'.jpeg')) as image:
            return dict(roi=rect,rgb=ImageStat.Stat(image.convert('RGB').crop(rect)).median)
    def restore():
        try:
            if 'original' in report:
                if report.get('changeArmed'):
                    tablet.set_mode(report['original'])
                report['finalMode'] = system_mode(out,'final',remote+'.json')
                if report['finalMode'] != report['original']:
                    raise RuntimeError('系统外观恢复回读不一致')
                report['changeArmed'] = False
        finally:
            try:
                if report.get('startedBrowser'):
                    current = tablet.shell('pidof',tablet.BUNDLE)
                    if current and current == report.get('browserFocus',{}).get('pid'):
                        tablet.shell('aa','force-stop',tablet.BUNDLE)
                final = foreground(report['originalBundle'])
                report['finalFocus'] = final
                if any(original[k] != final[k] for k in ('pid','window')):
                    raise RuntimeError('原前台 PID 或窗口未恢复')
                if report.get('hapSha256'):
                    for _ in range(20):
                        if not tablet.hdc('shell', 'pidof ' + tablet.BUNDLE + ' || true'):
                            break
                        time.sleep(.25)
                    else:
                        raise RuntimeError('浏览器未恢复到专项开始前的退出状态')
                    report['browserExited'] = True
            finally:
                save()
    def interrupt(*unused):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,interrupt)
    with ExitStack() as stack:
        stack.callback(tablet.shell,'rm','-f',remote+'.jpeg',remote+'.json')
        def finish(error_type,error,traceback):
            if error_type:
                report['error'] = f'{error_type.__name__}: {error}'
            restore()
        stack.push(finish)
        save()
        if args.recover:
            return
        report['original'] = initial = system_mode(out,'original',remote+'.json')
        save()
        if args.install_hap:
            focused(SETTINGS)
            if tablet.hdc('shell', 'pidof ' + tablet.BUNDLE + ' || true'):
                raise RuntimeError('浏览器已启动，停止覆盖安装')
            install = tablet.hdc('install','-r',args.install_hap)
            (out/'install.log').write_text(install)
            if 'install bundle successfully' not in install.lower():
                raise RuntimeError('缺少本包覆盖安装成功回执')
        url = stack.enter_context(tablet.serve(report['events']))
        report['startedBrowser'] = True
        save()
        tablet.shell('aa','start','-a','QAbility','-b',tablet.BUNDLE,'-m','entry','--ps','io.qt.appArgsJson',json.dumps([url]))
        for attempt in range(24):
            time.sleep(.4)
            try:
                report['browserFocus'] = focused(tablet.BUNDLE)
                break
            except RuntimeError:
                if attempt==23:
                    raise
        save()
        if args.install_hap:
            check_files('before-appearance')
        for label, expected in [('original',initial),('opposite','dark' if initial=='light' else 'light'),('restored',initial)]:
            row = report['stages'][label] = dict(expected=expected)
            if label != 'original':
                browser()
                report['changeArmed'] = True
                save()
                tablet.set_mode(expected)
            for attempt in range(8):
                address, = shot(label,[r'127\.0\.0\.1'])
                x,y,w,h = browser()
                with Image.open(out/(label+'.jpeg')) as image:
                    for name,frac,palette in [('scheme',.25,tablet.SCHEME),('count',.75,dict(enumerate(tablet.EVENTS)))]:
                        cx,cy=x+int(frac*w),y+h//2
                        row[name]=tablet.nearest(ImageStat.Stat(image.convert('RGB').crop((cx-4,cy-4,cx+4,cy+4))).median,palette)
                if row['scheme'] == expected and row['count'] == len(report['stages'])-1:
                    break
            left,top,right,bottom = address
            size = bottom-top
            row['toolbar'] = color(label,[x+w*3//4,top,x+w*4//5,bottom])
            row['focus'] = focused(tablet.BUNDLE)
            tab_y = (top+bottom)//2 - round(size*2.6)
            if not y < tab_y < top or size < 10:
                raise ValueError('无法定位标签栏')
            browser()
            tablet.shell('uitest','uiInput','click',x+round(size*1.45),tab_y)
            menu_label=label+'-menu'
            history,bookmarks=shot(menu_label,['^History$','^Bookmarks$'])
            row['menu']=color(menu_label,[history[0],history[1],max(history[2],bookmarks[2])+30,bookmarks[3]])
            menu_regions = json.loads((out/(menu_label+'-ocr.json')).read_text())
            choices = [r['bounds'] for r in menu_regions if r['text'].casefold()=='settings'
                       and abs(r['bounds'][0]-history[0])<size and r['bounds'][1]>bookmarks[3]]
            if len(choices)!=1:
                raise RuntimeError('菜单中无法唯一定位 Settings')
            settings_item, = choices
            browser()
            tablet.shell('uitest','uiInput','click',(settings_item[0]+settings_item[2])//2,(settings_item[1]+settings_item[3])//2)
            settings_label=label+'-settings'
            _,appearance,memory,fixture=shot(settings_label,['about:settings','^Appearance$','^Memory$',r'系统外观实测'])
            row['settings']=color(settings_label,[appearance[0],appearance[1],max(memory[2],appearance[2])+10,memory[3]])
            if fixture[3] > top:
                raise ValueError('测试标签不在标签栏')
            browser()
            tablet.shell('uitest','uiInput','click',(fixture[0]+fixture[2])//2,(fixture[1]+fixture[3])//2)
            shot(label+'-returned',[r'127\.0\.0\.1'])
            row['system']=system_mode(out,label,remote+'.json')
            foreground(tablet.BUNDLE)
            browser()
            save()
        events=report['events']
        rows=list(report['stages'].values())
        report['pagePassed'] = (len(events)==3 and len({e['documentId'] for e in events})==1 and
                                all(e['count']==i and e['dark']==(r['expected']=='dark') and r['count']==i and r['scheme']==r['expected']==r['system'] for i,(e,r) in enumerate(zip(events,rows))))
        for surface in ('toolbar','menu','settings'):
            report[surface+'Passed']=all(max(r[surface]['rgb'])<100 if r['expected']=='dark' else min(r[surface]['rgb'])>160 for r in rows)
        if not all(report[k+'Passed'] for k in ('page','toolbar','menu','settings')):
            raise RuntimeError('外观或网页 change 对照未通过，见 result.json')
        if args.install_hap:
            check_files('after-appearance')


if __name__=='__main__':
    main()
