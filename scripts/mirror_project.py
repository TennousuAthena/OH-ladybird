"""Host a dedicated project tab in each warm browser, independent of the measured process."""
import argparse
import fcntl
import json
import re
import subprocess
import time
import uuid
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


PAGE = b'''<!doctype html><meta charset=utf-8><title>Mirror project</title><h1>Mirror project tab</h1><script>
const tab = sessionStorage.tab || (sessionStorage.tab = crypto.randomUUID());
async function poll() {
  try {
    if (document.visibilityState === 'visible' && document.hasFocus()) {
      const r = await fetch(location.pathname + '/poll?tab=' + tab + '&last=' + (sessionStorage.last || ''));
      const job = await r.json();
      if (job.url && job.runId !== sessionStorage.last && document.hasFocus()) {
        sessionStorage.last = job.runId;
        location.assign(job.url);
        return;
      }
    }
  } finally { setTimeout(poll, 250); }
}
onpageshow = poll;
</script>'''


def write(path, data):
    temp = path.with_suffix('.tmp-' + uuid.uuid4().hex)
    temp.write_text(json.dumps(data))
    temp.replace(path)


class ProjectHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        match = re.fullmatch('/'+self.server.token+'/(ladybird|system)(/poll)?', url.path)
        if not match:
            return self.send_error(404)
        browser = match[1]
        body = PAGE
        if match[2]:
            fields = parse_qs(url.query)
            tab = fields.get('tab', [''])[0]
            if not re.fullmatch('[a-f0-9-]{36}', tab):
                return self.send_error(400)
            if self.server.tabs.setdefault(browser, tab) != tab:
                return self.send_error(409)
            write(self.server.root/(browser+'.json'), dict(tab=tab, last=fields.get('last',[''])[0], time=time.time()))
            try:
                body = (self.server.root/(browser+'.job')).read_bytes()
            except FileNotFoundError:
                body = b'{}'
        self.send_response(200)
        self.send_header('Content-Type','application/json' if match[2] else 'text/html')
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(body)


def window_state(shell, bundle):
    pid = shell('pidof',bundle).strip()
    if not pid.isdecimal():
        raise RuntimeError('需要预先运行的浏览器 '+bundle)
    table = shell('hidumper','-s','WindowManagerService','-a','-a')
    focus = re.search(r'^Focus window:\s*(\d+)\s*$',table,re.M)
    windows = re.findall(r'^\S+[ \t]+\d+[ \t]+'+pid+r'[ \t]+(\d+)[ \t]+[^\n]*?\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]',table,re.M)
    if not focus or not windows:
        raise RuntimeError('缺少暖进程窗口身份')
    return pid, {wid:list(map(int,rect)) for wid,*rect in windows}, focus[1]


@contextmanager
def project_arm(root, device, shell, bundle, ability, browser, url, rid, row, results, *, protected_windows=None):
    if json.loads((root/'session.json').read_bytes())['device'] != device:
        raise ValueError('项目页绑定到其他设备')
    job = root/(browser+'.job')
    parked = root/(browser+'.json')
    def wait_parked(since, last=None):
        for _ in range(60):
            if parked.exists():
                state = json.loads(parked.read_bytes())
                if state['time'] >= since and (last is None or state['last']==last):
                    return state['tab']
            time.sleep(.2)
        raise RuntimeError('未观察到前台项目页心跳')
    with (root/'arm.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if job.exists():
            raise RuntimeError('存在未结束的项目页任务')
        pid, original, focus = window_state(shell,bundle)
        if focus not in original:
            shell('aa','start','-b',bundle,'-a',ability)
        tab = wait_parked(time.time())
        current, windows, focused = window_state(shell,bundle)
        if current!=pid or windows!=original or focused not in windows:
            raise RuntimeError('前台项目页对应的 PID、窗口或尺寸变化')
        if protected_windows is not None:
            protected = {wid: list(map(int, rect)) for owner, wid, *rect in re.findall(
                r'^browser[0-9]+[ \t]+[0-9]+[ \t]+([0-9]+)[ \t]+([0-9]+)[ \t]+[^\n]*?\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]', protected_windows, re.M) if owner == pid}
            if not protected or focused in protected or windows != {**protected, focused: windows[focused]}:
                raise RuntimeError('系统项目窗口必须是原窗口集合之外唯一新增的焦点窗口，原矩形须保持')
        identity = dict(pid=pid, windows=windows, project=focused, tab=tab)
        binding = root/(browser+'.binding.json')
        if binding.exists() and json.loads(binding.read_bytes()) != identity:
            raise RuntimeError('与此前轮次的暖进程、窗口或项目标签不同')
        write(binding, identity)
        row.update(mirrorProtocol='warm-project-v1', projectTab=tab, browserPid=int(pid), projectWindow=focused,
                   originalWindows=sorted(original), screenRect=windows[focused])
        write(job,dict(runId=rid,url=url))
        try:
            yield
        finally:
            job.unlink()
            (results/('return-'+rid)).touch()
            if wait_parked(time.time(),rid)!=tab or window_state(shell,bundle)!=(pid,original,focused):
                raise RuntimeError('原进程、窗口或项目标签交还未确认')
            row['projectReturned'] = True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device',required=True)
    parser.add_argument('--session',type=Path,required=True)
    parser.add_argument('--hdc',default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    args=parser.parse_args()
    args.session.mkdir(mode=0o700,parents=True,exist_ok=False)
    with ThreadingHTTPServer(('127.0.0.1',0),ProjectHandler) as server:
        server.token, server.root, server.tabs = uuid.uuid4().hex,args.session,{}
        endpoint='tcp:'+str(server.server_port)
        def hdc(*cmd):
            result=subprocess.check_output([args.hdc,'-t',args.device,*cmd],text=True,stderr=subprocess.STDOUT)
            if '[Fail]' in result: raise RuntimeError(result)
            return result
        if endpoint in hdc('fport','ls').split(): raise RuntimeError('端口已占用')
        hdc('rport',endpoint,endpoint)
        try:
            pages = {browser: f'http://127.0.0.1:{server.server_port}/{server.token}/{browser}' for browser in ('ladybird','system')}
            write(args.session/'session.json',dict(device=args.device, projectUrls=pages))
            for browser, url in pages.items():
                print(browser, url, flush=True)
            server.serve_forever()
        finally:
            hdc('fport','rm',endpoint,endpoint)


if __name__=='__main__':
    main()
