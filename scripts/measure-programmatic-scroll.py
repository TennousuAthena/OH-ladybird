"""Collect OS PresentFence measurements of page-driven scrolling in two project windows."""
import argparse
from functools import partial
import hashlib
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import subprocess
import time
import uuid

from command_timing import Timeline
from mirror_project import project_arm
from renderer_guard import renderer_guard

HERE = Path(__file__).resolve().parent
fixture = HERE.parent / 'probes/browser/scroll-comparison.html'
performance = runpy.run_path(str(HERE/'final-performance.py'))
from audited_speedometer import EXPRESSIONS
from serve import MediaHandler

PAGE_SHA256 = '4c17ff19ca71d3d0bd8fac7b9e6bd2b1c533975e7ee117e6779840531ae56b80'
ZERO_HIT = 'audited-zero-hit'
conditions = runpy.run_path(str(HERE/'media-measure/conditions.py'))
guard = runpy.run_path(str(HERE/'input_guard.py'))
project_surface = runpy.run_path(str(HERE/'collect-browser-scroll.py'))['project_surface']
analyze = runpy.run_path(str(HERE/'analyze-present-fences.py'))['analyze']
read, require, save = performance['read'], performance['require'], performance['write_record']
BROWSERS = {'ladybird': ('moe.kiwi.ladybird','QAbility','Surface','Ladybird/'),
            'system': ('com.huawei.hmos.browser','MainAbility','RosenWeb','HuaweiBrowser/')}


def presented(receipt, rid, browser, trace, node, directory):
    require(receipt['runId'] == rid and receipt['trusted'] is True and 'error' not in receipt and
            receipt['fixture'] == 'scroll-frames-v1' and receipt['samples'] == 180 and
            BROWSERS[browser][3] in receipt['userAgent'], '程序化滚动网页回执不符')
    begin, end = receipt['begin'], receipt['end']
    for stamp, frame in ((begin,30),(end,210)):
        require(stamp['frame'] == frame and abs(stamp['y'] - frame*16) <= 1, '滚动端点不符')
    duration = end['wallMs'] - begin['wallMs']
    require(duration > 0 and abs(duration - (end['monotonicMs']-begin['monotonicMs'])) <= 4, '页面时钟不一致')
    first = sync = None
    with trace.open(errors='replace') as stream:
        for line in stream:
            if first is None:
                first = re.search(r'\s(\d+[.]\d+): tracing_mark_write:', line)
            if 'trace_event_clock_sync: realtime_ts=' in line:
                sync = re.search(r'(\d+[.]\d+): tracing_mark_write: trace_event_clock_sync: realtime_ts=(\d+)', line)
    require(first and sync, '缺少轨迹起点或设备实时时钟同步点')
    offset = float(sync[1]) - int(sync[2])/1000
    start, stop = begin['wallMs']/1000+offset, end['wallMs']/1000+offset
    require(float(first[1]) <= start < stop <= float(sync[1]), '页面测量区间未被轨迹覆盖')
    result = analyze(trace, int(node), start, stop)
    save(directory/'present.json',result)
    require(result['valid'], '呈现帧匹配不足')
    frames = result.pop('frames')
    count = sum(start <= frame['waitEndSeconds'] <= stop for frame in frames)
    require(count >= 2, '区间内没有足够的呈现帧')
    return dict(result, intervalFps=count/(stop-start), presentedInInterval=count,
                start=start, end=stop, traceClockOffsetSeconds=offset, refreshHz=sorted({f['refreshHz'] for f in frames}))


def scroll_server(pages, results):
    body = (pages/fixture.name).read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    hits = [term for term in EXPRESSIONS if term.encode() in body]
    save(pages.parent/'static-audit.json', dict(page=fixture.name, sha256=digest, expressions=EXPRESSIONS, hits=hits,
                                              workload='fps', files={fixture.name:digest},
                                              auditedRevision='52241efab697ab2f2faf12211cb9dde154248093'))
    require(not hits and digest == PAGE_SHA256, '滚动页面哈希或无音频静态审计不符')
    results.mkdir()

    class Handler(MediaHandler):
        def do_GET(self):
            active = self.server.active
            if active is None:
                return self.send_error(404)
            rid, checkpoint, directory = active
            if self.path == '/scroll-return/'+rid:
                marker = results/('return-'+rid)
                while not marker.exists() and self.server.active is active:
                    try:
                        checkpoint()
                    except Exception as error:
                        save(directory/'audio-abort.json', dict(reason=str(error)))
                        break
                    time.sleep(.1)
                self.send_response(204)
                self.end_headers()
                return
            if self.path != '/scroll-comparison.html?run='+rid:
                return self.send_error(404)
            checkpoint()
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            save(directory/'served-page.json',dict(runId=rid, sha256=digest, bytes=len(body)))

    http = ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=pages,results_dir=results))
    http.active = None
    return http


def verify_zero_hit_arm(directory, rid, audit_path):
    audit = read(audit_path)
    require(audit['workload']=='fps' and audit['hits']==[] and audit['expressions']==list(EXPRESSIONS)
            and audit['files']=={fixture.name:PAGE_SHA256}, '程序化滚动静态审计不符')
    served = read(directory/'served-page.json')
    require(served['runId']==rid and served['sha256']==PAGE_SHA256,'本臂发布页面与审计不符')
    guard_dir = directory/'renderer-guard'
    summary = read(guard_dir/'summary.json')
    interval = summary['maxIntervalNs']
    require(summary['ok'] is True and summary['mode']==ZERO_HIT and summary['workload']=='fps'
            and summary['auditSha256']==performance['digest'](audit_path)==performance['digest'](guard_dir/'source-audit.json')
            and type(interval) is int and 0 < interval <= 1_000_000_000, '渲染流守卫模式、审计哈希或实际采样间隔不符')
    middle = sorted(guard_dir.glob('during-*'))
    require(len(middle)>=2 and all(path.name==f'during-{index:05d}' for index,path in enumerate(middle,1)),
            '缺少轮内后台渲染流样本')
    previous = {}
    maximum = 0
    for phase in [guard_dir/'before', *middle, guard_dir/'after']:
        sample = read(phase/'receipt.json')
        require(sample['phase']==phase.name and sample['ok'] is True,'渲染流采样回执无效')
        for clock in ('host','device'):
            start, end = sample[clock+'StartNs'], sample[clock+'EndNs']
            prior_start, prior_end = previous.get(clock,(start,start))
            require(type(start) is int and type(end) is int and prior_end<=start<=end
                    and end-prior_start==sample[clock+'IntervalNs'],'渲染采样时间戳与间隔不符')
            maximum = max(maximum,end-prior_start)
            previous[clock] = (start,end)
    require(maximum==interval,'逐样本复算的最大间隔与守卫汇总不符')
    for name in ('routes.txt','volume.txt'):
        same = (guard_dir/'before'/name).read_bytes()==(guard_dir/'after'/name).read_bytes()
        require(summary[name] is same,'音频原表与变化记录不符')
    return interval


def capture(args, browser, directory, baseline, results, http):
    directory.mkdir()
    rid = uuid.uuid4().hex
    audit_path = directory.parent/'static-audit.json'
    zero_hit = args.renderer_mode==ZERO_HIT
    options = dict(mode=ZERO_HIT,workload='fps',audit=audit_path) if zero_hit else {}
    with renderer_guard(device=args.device, hdc=args.hdc, directory=directory/'renderer-guard', **options) as audio:
        def checkpoint():
            audio.checkpoint()
            require(not (directory/'audio-abort.json').exists(),'音频守卫已中止页面')
        http.active = (rid, checkpoint, directory)
        try:
            checkpoint()
            row = measure_arm(args,browser,directory,baseline,results,http.server_port,rid,checkpoint)
            checkpoint()
        finally:
            http.active = None
    if zero_hit:
        row['maxRendererIntervalNs'] = verify_zero_hit_arm(directory,rid,audit_path)
    row['rendererMode'] = args.renderer_mode
    save(directory/'arm.json',row)
    return row


def measure_arm(args, browser, directory, baseline, results, port, rid, checkpoint):
    bundle, ability, surface, _ = BROWSERS[browser]
    timeline = Timeline(directory,args.device)
    prefix = [str(args.hdc),'-t',args.device]
    def hdc(*cmd):
        result = timeline.run(prefix+list(map(str,cmd)), timeout=35)
        require('[Fail]' not in result.stdout+result.stderr, 'HDC 命令失败')
        return result.stdout
    def shell(*words):
        return hdc('shell',shlex.join(list(map(str,words))))
    row = dict(protocol='programmatic-scroll-present-v1', browser=browser, runId=rid)
    protected = (args.project/'before-system-windows.txt').read_text() if browser=='system' else None
    save(directory/'begin.json',row)
    url = f'http://127.0.0.1:{port}/scroll-comparison.html?run={rid}'
    power = conditions['read_conditions']
    before = power(shell, directory/'conditions-before.txt', baseline)
    row['package'] = performance['snapshot'](args,directory/'package-before',bundle)
    if browser == 'ladybird':
        require(row['package']['updateTime']==args.install_time, '已安装普通包发生变化')
    checkpoint()
    with project_arm(args.project,args.device,shell,bundle,ability,browser,url,rid,row,results,protected_windows=protected):
        pid, wid = row['browserPid'], row['projectWindow']
        def focused(label):
            table = shell('hidumper','-s','WindowManagerService','-a','-a')
            (directory/(label+'-windows.txt')).write_text(table)
            focus = re.search(r'^Focus window:\s*(\d+)\s*$',table,re.M)
            matches = [line for line in table.splitlines() if line.split()[2:4]==[str(pid),wid] and
                       re.fullmatch(bundle.rsplit('.',1)[1]+r'\d+',line.split()[0])]
            require(focus and focus[1]==wid and len(matches)==1, '焦点已离开项目窗口')
            require(list(map(int,matches[0].split('[')[1].split(']')[0].split()))==row['screenRect'], '项目窗口矩形变化')
            return matches[0].split()[0]
        for attempt in range(8):
            checkpoint()
            time.sleep(.6)
            remote = f'/data/local/tmp/scroll-{rid}.jpeg'
            shot = directory/f'button-{attempt}.jpeg'
            try:
                shell('snapshot_display','-f',remote)
                hdc('file','recv',remote,shot)
            finally:
                shell('rm','-f',remote)
            regions = json.loads(subprocess.check_output([args.ocr,shot]))['regions']
            buttons = [r for r in regions if '运行滚动测试' in r['text'].replace(' ','')]
            if len(buttons)==1 and any(rid[-8:] in r['text'].replace(' ','').lower() for r in regions):
                break
        else:
            raise RuntimeError('未能识别本轮按钮和编号')
        left,top,right,bottom = buttons[0]['bounds']
        x,y,width,height = row['screenRect']
        require(x<=left<right<=x+width and y<=top<bottom<=y+height, '按钮不在项目窗口内')
        name = focused('before')
        served = read(directory/'served-page.json')
        require(served['runId']==rid and served['sha256']==PAGE_SHA256,'本轮实际发布页面缺少审计绑定')
        row['fixtureSha256'] = served['sha256']
        tree = shell('hidumper','-s','RenderService','-a','RSTree')
        (directory/'render-tree.txt').write_text(tree)
        node = project_surface(tree,name,surface,pid)
        command = ('uitest','uiInput','click',(left+right)//2,(top+bottom)//2)
        trace = directory/'trace.txt'
        with trace.open('w') as log, timeline.interval('hitrace',trace) as event:
            proc = subprocess.Popen(prefix+['shell','hitrace --text -b 65536 -t 18 graphic window'],stdout=log,stderr=log)
            try:
                time.sleep(1.5)
                require(proc.poll() is None,'轨迹提前退出')
                def dispatch():
                    focused('click')
                    checkpoint()
                    return shell(*command)
                guard['guarded_input'](dispatch,args.device,command,target=pid,
                    power=lambda:shell('hidumper','-s','PowerManagerService','-a','-s'))
                deadline = time.monotonic()+30
                while proc.poll() is None:
                    checkpoint()
                    require(time.monotonic()<deadline,'轨迹录制超时')
                    time.sleep(.1)
                require(proc.returncode==0,'轨迹录制失败')
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                event['returnCode'] = proc.returncode
        focused('end')
        receipt = read(results/(rid+'.json'))
        row['scroll'] = presented(receipt,rid,browser,trace,node,directory)
        row.update(viewport=receipt['viewport'],dpr=receipt['dpr'],brightness=before['brightness'])
    checkpoint()
    power(shell,directory/'conditions-returned.txt',before)
    require(performance['snapshot'](args,directory/'package-after',bundle)==row['package'],'包身份或显示条件变化')
    guard['request']('checkpoint',device=args.device)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('output','project','conditions','warm-identity','normal-hap','ocr'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--device',required=True)
    parser.add_argument('--renderer-mode',choices=('strict',ZERO_HIT),default='strict',
                        help='audited-zero-hit 仅用于锁定的零命中滚动页，路由只记录')
    parser.add_argument('--pairs',type=int,choices=range(1,11),default=5)
    parser.add_argument('--hdc',type=Path,default=Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'))
    args = parser.parse_args()
    require(os.environ.get('OH_LADYBIRD_INPUT_GUARD'),'通过输入守卫运行')
    proof = read(args.conditions)
    require(proof['device']==args.device and proof['keepAwakeVerified'] is True and proof['idleForProject'] is True,'保活或设备回执不符')
    install = read(args.warm_identity)
    latest = install['latestInstall']
    session = read(Path(latest['session']))
    digest = performance['digest'](args.normal_hap)
    require(install['installSucceeded'] and install['updateTimeInsideInstallWindow'] and
            latest['installedInputSha256']==digest==session['hapSha256'] and latest['device']==args.device==session['device'] and
            latest['sessionWrittenNs'] <= latest['deviceUpdateTimeMs']*1_000_000 <= latest['installReturnedNs'] and
            'install bundle successfully' in Path(latest['successLog']).read_text(),'普通包安装回执不符')
    args.install_time = latest['deviceUpdateTimeMs']
    root = args.output
    root.mkdir(parents=True,exist_ok=False)
    pages = root/'pages'
    pages.mkdir()
    shutil.copyfile(fixture,pages/fixture.name)
    results = root/'results'
    http = scroll_server(pages,results)
    timeline = Timeline(root,args.device)
    def hdc(*cmd):
        result = timeline.run([str(args.hdc),'-t',args.device,*cmd],timeout=35)
        require('[Fail]' not in result.stdout+result.stderr,'HDC 命令失败')
        return result.stdout
    require(hdc('shell','param get const.product.model').strip()=='HAD-W32','设备型号不符')
    baseline = conditions['read_conditions'](lambda *cmd:hdc('shell',shlex.join(cmd)),root/'conditions.txt',None)
    summary = dict(protocol='programmatic-scroll-present-v1',normalHapSha256=digest,requestedPairs=args.pairs,complete=False,
                   fixtureSha256=PAGE_SHA256,rendererMode=args.renderer_mode,pairs=[])
    reference = None
    save(root/'programmatic-summary.json',summary)
    with performance['serving'](http) as port:
        endpoint = f'tcp:{port}'
        require(endpoint not in hdc('fport','ls').split(),'转发端口已被占用')
        hdc('rport',endpoint,endpoint)
        try:
            for pair in range(1,args.pairs+1):
                rows = {}
                for side in (('ladybird','system') if pair%2 else ('system','ladybird')):
                    try:
                        rows[side] = capture(args,side,root/f'{pair}-{side}',baseline,results,http)
                    except Exception as error:
                        save(root/f'{pair}-{side}'/'failure.json',dict(error=str(error)))
                        raise
                sizes = [row['screenRect'][2:] for row in rows.values()]
                require(sizes[0]==sizes[1],'两侧窗口尺寸不同')
                display = [(row['package']['refreshHz'],row['package']['fontScale'],row['dpr']) for row in rows.values()]
                require(display[0]==display[1],'两侧显示设置不同')
                observed = [sizes[0],display[0],*[rows[side]['viewport'] for side in BROWSERS]]
                require(reference is None or observed==reference,'跨轮窗口、视口或显示设置变化')
                reference = observed
                summary['pairs'].append({side:{key:row['scroll'][key] for key in ('intervalFps','p95Ms')} for side,row in rows.items()})
                save(root/'programmatic-summary.json',summary)
        finally:
            hdc('fport','rm',endpoint,endpoint)
    summary['complete'] = True
    save(root/'programmatic-summary.json',summary)


if __name__=='__main__':
    main()
