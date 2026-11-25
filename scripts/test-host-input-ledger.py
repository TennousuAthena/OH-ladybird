"""Only temporary host executables are launched by these tests."""
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

import host_input_ledger as ledger


CLI = str(ledger.HERE/'host_input_ledger.py')
WORDS = ['shell', 'uitest uiInput click "12 34"', '', '文 字']
FAKE = '''import json, os, sqlite3, sys, time
from pathlib import Path
folder = Path(os.environ['OH_LADYBIRD_HOST_LEDGER'])
with sqlite3.connect(folder/'ledger.sqlite') as db:
    assert db.execute("SELECT kind FROM events WHERE seq=1").fetchone() == ('before',)
    rows = [json.loads(raw) for raw, in db.execute("SELECT evidence FROM events WHERE kind='dispatch'")]
own, = [row for row in rows if row['pid'] == os.getpid()]
assert own['ppid'] == os.getppid() and own['monotonicNs'] <= time.monotonic_ns()
assert own['argv'][1:] == sys.argv[1:]
with (folder/('ran-'+str(os.getpid()))).open('x') as receipt:
    json.dump(own, receipt)
'''


class HostLedger(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.out = self.root/'host events'
        for name in ledger.TOOLS:
            exe = self.root/name
            exe.write_text('#!'+sys.executable+'\n'+FAKE)
            exe.chmod(0o700)

    def launch(self, *command):
        return subprocess.run([sys.executable, CLI, 'run', '--output', self.out, '--hdc', self.root/'hdc',
                               '--', *command], capture_output=True, text=True,
                              env=dict(os.environ, PATH=str(self.root)+':'+os.environ['PATH']))

    def test_entry_points_and_prelaunch_prefix(self):
        child = self.root/'nested.py'
        child.write_text('''import os, subprocess, sys
from pathlib import Path
cli, absolute, *words = sys.argv[1:]
assert subprocess.run([sys.executable,cli,'verify',os.environ['OH_LADYBIRD_HOST_LEDGER'],'--live']).returncode
subprocess.run([Path(absolute),*words],check=True)
subprocess.run([sys.executable,cli,'verify',os.environ['OH_LADYBIRD_HOST_LEDGER'],'--save-before-start'],check=True)
processes = [subprocess.Popen([command,*words]) for command in ('hdc',str(Path(absolute).with_name('uitest')))]
assert all(process.wait()==0 for process in processes)
subprocess.run(['/bin/sh','-c','"$HDC" "$@" && uitest "$@"','test',*words],check=True)
''')
        result = self.launch(sys.executable, child, CLI, self.root/'hdc', *WORDS)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ledger.verify(self.out), 5)
        self.assertEqual(len(list(self.out.glob('ran-*'))), 5)
        prefix = [json.loads(line) for line in (self.out/'before-first-start.jsonl').read_text().splitlines()]
        first, = [row['evidence'] for row in prefix if row['kind']=='dispatch']
        self.assertEqual(first['argv'], [str(self.root/'hdc'), *WORDS])
        self.assertTrue(any(row['kind']=='process' and str(child) in row['evidence']['argv'] for row in prefix))
        self.assertEqual(ledger.verify(self.out, require_prefix=True), 5)
        saved = self.out/'before-first-start.jsonl'
        prefix[-1]['evidence']['pid'] += 1
        saved.write_text(''.join(json.dumps(row)+'\n' for row in prefix))
        with self.assertRaisesRegex(ValueError,'不符'):
            ledger.verify(self.out, require_prefix=True)
        saved.unlink()
        with self.assertRaises(FileNotFoundError):
            ledger.verify(self.out, require_prefix=True)

    def test_missing_or_empty_evidence(self):
        result = self.launch('/usr/bin/true')
        self.assertNotEqual(result.returncode, 0)
        with self.assertRaisesRegex(ValueError,'流水为空'):
            ledger.verify(self.out)
        with self.assertRaises(sqlite3.OperationalError):
            ledger.verify(self.root/'absent')

    def test_first_launch_requires_prior_dispatch(self):
        result = self.launch(self.root/'hdc', 'shell', 'aa', 'start', '-b', 'fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('流水为空', result.stderr)
        self.assertEqual(list(self.out.glob('ran-*')), [])

    def test_timed_start_seals_prior_dispatch(self):
        result = self.launch('/bin/sh','-ec','hdc shell date; hdc shell "date +%s%3N && aa start -b fixture"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(ledger.verify(self.out, require_prefix=True), 2)
        saved = [json.loads(line) for line in (self.out/'before-first-start.jsonl').read_text().splitlines()]
        self.assertEqual([row['evidence']['argv'][1:] for row in saved if row['kind']=='dispatch'], [['shell','date']])

    def test_termination_waits_for_outer_cleanup(self):
        child = self.root/'holder.py'
        child.write_text('''import subprocess,sys,time
from pathlib import Path
try:
    Path(sys.argv[1]).touch()
    time.sleep(15)
finally:
    subprocess.run([sys.argv[2],'restore-fixture'],check=True)
''')
        ready = self.root/'ready'
        with subprocess.Popen([sys.executable, CLI, 'run', '--output', self.out, '--hdc', self.root/'hdc',
                               '--', sys.executable,child,ready,self.root/'hdc'],stderr=subprocess.PIPE) as proc:
            deadline = time.monotonic()+5
            while not ready.exists() and proc.poll() is None and time.monotonic()<deadline:
                time.sleep(.02)
            self.assertTrue(ready.exists())
            proc.send_signal(signal.SIGTERM)
            self.assertEqual(proc.wait(timeout=5),130)
        self.assertEqual(ledger.verify(self.out),1)
        receipt, = self.out.glob('ran-*')
        self.assertEqual(json.loads(receipt.read_text())['argv'][1:],['restore-fixture'])

    def test_incomplete_snapshot_and_dispatch(self):
        result = self.launch(self.root/'hdc', *WORDS)
        self.assertEqual(result.returncode, 0, result.stderr)
        with ledger.connect(self.out) as db:
            raw, = db.execute('SELECT evidence FROM events WHERE seq=1').fetchone()
            db.execute('UPDATE events SET evidence=? WHERE seq=1', (json.dumps(dict(processes=[])),))
            db.commit()
            with self.assertRaisesRegex(ValueError,'快照为空'):
                ledger.verify(self.out)
            db.execute('UPDATE events SET evidence=? WHERE seq=1',(raw,))
            db.execute("UPDATE events SET evidence=json_set(evidence,'$.argv',json('[]')) WHERE kind='dispatch'")
            db.commit()
            with self.assertRaisesRegex(ValueError,'argv'):
                ledger.verify(self.out)
            db.execute('DELETE FROM events WHERE seq=1')
            db.commit()
            with self.assertRaisesRegex(ValueError,'缺行'):
                ledger.verify(self.out)


if __name__ == '__main__':
    unittest.main()
