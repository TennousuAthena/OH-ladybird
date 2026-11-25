"""Run the default Speedometer 3.1 workload in six fresh native Qt processes."""
import functools
import hashlib
from http.server import ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import runpy
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time


scripts = Path(__file__).resolve().parent
root = scripts.parent
qt = root / 'build/speedometer-supervision11/Ladybird.app/Contents/MacOS'
checkout = root / '.local/src/ohos-browserbench-webkit'
subtree = 'Websites/browserbench.org/Speedometer3.1'
tree = subprocess.check_output(['git', '-C', checkout, 'rev-parse', 'HEAD:' + subtree], text=True).strip()
if tree != 'f67a67ef89ac4fd2bd53febfabfc0a326951da4c' or subprocess.check_output(
        ['git', '-C', checkout, 'status', '--porcelain', '--', subtree]):
    raise ValueError('Speedometer checkout changed')
sources = (checkout / subtree / 'resources/tests.mjs').read_text().split('Suites.push({')[1:]
suites = {re.search(r'name: "([^"]+)"', block)[1] for block in sources if 'disabled: true' not in block}
if len(suites) != 20:
    raise ValueError(suites)
targets = ('React-Stockcharts-SVG', 'NewsSite-Next', 'TodoMVC-jQuery')
output = root / 'build/speedometer-jit12'
output.mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix='pairs-', dir=output))
print(work, flush=True)
environment = {k: v for k, v in os.environ.items() if not k.startswith(('LIBJS_', 'LIBGC_', 'LIBWEB_', 'DYLD_', 'LADYBIRD_'))}
environment['QT_PLUGIN_PATH'] = str(root / 'build/host-qt-sdk/6.12.0/macos/plugins')


def save(name, data):
    (work / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + '\n')


def start(mode, url, log):
    return subprocess.Popen([qt / 'Ladybird', '--temporary-profile', '--test-mode', url], stdout=log,
                            stderr=log, env=dict(environment, LIBJS_JIT=mode), start_new_session=True)


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    process.wait(timeout=20)


def verify_options(mode):
    path = work / (mode + '-effective.log')
    with path.open('w') as log:
        process = start(mode + ',help', 'data:text/html,<script>document.title=String(1+1)</script>', log)
        try:
            for _ in range(100):
                if 'In effect: LIBJS_JIT=' in path.read_text():
                    break
                time.sleep(.1)
        finally:
            stop(process)
    values = re.findall(r'In effect: LIBJS_JIT=([^\n]+)', path.read_text())
    if not values or any(value.split(',')[0] != mode for value in values):
        raise ValueError((mode, values))


def helpers(parent, mode, label):
    rows = [line.split(None, 2) for line in subprocess.check_output(['ps', '-axo', 'pid=,ppid=,comm='], text=True).splitlines()]
    hubs = {pid for pid, ppid, cmd in rows if ppid == str(parent) and Path(cmd).name == 'Hub'}
    pids = [pid for pid, ppid, cmd in rows if ppid in hubs and Path(cmd).name == 'WebContent']
    observations = []
    for pid in pids:
        proc = subprocess.run(['ps', 'eww', '-p', pid, '-o', 'command='], text=True, capture_output=True)
        selected = re.findall(r'(?:^|\s)LIBJS_JIT=(\S+)', proc.stdout)
        if selected != [mode]:
            raise ValueError((pid, selected))
        mapping = subprocess.run(['vmmap', '-summary', pid], text=True, capture_output=True, timeout=30)
        (work / f'{label}-{pid}-vmmap.txt').write_text(mapping.stdout + mapping.stderr)
        observations.append(dict(pid=pid, mode=mode, vmmapExit=mapping.returncode))
    if not observations:
        raise ValueError('No live WebContent in this browser')
    return observations


handler = runpy.run_path(str(scripts / 'serve-browser-acceptance.py'))['IsolatedPageHandler']


class Handler(handler):
    def log_message(self, fmt, *args):
        if not (args and 'GET ' in str(args[0]) and str(args[1]) in ('200', '304')):
            print(fmt % args, file=http_log, flush=True)


class Server(ThreadingHTTPServer):
    request_queue_size = 128


def measure(port, mode, pair):
    label = f'{pair}-{mode}'
    entry = subprocess.check_output([sys.executable, scripts / 'prepare-browserbench-run.py', '--source',
        (checkout / subtree).parent, '--suite', 'Speedometer3.1', '--directory', work / 'www'], text=True).strip()
    result = work / (entry.split('/')[1] + '.json')
    with (work / (label + '.log')).open('w') as log:
        process = start(mode, f'http://127.0.0.1:{port}{entry}', log)
        try:
            deadline = time.monotonic() + 1200
            while not result.exists():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError(label + ' did not finish')
                time.sleep(.25)
            observed = helpers(process.pid, mode, label)
        finally:
            stop(process)
    data = json.loads(result.read_text())
    rounds = data['details']
    if (not data['valid'] or data['suite'] != 'Speedometer3.1' or data['runId'] != result.stem
            or len(rounds) != 10 or any(set(row['tests']) != suites for row in rounds)):
        raise ValueError('Incomplete official workload')
    for row in rounds:
        if sum(len(suite['tests']) for suite in row['tests'].values()) != 58:
            raise ValueError('Incomplete official steps')
        for name, suite in row['tests'].items():
            values = [suite['total'], *(step['tests'][phase] for step in suite['tests'].values() for phase in ('Sync', 'Async'))]
            if not suite['tests'] or not all(math.isfinite(value) and value > 0 for value in values):
                raise ValueError(name)
        if not math.isclose(row['score'], 1000 / statistics.geometric_mean(v['total'] for v in row['tests'].values()), rel_tol=1e-8):
            raise ValueError('Official score inconsistent')
    item = dict(pair=pair, mode=mode, score=statistics.mean(row['score'] for row in rounds), display=data['scoreText'],
                ms={name: statistics.mean(row['tests'][name]['total'] for row in rounds) for name in targets},
                viewport=data['viewport'], dpr=data['dpr'], raw=result.name, webContent=observed)
    save(label + '.json', item)
    print(label, item['display'], item['ms'], flush=True)
    return item


save('inputs.json', dict(tree=tree, suites=sorted(suites), binaries={name: hashlib.sha256((qt / name).read_bytes()).hexdigest()
     for name in ('Ladybird', 'WebContent', 'Hub', '../lib/liblagom-web.0.dylib')}, host=os.uname().machine))
for mode in ('off', 'on'):
    verify_options(mode)
runs = []
with (work / 'http.log').open('w') as http_log, Server(('127.0.0.1', 0), functools.partial(
        Handler, directory=work / 'www', results_dir=work)) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for pair, modes in enumerate([('on', 'off'), ('off', 'on'), ('on', 'off')], 1):
            for mode in modes:
                runs.append(measure(server.server_port, mode, pair))
    finally:
        server.shutdown()
if len({(tuple(item['viewport']), item['dpr']) for item in runs}) != 1:
    raise ValueError('Viewport changed')
ratios = []
for pair in range(1, 4):
    rows = {r['mode']: r for r in runs if r['pair'] == pair}
    ratios.append({'score': rows['on']['score'] / rows['off']['score'], **{
        name: rows['off']['ms'][name] / rows['on']['ms'][name] for name in targets}})
save('summary.json', dict(runs=runs, speedup=ratios, ranges={key: [min(r[key] for r in ratios),
     max(r[key] for r in ratios)] for key in ratios[0]}))
subprocess.run([sys.executable, scripts / 'verify-speedometer-jit-code.py', work], check=True)
