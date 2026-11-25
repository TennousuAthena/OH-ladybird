"""Return the holder's six original browser windows after a guarded batch."""
import json
import re
import time


BUNDLE = 'com.huawei.hmos.browser'


def browser_windows(table):
    rows = re.findall(r'^browser\d+\s+\d+\s+(\d+)\s+(\d+)\s+[^\n]*?\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]', table, re.M)
    owners = {row[0] for row in rows}
    windows = {wid: list(map(int, rect)) for _, wid, *rect in rows}
    if len(owners) != 1 or len(windows) != len(rows):
        raise RuntimeError('系统浏览器 PID 或窗口清单有歧义')
    focus, = re.findall(r'^Focus window: (\d+)\s*$', table, re.M)
    return owners.pop(), windows, focus


def six_original(project):
    owner, windows, focus = browser_windows((project/'before-system-windows.txt').read_text())
    if len(windows) != 6 or focus not in windows:
        raise RuntimeError('缺少原六窗及其焦点凭证')
    return owner, windows, focus


def handback(project, directory, shell, guarded_click):
    owner, original, original_focus = six_original(project)

    def state(label):
        table = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
        (directory/(label+'-windows.txt')).write_text(table)
        pid, windows, focus = browser_windows(table)
        if pid != owner or any(windows.get(wid) != rect for wid, rect in original.items()):
            raise RuntimeError('原六窗的 PID、标识或位置已变')
        return windows, focus

    windows, focus = state('handback-before')
    if list(project.glob('*.job')):
        raise RuntimeError('仍有项目任务，无法确认交还')
    if windows != original:
        owned, = windows.keys() - original.keys()
        if shell('pidof', BUNDLE).strip() != owner:
            raise RuntimeError('项目浏览器进程发生变化')
        if owned != focus:
            shell('aa', 'start', '-b', BUNDLE, '-a', 'MainAbility')
        since = time.time()
        for _ in range(40):
            beat = json.loads((project/'system.json').read_text())
            if beat['time'] >= since:
                break
            time.sleep(.2)
        else:
            raise RuntimeError('没有新鲜的系统项目页停驻回执')
        binding_file = project/'system.binding.json'
        if binding_file.exists():
            binding = json.loads(binding_file.read_text())
            if (binding['pid'], binding['windows'], binding['project'], binding['tab']) != (owner, windows, owned, beat['tab']):
                raise RuntimeError('项目标签与绑定不符')

        def owned_window():
            if state('owned-before-close') != (windows, owned) or list(project.glob('*.job')):
                raise RuntimeError('待关闭的项目窗口已变化')
            tree = shell('hidumper', '-s', 'WindowManagerService', '-a', '-w '+owned+' -inspector')
            (directory/'owned-inspector.txt').write_text(tree)
            titles = re.findall(r'compid: pc_tab_title_\d+[^|]*[|] text:[^|]*[|] accessibilityText: (.+)', tree)
            if ('WinId: '+owned not in tree.splitlines() or 'Pid: '+owner not in tree.splitlines()
                    or titles != ['Mirror project  第 1 项 共 1 项']):
                raise RuntimeError('项目窗口身份或单标签标题不符')
            _, button = tree.split('compid: EnhanceCloseBtn')
            button = button.split('childTree:', 1)[0]
            if 'visible: 1' not in button or 'clickable: 1' not in button:
                raise RuntimeError('项目窗口关闭控件不可用')
            left, top, width, height = [float(re.search(key+r': ([0-9.]+)', button)[1]) for key in ('left','top','width','height')]
            x, y, w, h = windows[owned]
            if not (x <= left < left+width <= x+w and y <= top < top+height <= y+h):
                raise RuntimeError('关闭控件越出项目窗口')
            return ('uitest','uiInput','click',str(int(left+width/2)),str(int(top+height/2)))

        command = owned_window()

        def dispatch():
            if owned_window() != command:
                raise RuntimeError('项目窗口关闭控件已移动')
            return shell(*command)

        guarded_click(dispatch, command, owner)
    for attempt in range(30):
        if state('handback-'+str(attempt)) == (original, original_focus):
            return dict(pid=owner, windows=original, focus=original_focus)
        time.sleep(.2)
    raise RuntimeError('原六窗或原焦点未交还')
