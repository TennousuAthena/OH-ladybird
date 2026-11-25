"""Run one guarded, diagnostic JetStream 60/64 arm in a dedicated project tab."""
import argparse
import json
import math
import runpy
import shlex
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

from input_guard import request, require_measurement_guard
from mirror_project import project_arm, write
from renderer_guard import renderer_guard
from warm_speedometer import project_url


HERE = Path(__file__).resolve().parent
performance = runpy.run_path(str(HERE/'final-performance.py'))
quiet = performance['quiet']
import measure
from serve import server

SUITE = 'JetStream2.2'
LABEL = 'JetStream2.2-subset-60-of-64'
EXCLUDED = {'mandreel','gbemu','float-mm.c','octane-zlib'}
NAMES = sorted(quiet['JETSTREAM_TESTS'] - EXCLUDED)
require = performance['require']


def stage(source, pages, destination):
    quiet['preflight'](source,[SUITE])
    require(len(NAMES) == 60 and EXCLUDED <= quiet['JETSTREAM_TESTS'], '冻结的浏览器计划已变化')
    page = subprocess.check_output([sys.executable,HERE/'prepare-browserbench-run.py','--source',source,
                                    '--directory',pages,'--suite',SUITE],text=True).strip()
    rid = page.split('/')[1]
    path = pages/page.lstrip('/')
    code = path.read_text()
    marker = 'await JetStream.initialize();'
    require(code.count(marker) == 1, '不能确认初始化位置')
    check = '''const selected = JetStream.benchmarks.map(item => item.name).sort();
                if (JSON.stringify(selected) !== JSON.stringify(NAMES)) throw Error('subset plan mismatch');
                for (;;) {
                    const response = await fetch('../start-state.json', {cache:'no-store'});
                    if (!response.ok) throw Error('missing admission');
                    const state = await response.json();
                    if (state.runId !== location.pathname.split('/')[1] || state.suite !== 'JetStream2.2') throw Error('wrong admission');
                    if (state.ready === true) break;
                    await new Promise(resolve => setTimeout(resolve, 200));
                }'''
    code = code.replace(marker,check.replace('NAMES',json.dumps(NAMES))+'\n                '+marker)
    stop = '''<script>(async () => {
        for (;;) {
            const response = await fetch('/scroll-return/' + location.pathname.split('/')[1], {cache:'no-store'});
            if (response.status === 204) { location.replace(DESTINATION); return; }
            if (response.status !== 408) return;
        }
    })();</script>'''
    path.write_text(code.replace('<title>JetStream 2.2</title>','<title>JetStream 2.2 自选 60/64 项</title>')
                    .replace('<head>','<head>'+stop.replace('DESTINATION',json.dumps(destination))))
    observer = path.with_name('browserbench-result.js')
    code = observer.read_text()
    marker = 'const result = {runId, suite, scoreText,'
    require(code.count(marker) == 1,'不能确认结果标签')
    observer.write_text(code.replace(marker,'const result = {runId, suite:'+json.dumps(LABEL)+', scoreText,'))
    return rid,page+'?'+urlencode([('test',name) for name in NAMES])


def verify_result(result, rid, browser):
    require(result['runId'] == rid and result['suite'] == LABEL and result['valid'] is True and
            ('Ladybird/' if browser == 'ladybird' else 'HuaweiBrowser/') in result['userAgent'], '子集身份不符')
    tests = result['details']['JetStream2.0']['tests']
    require(sorted(tests) == NAMES,'子集回传清单不符')
    values = {}
    for name, item in tests.items():
        score, = item['metrics']['Score']['current']
        require(type(score) in (float,int) and math.isfinite(score) and score > 0,'子项分数无效 '+name)
        values[name] = score
    mean = statistics.geometric_mean(values.values())
    require(abs(mean-result['score']) <= .000501,'子集几何平均与回传不符')
    return dict(subsetGeometricMean=mean, subtestScores=values)


def authorize(volume, routes, streams, confirmed_routes, attended):
    value = measure.service_snapshot(volume,routes,streams)
    require(value == measure.service_snapshot(volume,confirmed_routes,streams) and value['route'] == 'SPEAKER', '输出切换或非 SPEAKER')
    if not attended:
        require(value['muted'] and value['streamMutes']['1'] == '1' and value['streamLevels']['MUSIC'] == '0', '未证实 MUSIC 有效静音')
        outputs = [name for name, _, _ in measure.local_outputs(routes)]
        require(len(set(outputs)) == len(outputs),'可用设备与音量表的对应关系不唯一')
        for name in outputs:
            levels = [level for route, stream, level in value['deviceLevels'] if route == name and stream == 'MUSIC']
            require(set(levels) == {'0'}, '可用输出未独立证实 MUSIC=0 '+name)
    return value


def main():
    parser = argparse.ArgumentParser(description='在独立项目页执行一臂 JetStream 2.2 自选 60/64 项诊断')
    parser.add_argument('--device',required=True)
    parser.add_argument('--project',required=True,type=Path)
    parser.add_argument('--browser',required=True,choices=('ladybird','system'))
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--user-present',action='store_true',help='由在场用户通过终端逐臂确认接管声音')
    parser.add_argument('--hdc',type=Path,default=quiet['SDK']/'toolchains/hdc')
    parser.add_argument('--source',type=Path,default=HERE.parent/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org')
    args = parser.parse_args()
    require_measurement_guard('HAD-W32')
    request('checkpoint',device=args.device)
    out = args.output.resolve()
    out.mkdir(parents=True,exist_ok=False)
    pages, results = out/'pages',out/'results'
    pages.mkdir()
    rid,page = stage(args.source,pages,project_url(args.project,args.browser))
    row = dict(suite=LABEL,runId=rid,browser=args.browser,selected=NAMES,tree=quiet['TREES'][SUITE],completed=False)
    write(out/'subset.json',row)
    if args.user_present:
        require(sys.stdin.isatty() and input(f'请在设备旁接管本轮声音并留在场内，输入 {rid} 确认：') == rid,'缺少本臂在场确认')
    row.update(audioAuthorization='user-present' if args.user_present else 'all-outputs-muted',authorizationTime=time.time())
    write(out/'subset.json',row)
    session = quiet['Session'](out,dict(device=args.device,hdc=str(args.hdc),warmProject=True,finished=False,
                                       reader_pending=False,volume_restored=False,forward=None))
    session.model()
    def shell(*words):
        return session.hdc('shell',shlex.join(words))

    def check_output():
        def table(arg):
            return shell('hidumper','-s','AudioPolicyService','-a',arg)
        routes, volume, streams = table('-d'), table('-v'), table('-s')
        return authorize(volume,routes,streams,table('-d'),args.user_present)

    bundle, ability = ('moe.kiwi.ladybird','QAbility') if args.browser == 'ladybird' else ('com.huawei.hmos.browser','MainAbility')
    protected = (args.project/'before-system-windows.txt').read_text() if args.browser == 'system' else None
    try:
        with performance['serving'](server(pages,results,benchmark=True)) as port:
            endpoint = 'tcp:'+str(port)
            require(endpoint not in session.hdc('fport','ls').split(),'转发端口已占用')
            session.update(forward=endpoint)
            session.hdc('rport',endpoint,endpoint)
            url = f'http://127.0.0.1:{port}'+page
            row['url'] = url
            write(out/'subset.json',row)
            with renderer_guard(args.device,args.hdc,out/'renderer-guard') as guard:
                baseline = check_output()
                guard.checkpoint()
                with project_arm(args.project,args.device,shell,bundle,ability,args.browser,url,rid,row,results,protected_windows=protected):
                    deadline = time.monotonic()+5400
                    result = results/(rid+'.json')
                    gate = pages/rid/'start-state.json'
                    state = dict(suite=SUITE,runId=rid,ready=True)
                    try:
                        while True:
                            require(check_output() == baseline,'音频状态变化')
                            guard.checkpoint()
                            request('checkpoint',device=args.device)
                            if 'releasedAt' not in row:
                                write(gate,state)
                                row['releasedAt'] = time.time()
                            if result.exists():
                                scores = verify_result(json.loads(result.read_bytes()),rid,args.browser)
                                break
                            require(time.monotonic() < deadline,'子集回执超时')
                            time.sleep(.25)
                    finally:
                        write(gate,dict(state,ready=False))
                guard.checkpoint()
                require(check_output() == baseline,'回程后音频状态变化')
        quiet['preflight'](args.source,[SUITE])
    except BaseException as error:
        row['error'] = str(error) or type(error).__name__
        raise
    finally:
        try:
            session.restore()
        finally:
            write(out/'subset.json',row)
    write(out/'subset.json',dict(row,completed=True,**scores))


if __name__ == '__main__':
    signal.signal(signal.SIGTERM,signal.default_int_handler)
    main()
