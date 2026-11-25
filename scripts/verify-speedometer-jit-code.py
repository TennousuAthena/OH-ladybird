"""Run a named hot loop outside scoring and verify native compiler output in the same Qt bundle."""
import argparse
import functools
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import runpy
import signal
import subprocess
import threading
import time
import uuid


scripts = Path(__file__).resolve().parent
root = scripts.parent
parser = argparse.ArgumentParser()
parser.add_argument('directory', type=Path)
parser.add_argument('--binary', type=Path, default=root / 'build/speedometer-supervision11/Ladybird.app/Contents/MacOS/Ladybird')
parser.add_argument('--qt-plugins', type=Path, default=root / 'build/host-qt-sdk/6.12.0/macos/plugins')
args = parser.parse_args()
folder = args.directory.resolve() / 'hot-loop'
folder.mkdir()
pages = folder / 'pages'
pages.mkdir()
page = pages / 'index.html'
page.write_text('''<!doctype html><script>
function speedometerJitWitness(value) {
    let sum = value;
    for (let i = 0; i < 32; ++i) sum = (sum + value + i) | 0;
    return sum;
}
let total = 0;
for (let batch = 0; batch < 100; ++batch)
    for (let n = 0; n < 10000; ++n) total += speedometerJitWitness(n);
const runId = location.search.slice(1);
fetch('/results/' + runId, {method: 'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({runId, total})});
</script>''')
handler = runpy.run_path(str(scripts / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
summary = {}
with ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(handler, directory=pages, results_dir=folder)) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for mode in ('on', 'off'):
            run_id = uuid.uuid4().hex
            env = {k: v for k, v in os.environ.items() if not k.startswith(('LIBJS_', 'LIBGC_', 'LIBWEB_', 'DYLD_', 'LADYBIRD_'))}
            env.update(LIBJS_JIT=mode + ',help,dump-asm', QT_PLUGIN_PATH=str(args.qt_plugins))
            receipt = folder / (run_id + '.json')
            path = folder / (mode + '.log')
            with path.open('w') as log:
                proc = subprocess.Popen([args.binary,
                    '--temporary-profile', '--test-mode', f'http://127.0.0.1:{server.server_port}/index.html?{run_id}'],
                    env=env, stdout=log, stderr=log, start_new_session=True)
                try:
                    deadline = time.monotonic() + 45
                    while not receipt.exists():
                        if time.monotonic() > deadline or proc.poll() is not None:
                            raise RuntimeError('Hot loop did not report')
                        time.sleep(.1)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=15)
            output = path.read_text()
            captures = re.findall(r'^JIT code for [^\n]*speedometerJitWitness[^\n]*:', output, re.M)
            checksum = json.loads(receipt.read_text())['total']
            if (checksum != 100 * (33 * 9999 * 10000 // 2 + 496 * 10000)
                    or f'In effect: LIBJS_JIT={mode},' not in output or bool(captures) != (mode == 'on')
                    or (mode == 'off' and 'JIT code for ' in output)):
                raise ValueError((mode, checksum, captures))
            summary[mode] = {'machineCodeDumps': captures, 'checksum': checksum, 'receipt': receipt.name}
    finally:
        server.shutdown()
(folder / 'verified.json').write_text(json.dumps(summary, indent=2) + '\n')
