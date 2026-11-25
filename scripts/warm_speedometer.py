"""Run one staged Speedometer workload in the holder's dedicated project tab."""
import json
import re
import runpy
import time
from pathlib import Path


project = runpy.run_path(str(Path(__file__).with_name('mirror_project.py')))


def project_url(root, browser):
    urls = json.loads((root/'session.json').read_text()).get('projectUrls')
    if urls is None:
        urls = dict(line.split() for line in (root.parent/'project.log').read_text().splitlines() if line.startswith(('system ', 'ladybird ')))
    url = urls[browser]
    if not re.fullmatch(r'http://127[.]0[.]0[.]1:[0-9]+/[0-9a-f]{32}/'+browser, url):
        raise ValueError('项目回程 URL 不符合本地会话及浏览器身份')
    return url


def prepare(pages, rid, destination, *, interruptible=False):
    directory = pages/rid
    launcher = directory/'benchmark-launcher.html'
    label = 'RUN ' + rid[-8:].upper()
    return_script = '''
async function returnToProject() {
    if (self !== top) return;
    const id = location.pathname.split('/')[1];
    while (true) {
        const response = await fetch('/scroll-return/' + id, {cache:'no-store'});
        if (response.status === 204) { location.replace(PROJECT_URL); return; }
        if (response.status !== 408) return;
    }
}
'''
    return_script = return_script.replace('PROJECT_URL', json.dumps(destination))
    markup = launcher.read_text()
    if markup.count('<button>开始本轮测量</button>') != 1:
        raise ValueError('暖测启动按钮模板不符')
    launcher.write_text(markup.replace('<button>开始本轮测量</button>', f'<button>{label}</button>')
                        .replace('</html>', '<script>'+return_script+"window.addEventListener('load', returnToProject, {once:true});</script></html>"))
    observer = directory/'Speedometer3.1/browserbench-result.js'
    source = observer.read_text()
    marker = "document.title = response.ok ? suite + ' 已回传' : suite + ' 回传失败 ' + response.status;"
    if source.count(marker) != 1:
        raise ValueError('基准结果观察器模板不符')
    if interruptible:
        observer.write_text(return_script + 'void returnToProject();\n' + source)
    else:
        observer.write_text(return_script + source.replace(marker, marker+' await returnToProject();'))
    return label


def collect(args, browser, bundle, ability, rid, url, row, directory, shell, capture, read_conditions, initial,
            *, audio_guard=None):
    label = prepare(args.pages, rid, project_url(args.warm_project, browser), interruptible=audio_guard is not None)
    if audio_guard is not None:
        audio_guard.verify_run(args.pages/rid, directory)
        audio_guard.checkpoint()
    protected = (args.warm_project/'before-system-windows.txt').read_text() if browser == 'system' else None
    result = args.results/(rid+'.json')
    if result.exists():
        raise FileExistsError(result)
    (directory/'run-id.txt').write_text(rid)
    with project['project_arm'](args.warm_project, args.device, shell, bundle, ability, browser, url, rid, row,
                                args.results, protected_windows=protected):
        def check_focus():
            pid, windows, focus = project['window_state'](shell, bundle)
            if (int(pid), focus, windows.get(focus)) != (row['browserPid'], row['projectWindow'], row['screenRect']):
                raise RuntimeError('暖测项目窗口焦点或尺寸改变')

        for attempt in range(12):
            time.sleep(1)
            if audio_guard is not None:
                audio_guard.checkpoint()
            regions = capture(directory, 'warm-'+str(attempt))
            buttons = [r for r in regions if ''.join(r['text'].upper().split()) == label.replace(' ', '')]
            if len(buttons) != 1:
                continue
            left, top, right, bottom = buttons[0]['bounds']
            x, y, width, height = row['screenRect']
            if not (x <= left < right <= x+width and y <= top < bottom <= y+height):
                raise RuntimeError('暖测按钮超出项目窗口')
            check_focus()
            if audio_guard is not None:
                audio_guard.checkpoint()
            shell('uitest','uiInput','click',(left+right)//2,(top+bottom)//2)
            break
        else:
            raise RuntimeError('未定位到本轮唯一的启动按钮')
        idle = read_conditions(shell, directory/'conditions-after-input.txt', initial)['lastRefresh']
        if audio_guard is not None:
            audio_guard.checkpoint()
        project['write'](args.pages/rid/'start-state.json', dict(ready=True, runId=rid, suite=args.suite))
        deadline = time.monotonic()+1800
        next_check = time.monotonic()+30
        while not result.exists():
            if audio_guard is not None:
                audio_guard.checkpoint()
            if time.monotonic() >= deadline:
                raise TimeoutError('暖测 Speedometer 未回传')
            if time.monotonic() >= next_check:
                check_focus()
                read_conditions(shell, directory/'conditions-running.txt', initial, idle_since=idle)
                next_check = time.monotonic()+30
            time.sleep(.2 if audio_guard is not None else .5)
        data = json.loads(result.read_bytes())
        if (data['runId'] != rid or data['suite'] != args.suite or data['valid'] is not True or
                ('Ladybird/' if browser == 'ladybird' else 'HuaweiBrowser/') not in data['userAgent']):
            raise ValueError('暖测基准身份或结果不符')
        check_focus()
        if audio_guard is not None:
            audio_guard.checkpoint()
        row.update(completed=True, valid=True, viewport=data['viewport'], score=data['score'])
    if audio_guard is not None:
        audio_guard.checkpoint()
    read_conditions(shell, directory/'conditions-end.txt', initial, idle_since=idle)
