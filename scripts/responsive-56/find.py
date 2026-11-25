"""#56 自由窗查找栏采集与离线回放。矩形使用全屏原图像素。"""
import argparse
import json
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time
import uuid

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SCRIPTS))
from ladybird_focus import focused_window

TARGET = '127.0.0.1:15285'
QUERY = '74063'
TARGET_WIDTHS = {'narrow': 592, 'wide': 608}
HDC = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'
OCR = SCRIPTS.parent / 'build/read-device-screenshot'


def check(value, message):
    if not value:
        raise ValueError(message)


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def read(path):
    return json.loads(path.read_bytes())


def inside(rect, bounds):
    x,y,w,h = rect
    left,top,right,bottom = bounds
    return x <= left < right <= x+w and y <= top < bottom <= y+h


def regions(data, rect):
    return [r for r in data['regions'] if inside(rect,r['bounds'])]


def match(data, rect, pattern):
    matches = re.findall(pattern,' '.join(r['text'] for r in regions(data,rect)),re.I)
    check(len(matches)==1, f'未识别唯一 {pattern}：{matches}')
    return matches[0]


def center(bounds):
    left,top,right,bottom = bounds
    return [(left+right)//2,(top+bottom)//2]


def controls(boxes, rect, side):
    check(set(boxes)=={'field','previous','next','close'}, '缺少查找输入区或按钮')
    for label, bounds in boxes.items():
        check(all(type(v) is int for v in bounds) and inside(rect,bounds),label+' 边界无效')
    field,prev,nxt,close = [boxes[k] for k in ('field','previous','next','close')]
    buttons = [prev,nxt,close]
    check(prev[2]<=nxt[0] and nxt[2]<=close[0] and max(b[1] for b in buttons)<min(b[3] for b in buttons),'按钮次序或交叠')
    if side=='narrow':
        check(field[3]<=min(b[1] for b in buttons),'窄窗未分行')
    else:
        check(field[2]<=prev[0] and max(b[1] for b in boxes.values())<min(b[3] for b in boxes.values()) and center(close)[0]>rect[0]+rect[2]/2 and center(close)[1]<rect[1]+rect[3]/2,'宽窗未在右上方单行')


def observed_layout(boxes, rect):
    side = 'narrow' if boxes['field'][3] <= boxes['previous'][1] else 'wide'
    controls(boxes, rect, side)
    return side


def content_vp(data,rect,density):
    width,ratio = match(data,rect,r'VIEW56\s+(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)')
    return int(width)*float(ratio)/density


def view(data,rect,density,side,legacy=False):
    vp = content_vp(data,rect,density)
    reached = abs(vp-TARGET_WIDTHS[side]) <= 2
    if legacy:
        reached = 596<=vp<600 if side=='narrow' else 600<=vp<=604
    check(reached,f'{side} 页面实宽 {vp:g} vp')
    return vp


def count(data,rect):
    return int(match(data,rect,r'\b([123])\s*of\s*3\b'))


def ime_language(data):
    modes = set()
    for item in data['regions']:
        left,top,_,_ = item['bounds']
        if left < data['width']*.75 or top < data['height']*.85:
            continue
        label = item['text'].strip().strip('。，、,. ').casefold()
        if label in ('中','中文'): modes.add('zh')
        if label in ('英','英文','en','eng'): modes.add('en')
    check(len(modes)==1,f'无法唯一回读输入语言 {modes}')
    return modes.pop()


def mark_ready(data, rect, side):
    if side == 'narrow':
        match(data, rect, r'\bFind in page\b')
    else:
        count(data, rect)
    match(data, rect, r'\bAa\b')


def restore_prompt(data, rect):
    rows = regions(data, rect)
    if not any('ladybird quit unexpectedly' in r['text'].casefold() for r in rows):
        return None
    match(data, rect, r'\bRestore the \d+ tabs? you had open')
    buttons = [r['bounds'] for r in rows if r['text'].strip().casefold() == 'not now']
    check(len(buttons) == 1, '恢复提示中的 Not now 不唯一')
    return buttons[0]


def hdc(*args):
    result = subprocess.run([HDC,'-t',TARGET,*map(str,args)],capture_output=True,text=True,check=True,timeout=35)
    check('[fail]' not in (result.stdout+result.stderr).lower(),result.stdout+result.stderr)
    return result.stdout.strip()


def shell(*args):
    return hdc('shell',shlex.join(list(map(str,args))))


def identify():
    check(shell('param','get','const.product.model')=='emulator' and shell('param','get','const.product.devicetype')=='2in1','要求项目 15285 的 2in1 模拟器')


def density_from(display):
    return float(re.search(r'DensityInCurResolution:\s*([\d.]+)',display)[1])


def live(out):
    identify()
    out.mkdir(parents=True,exist_ok=False)
    pid = shell('pidof','moe.kiwi.ladybird')
    check(pid.isdecimal(),'需要唯一项目 UI PID')
    def focus(label):
        dump = shell('hidumper','-s','WindowManagerService','-a','-a')
        (out/(label+'.windows')).write_text(dump)
        result = focused_window(lambda *_:dump,pid)
        check(result,'项目窗口失焦 '+label)
        return result
    wid, original = focus('initial')
    def current(label):
        window,rect = focus(label)
        check(window==wid,'项目窗口 ID 变化')
        return rect
    display = shell('hidumper','-s','DisplayManagerService','-a','-a')
    (out/'display.txt').write_text(display)
    density = density_from(display)
    write(out/'identity.json',dict(pid=pid,window=wid,target=TARGET,query=QUERY))
    log = []
    def act(label,rect,*args):
        check(current(label+'-before')==rect,'输入前窗口几何变化')
        reply = shell(*args)
        log.append(dict(label=label,args=args,reply=reply)); write(out/'actions.json',log)
    def resize(label,width,height):
        rect = current(label+'-from'); x,y,w,h = rect
        if (width,height)!=(w,h):
            act(label,rect,'uinput','-M','-g',x+w-2,y+h-2,x+width-2,y+height-2,700)
        time.sleep(1)
        return current(label+'-to')
    def capture(label):
        remote = '/data/local/tmp/find56-'+uuid.uuid4().hex+'.jpeg'
        image = out/(label+'.jpeg')
        try:
            shell('snapshot_display','-f',remote); hdc('file','recv',remote,image)
        finally:
            shell('rm','-f',remote)
        raw = subprocess.check_output([OCR,image]); (out/(label+'.json')).write_bytes(raw)
        return json.loads(raw)
    def shot(label,rect):
        check(current(label)==rect,'截图前几何变化')
        data = capture(label)
        check(current(label+'-after')==rect,'截图时几何变化')
        return data
    def basic():
        for attempt in range(4):
            dump = shell('hidumper','-s','WindowManagerService','-a','-a')
            focused = re.search(r'^Focus window: ([0-9]+)$',dump,re.M)
            check(focused,'缺少焦点窗口')
            if int(focused[1])==wid:return
            label = f'ime-basic-{attempt}'
            (out/(label+'.windows')).write_text(dump)
            rows = [line.split() for line in dump.splitlines() if len(line.split())>8 and line.split()[3]==focused[1]]
            check(len(rows)==1 and rows[0][0].startswith('inputmethod'),'焦点不属于输入法首启窗口')
            row=rows[0]; index=row.index('[')+1; x,y,w,h=map(int,row[index:index+4]); options=[]
            for item in regions(capture(label),(x,y,w,h)):
                name=item['text'].strip().casefold()
                if name in ('basic mode','use basic mode','基础模式','cancel','取消'):options.append((name,center(item['bounds'])))
            choices=[item for item in options if item[0] not in ('cancel','取消')] or options
            check(len(choices)==1 and focused[0] in shell('hidumper','-s','WindowManagerService','-a','-a').splitlines(),'基础模式按钮或焦点不符')
            shell('uitest','uiInput','click',*choices[0][1]);time.sleep(1)
        raise ValueError('输入法首启未返回浏览器')
    def key(label,rect,*codes):
        act(label,rect,'uitest','uiInput','keyEvent',*codes)
    def visible_frame(label, rect, verify):
        for index in range(8):
            sample = f'{label}-wait-{index}'
            frame = shot(sample, rect)
            try:
                value = verify(frame)
            except ValueError:
                if index == 7:
                    raise
                time.sleep(.5)
                continue
            for suffix in ('.jpeg','.json','.windows','-after.windows'):
                (out/(label+suffix)).hardlink_to(out/(sample+suffix))
            return value
    def click(label,rect,bounds):
        act(label,rect,'uitest','uiInput','click',*center(bounds))
    def query(label,rect):
        initial = ime_language(shot(label+'-language',rect))
        def toggle(stage):
            act(label+'-'+stage,rect,'uinput','-K','-d',2047,'-u',2047);time.sleep(.5)
        try:
            if initial=='zh':
                toggle('english');check(ime_language(shot(label+'-english',rect))=='en','英文模式未生效')
            key(label+'-select',rect,2072,2017)
            for digit in QUERY:
                code = 2000 + int(digit)
                act(label+'-'+digit,rect,'uinput','-K','-d',code,'-u',code)
            time.sleep(.8)
        finally:
            if initial=='zh' and ime_language(shot(label+'-before-restore',rect))=='en':toggle('restore-ime')
            check(ime_language(shot(label+'-restored',rect))==initial,'输入语言未恢复')
    try:
        for side,width in TARGET_WIDTHS.items():
            target = round(width*density)
            for attempt in range(3):
                rect = resize(f'{side}-resize-{attempt}',target,original[3])
                actual = visible_frame(f'{side}-trial-{attempt}',rect,lambda frame: content_vp(frame,rect,density))
                reached = abs(actual-width) <= 2
                if reached:
                    break
                target = rect[2]+round((width-actual)*density)
            data = shot(side+'-arrive',rect)
            view(data,rect,density,side)
            if side=='narrow':
                match(data,rect,r'\bWAIT56\b')
                dismiss = restore_prompt(data, rect)
                if dismiss:
                    click('dismiss-restore',rect,dismiss)
                    time.sleep(.5)
                    data = shot('probe-ready', rect)
                    check(restore_prompt(data,rect) is None,'恢复提示仍遮挡查找栏')
                    view(data,rect,density,side)
                hits = [r['bounds'] for r in regions(data,rect) if r['text'].strip().lower()=='probe here']
                check(len(hits)==1,'未识别唯一网页输入框')
                click('probe',rect,hits[0]); time.sleep(.6)
                basic()
                match(shot('probe-hit',rect),rect,r'Hit\s+(\d+)\s*,\s*(\d+)\s+Box')
                key('open',rect,2072,2022); time.sleep(.5)
            else:
                count(data,rect)
            visible_frame(side+'-mark',rect,lambda frame: mark_ready(frame,rect,side))
            print(f'{out}/{side}-mark.jpeg：按全屏原图输入 JSON，field/previous/next/close 各填 [左,上,右,下]。',flush=True)
            boxes = json.loads(input()); write(out/(side+'-boxes.json'),boxes)
            actual_layout = observed_layout(boxes,rect)
            write(out/(side+'-layout.json'),dict(expected=side,observed=actual_layout))
            click(side+'-field',rect,boxes['field']); query(side+'-query',rect)
            for stage in ('typed','next','previous','close'):
                if stage!='typed':
                    click(side+'-'+stage,rect,boxes[stage]); time.sleep(.6)
                frame = shot(side+'-'+stage,rect)
                if stage!='close':
                    count(frame,rect)
            if side=='narrow':
                key('reopen',rect,2072,2022); query('carry',rect); count(shot('carry',rect),rect)
    finally:
        check(resize('restore',original[2],original[3])==original,'原窗矩形未恢复')
    return replay(out)


def replay(out):
    identity = read(out/'identity.json')
    query = identity.get('query', 'birch')
    check(query in (QUERY, 'birch'), '未知查找夹具')
    check(identity['target']==TARGET,'目标身份不符')
    density = density_from((out/'display.txt').read_text())
    def rect_for(label):
        dump = (out/(label+'.windows')).read_text()
        window = focused_window(lambda *_: dump,identity['pid'])
        check(window and window[0]==identity['window'],'缺少本窗口焦点 '+label)
        return window[1]
    original = rect_for('initial')
    check(original==rect_for('restore-to'),'恢复几何不符')
    actions = read(out/'actions.json')
    check(len({a['label'] for a in actions})==len(actions),'重复输入标签')
    indices = {a['label']:i for i,a in enumerate(actions)}
    def click(label,rect,point):
        check(rect_for(label+'-before')==rect and actions[indices[label]]['args']==['uitest','uiInput','click',*point],'点击记录或窗口不符 '+label)
    def frame(label,rect):
        check(rect_for(label)==rect==rect_for(label+'-after'),'截图配对几何不符 '+label)
        image = out/(label+'.jpeg')
        data = json.loads(subprocess.check_output([OCR,image]))
        with Image.open(image) as photo:
            check(photo.size==(data['width'],data['height']) and inside((0,0,*photo.size),(rect[0],rect[1],rect[0]+rect[2],rect[1]+rect[3])),'窗口超出截图')
        return data
    result = {}
    for side in ('narrow','wide'):
        rect = rect_for(side+'-arrive')
        arrive = frame(side+'-arrive',rect)
        vp = view(arrive,rect,density,side,legacy=query=='birch')
        boxes = read(out/(side+'-boxes.json')); actual_layout = observed_layout(boxes,rect)
        mark = frame(side+'-mark',rect)
        if side=='narrow':
            match(arrive,rect,r'\bWAIT56\b')
            if 'dismiss-restore' in indices:
                dismiss = restore_prompt(arrive,rect)
                check(dismiss is not None,'缺少与关闭操作对应的恢复提示')
                click('dismiss-restore',rect,center(dismiss))
                arrive = frame('probe-ready',rect)
                check(restore_prompt(arrive,rect) is None,'恢复提示未关闭')
            hits = [r for r in regions(arrive,rect) if r['text'].strip().lower()=='probe here']
            check(len(hits)==1,'网页输入框命中歧义'); click('probe',rect,center(hits[0]['bounds']))
            receipt = frame('probe-hit',rect)
            cx,cy,x,y,w,h = map(int,match(receipt,rect,r'Hit\s+(\d+)\s*,\s*(\d+)\s+Box\s+(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)'))
            check(x<=cx<x+w and y<=cy<y+h,'实际事件落点超出页面输入框')
            result['pageInput'] = dict(cssRect=[x,y,w,h],cssClick=[cx,cy],screenClick=center(hits[0]['bounds']))
            carry = count(frame('carry',rect),rect)
        else:
            check(count(arrive,rect)==carry,'跨断点命中未保留')
            carry_end = indices.get('carry-restore-ime',indices['carry-'+query[-1]])
            crossing = actions[carry_end+1:indices['wide-field']]
            check(crossing and all(a['label'].startswith('wide-resize-') and a['args'][:3]==['uinput','-M','-g'] for a in crossing),'跨断点输入不符')
        left,top,right,bottom = boxes['field']; edit = (left,top,right-left,bottom-top)
        match(mark,edit,rf'\b(?:Find in page|{query})\b')
        for action in ('field','next','previous','close'):
            click(side+'-'+action,rect,center(boxes[action]))
        order = [indices[side+'-'+a] for a in ('field','next','previous','close')]
        check(order==sorted(order),'查找控件点击顺序不符')
        typed = frame(side+'-typed',rect)
        tokens = [row for row in regions(typed,rect) if re.fullmatch(rf'(?:Q *)?{query}',row['text'].strip(),re.I)]
        check(sum(left<=center(row['bounds'])[0]<right and top<=center(row['bounds'])[1]<bottom for row in tokens)==1,'输入区未识别唯一完整查找词')
        counts = [count(typed,rect)]+[count(frame(side+'-'+s,rect),rect) for s in ('next','previous')]
        check(counts[1]==counts[0]%3+1 and counts[2]==counts[0],'前后命中状态错误')
        closed = frame(side+'-close',rect)
        check(not re.search(r'\b[123]\s*of\s*3\b|\bFind in page\b',' '.join(r['text'] for r in regions(closed,rect)),re.I),'点击关闭后查找栏仍在')
        view(closed,rect,density,side,legacy=query=='birch')
        result[side] = dict(contentVp=vp,windowRect=rect,controls=boxes,matches=counts,observedLayout=actual_layout)
    check(all(result[side]['observedLayout']==side for side in ('narrow','wide')),f'实际布局与断点不符，已回放点击与命中：{result}')
    return result


def baseline(out):
    rows = read(out/'summary.json'); density = density_from((out/'display.txt').read_text())
    expected = [(360,780),(600,900),(840,950),(1280,800),(1500,950),(780,360)]
    check([tuple(r['requested']) for r in rows]==expected,'五档及横屏缺样本')
    def focus(label,pid):
        dump = (out/(label+'-windows.txt')).read_text()
        return focused_window(lambda *_:dump,pid)
    initial = focus('before',rows[0]['pid']);check(initial and focus('restore',rows[0]['pid'])==initial,'原窗口未恢复')
    for row,(w,h) in zip(rows,expected):
        label = f'{w}x{h}'; rect = row['rect']; x,y,pw,ph = rect
        loader = read(out/(label+'-loader.json'))
        check(row['pid']==rows[0]['pid']==loader['pid'] and focus(label,row['pid'])==(initial[0],tuple(rect)),'窗口身份不符 '+label)
        wins = [q for q in loader['windows'] if q['class']=='Ladybird::BrowserWindow'];check(len(wins)==1,'主窗不唯一')
        qt = wins[0]
        check([qt['width'],qt['height']]==row['qt'] and qt['devicePixelRatio']==row['dpr'] and qt['safeAreaMargins']==row['safeArea'] and qt['fontHeight']==row['fontHeight'],'Qt 原件不匹配')
        check(max(abs(pw/density-w),abs(ph/density-h))<=1 and row['actualVp']==[round(pw/density,2),round(ph/density,2)],'未达到实际尺寸 '+label)
        with Image.open(out/(label+'.jpeg')) as photo, Image.open(out/(label+'-window.png')) as crop:
            check(inside((0,0,*photo.size),(x,y,x+pw,y+ph)) and crop.size==(pw,ph),'截图裁切不全 '+label)
    return [row['actualVp'] for row in rows]


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=('matrix','matrix-replay','find','find-replay'))
    parser.add_argument('directory',type=Path)
    args = parser.parse_args()
    if args.mode=='find':
        def interrupt(*_):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM,interrupt)
    if args.mode=='matrix':
        identify()
        subprocess.run([sys.executable,SCRIPTS/'collect-responsive-window.py','--device',TARGET,'--output-dir',args.directory],check=True)
    result = (baseline if args.mode.startswith('matrix') else live if args.mode=='find' else replay)(args.directory)
    print(json.dumps(result,ensure_ascii=False,indent=2))
