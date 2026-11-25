#!/usr/bin/env python3
"""在主机提供锁定 JetStream 的分阶段诊断页，回执与正式成绩隔离。"""
import argparse
import json
import sys
import tempfile
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import check_output


class Handler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path != self.server.prefix + 'phase' or self.headers.get('Origin') != self.server.origin:
            return self.send_error(403)
        try:
            size = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            return self.send_error(400)
        if not 0 < size < 1024:
            return self.send_error(400)
        try:
            phase = self.rfile.read(size).decode()
        except UnicodeDecodeError:
            return self.send_error(400)
        with self.server.events.open('a') as stream:
            print(json.dumps(dict(hostTime=time.time(), phase=phase)), file=stream, flush=True)
        self.send_response(204)
        self.end_headers()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('.local/src/ohos-browserbench-webkit/Websites/browserbench.org/JetStream2.2'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--start', choices=['initialized', 'button'], default='initialized',
                        help='initialized 使用正式启动器，button 重放 0047 原点击时机')
    args = parser.parse_args()
    source = args.source.resolve()
    if (check_output(['git','-C',source,'rev-parse','HEAD:./'], text=True).strip() != '632d159c8832b3c7c2996fe100ca9de243ef5d89'
            or check_output(['git','-C',source,'status','--porcelain','--','.'])):
        raise ValueError('JetStream 资源版本不匹配')
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as temporary:
        pages = Path(temporary)
        page = check_output([sys.executable, Path(__file__).with_name('prepare-browserbench-run.py'),
                             '--source', source.parent, '--suite', source.name, '--directory', pages], text=True).strip()
        dest = (pages / page.lstrip('/')).parent
        prefix = page.removesuffix('index.html')
        (pages/'benchmark-launcher.html').symlink_to(Path(__file__).resolve().parents[1]/'probes/browser/benchmark-launcher.html')
        launcher = dest/'browserbench-result.js'
        code = launcher.read_text()
        observe = 'complete.observe(scoreNode, {childList:true, subtree:true, characterData:true});'
        if code.count(observe) != 1:
            raise ValueError('无法隔离诊断页成绩回传')
        launcher.write_text(code.replace(observe, ''))
        driver = (source/'JetStreamDriver.js').read_text()
        points = [('async initialize() {','initialize'), ('await this.prefetchResourcesForBrowser();','prefetch-complete'),
                  ('await this.fetchResources();','fetch-complete'), ('this.prepareToRun();','prepare-complete'),
                  ('async start() {','start'), ("statusElement.innerHTML = '';", 'suite-complete')]
        for marker, phase in points:
            if driver.count(marker) != 1:
                raise ValueError(marker)
            driver = driver.replace(marker, marker + ' window.phase(' + json.dumps(phase) + ');')
        marker = '                await benchmark.run();'
        if driver.count(marker) != 1:
            raise ValueError(marker)
        driver = driver.replace(marker, '                window.phase("enter:" + benchmark.name);\n' + marker + '\n                window.phase("leave:" + benchmark.name);')
        driver = driver.replace('JetStream.reportError(benchmark);',
                                'window.phase("error:" + benchmark.name + ":" + String(e).slice(0, 160)); JetStream.reportError(benchmark);')
        (dest/'JetStreamDriver.js').unlink()
        (dest/'JetStreamDriver.js').write_text(driver)
        entry = (dest/'index.html').read_text()
        entry = entry.replace('<head>', '''<head><script>
window.phase = label => { const request = new XMLHttpRequest(); request.open('POST', 'phase', false); request.send(label); };
window.phase('document');
window.addEventListener('error', event => window.phase('page-error:' + String(event.message).slice(0, 160)));
window.addEventListener('unhandledrejection', event => window.phase('rejection:' + String(event.reason).slice(0, 160)));
</script>''')
        entry = entry.replace('if (!allIsGood) {', 'if (!allIsGood) { window.phase("initialize-failed");')
        if args.start == 'button':
            entry = entry.replace('<script defer src="browserbench-result.js"></script>', '''<script>
window.addEventListener('load', () => {
    const start = () => { const button = document.querySelector('#status a.button'); if (!button) return false; button.click(); return true; };
    if (!start()) { const ready = new MutationObserver(() => { if (start()) ready.disconnect(); }); ready.observe(document.querySelector('#status'), {childList:true,subtree:true}); }
});
</script>''')
        (dest/'index.html').write_text(entry)
        with ThreadingHTTPServer(('127.0.0.1', args.port), partial(Handler,directory=pages)) as server:
            server.prefix = prefix
            server.origin = f'http://127.0.0.1:{server.server_port}'
            server.events = args.output/'phases.jsonl'
            url = server.origin + page
            (args.output/'url.txt').write_text(url)
            gate = f'{server.origin}/benchmark-launcher.html?run={dest.parent.name}&suite=JetStream2.2'
            (args.output/'gate-url.txt').write_text(gate)
            (args.output/'mode.txt').write_text(args.start + '\n')
            print(url, flush=True)
            server.serve_forever()


if __name__ == '__main__':
    main()
