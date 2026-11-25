"""Host evidence for project HDC and uitest launches. All times are nanoseconds."""
import argparse
from contextlib import closing, contextmanager
import fcntl
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time


HERE = Path(__file__).resolve().parent
ENV = 'OH_LADYBIRD_HOST_LEDGER'
TOOLS = ('hdc', 'uitest')


def require(value, message):
    if not value:
        raise ValueError(message)


def connect(folder):
    return sqlite3.connect((folder/'ledger.sqlite').as_uri()+'?mode=rw', uri=True, timeout=5)


def check_argv(argv):
    require(isinstance(argv, list) and argv and all(isinstance(arg, str) for arg in argv)
            and argv[0], '缺少完整 argv')


def identity(argv, pid=None, ppid=None):
    check_argv(argv)
    return dict(pid=os.getpid() if pid is None else pid, ppid=os.getppid() if ppid is None else ppid,
                wallNs=time.time_ns(), monotonicNs=time.monotonic_ns(), argv=argv)


def snapshot():
    import psutil
    rows = []
    for proc in psutil.process_iter(['name', 'uids']):
        try:
            name = proc.info['name'] or ''
            tool = name in TOOLS
            if proc.pid != os.getpid() and not tool:
                uid = proc.info['uids']
                if not uid or uid.real != os.getuid() or not name.startswith(('python', 'Python', 'bash', 'zsh', 'sh')):
                    continue
            if proc.status() == psutil.STATUS_ZOMBIE:
                continue
            argv = proc.cmdline()
            check_argv(argv)
            if not tool and proc.pid != os.getpid():
                script = next((arg for arg in argv[1:] if not arg.startswith('-')), '')
                if not script.endswith(('.py', '.sh')) or not (Path(proc.cwd())/script).resolve().is_relative_to(HERE.parent):
                    continue
            row = identity(argv, proc.pid, proc.ppid())
            row['createdWallNs'] = round(proc.create_time()*1_000_000_000)
            rows.append(row)
        except psutil.NoSuchProcess:
            continue
    require(any(row['pid'] == os.getpid() for row in rows), '快照缺少采集进程')
    return rows


def append(folder, kind, evidence):
    with closing(connect(folder)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        count, closed = db.execute('SELECT count,closed FROM session').fetchone()
        size, last = db.execute('SELECT count(*), coalesce(max(seq),0) FROM events').fetchone()
        require(count == size == last and not closed and (count or kind == 'before'), '台账缺失或已关闭')
        db.execute('INSERT INTO events VALUES (?,?,?)', (count+1, kind, json.dumps(evidence)))
        db.execute('UPDATE session SET count=?,closed=?', (count+1, kind == 'after'))


def verify(folder, live=False, save_prefix=False, require_prefix=False):
    with closing(connect(folder)) as db:
        db.execute('BEGIN')
        count, closed = db.execute('SELECT count,closed FROM session').fetchone()
        entries = db.execute('SELECT seq,kind,evidence FROM events ORDER BY seq').fetchall()
        seal = db.execute('SELECT size FROM seal').fetchone()
    require(count == len(entries) and count > 0, '台账为空或缺行')
    dispatches = 0
    for index, (seq, kind, raw) in enumerate(entries, 1):
        if index == 1:
            allowed = ('before',)
        elif closed and index == count:
            allowed = ('after',)
        else:
            allowed = ('dispatch','process')
        require(index == seq and kind in allowed, '台账顺序错误或存在失败记录')
        event = json.loads(raw)
        rows = event['processes'] if kind in ('before','after') else [event]
        require(isinstance(rows, list) and rows, '进程快照为空')
        for row in rows:
            require(all(type(row[key]) is int and row[key] > 0 for key in ('pid','wallNs','monotonicNs'))
                    and type(row['ppid']) is int and row['ppid'] >= 0, '缺少时间或进程身份')
            check_argv(row['argv'])
            if kind in ('before','after'):
                require(type(row['createdWallNs']) is int and row['createdWallNs'] > 0, '缺少进程创建时间')
        if kind == 'dispatch':
            require(event['ppid'] > 0 and Path(event['executable']).is_absolute() and event['tool'] in TOOLS,
                    '工具或父进程身份缺失')
            dispatches += 1
        elif kind in ('before','after'):
            require(any(row['pid'] == event['collectorPid'] for row in rows), '快照缺少采集进程')
    require(live or closed, '缺少结束快照')
    require(dispatches, '项目 HDC/uitest 流水为空')
    prefix = folder/'before-first-start.jsonl'
    if save_prefix and not seal:
        require(not closed, '只能在采集期间封存启动前流水')
        import tempfile
        with tempfile.NamedTemporaryFile(mode='w', dir=folder) as stream:
            for seq, kind, raw in entries:
                print(json.dumps(dict(seq=seq, kind=kind, evidence=json.loads(raw))), file=stream)
            stream.flush()
            os.fsync(stream.fileno())
            os.link(stream.name, prefix)
        with closing(connect(folder)) as db, db:
            db.execute('INSERT INTO seal VALUES(1,?)',(count,))
        seal = (count,)
    if require_prefix or seal or prefix.exists():
        saved = [json.loads(line) for line in prefix.read_text().splitlines()]
        require(seal == (len(saved),) and len(saved) <= count and any(row['kind']=='dispatch' for row in saved),
                '封存流水为空或长度不符')
        for row, (seq,kind,raw) in zip(saved, entries):
            require(row == dict(seq=seq,kind=kind,evidence=json.loads(raw)), '封存流水与原始台账不符')
    return dispatches


def seal_before_start(folder):
    with (folder/'seal.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return verify(folder, live=True, save_prefix=True)


def starts_ability(argv):
    if 'shell' not in argv:
        return False
    words = argv[argv.index('shell')+1:]
    if len(words) == 1:
        try:
            words = shlex.split(words[0])
        except ValueError:
            return False
    return words[:2] == ['aa','start'] or words[:5] == ['date','+%s%3N','&&','aa','start']


def dispatch(folder, tool, executable, argv):
    details = dict(tool=tool, executable=executable, cwd=os.getcwd())
    try:
        require(tool in TOOLS and os.path.isabs(executable), '没有可核对的实际工具路径')
        if tool == 'hdc' and starts_ability(argv):
            seal_before_start(folder)
        append(folder, 'dispatch', dict(identity(argv), **details))
        os.execv(executable, argv)
    except Exception as error:
        append(folder, 'exec-error', dict(identity(argv), **details, error=str(error)))
        raise


def install_hook():
    """Redirect Python's direct tool launches, including absolute paths, before fork."""
    import inspect
    original = subprocess.Popen.__init__
    signature = inspect.signature(original)

    def audited(self, *args, **kwargs):
        bound = signature.bind(self, *args, **kwargs)
        fields = bound.arguments
        command = fields['args']
        argv = [command] if isinstance(command, (str, bytes, os.PathLike)) else list(command)
        if not isinstance(command, (str, bytes, os.PathLike)):
            fields['args'] = argv
        if argv and not fields.get('shell'):
            exe = os.fsdecode(fields.get('executable') or argv[0])
            tool = os.path.basename(exe)
            if tool in TOOLS:
                folder = Path(os.environ[ENV])
                env = fields.get('env')
                path = os.pathsep.join(os.get_exec_path(env))
                cwd = Path(fields.get('cwd') or os.getcwd()).resolve()
                if '/' in exe:
                    target = str((cwd/exe).resolve())
                else:
                    target = shutil.which(exe, path=os.pathsep.join(str(cwd/item) for item in path.split(os.pathsep)))
                if target == str(folder/'bin'/tool):
                    target = os.environ['OH_LEDGER_REAL_'+tool.upper()]
                if not target:
                    append(folder, 'exec-error', dict(identity(list(map(os.fsdecode,argv))), error='找不到 '+tool))
                    raise FileNotFoundError(exe)
                fields['args'] = [sys.executable, '-S', str(HERE/'host_input_ledger.py'), '_dispatch',
                                  str(folder), tool, target, *map(os.fsdecode, argv)]
                fields['executable'] = sys.executable
        return original(*bound.args, **bound.kwargs)

    subprocess.Popen.__init__ = audited
    return original


@contextmanager
def session(folder, hdc):
    if ENV in os.environ:
        require(getattr(subprocess, '_oh_ledger_armed', False), 'Python 台账钩子未加载')
        yield
        return
    folder = folder.resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    with closing(sqlite3.connect(folder/'ledger.sqlite')) as db:
        db.executescript('CREATE TABLE events(seq INTEGER PRIMARY KEY,kind TEXT,evidence TEXT);'
                         'CREATE TABLE seal(id INTEGER PRIMARY KEY CHECK(id=1),size INTEGER);'
                         'CREATE TABLE session(count INTEGER,closed INTEGER);INSERT INTO session VALUES(0,0);')
    (folder/'bin').mkdir()
    updates = {ENV:str(folder), 'PATH':str(folder/'bin')+os.pathsep+os.environ['PATH'],
               'PYTHONPATH':os.pathsep.join(filter(None, (str(HERE/'host-ledger-hook'),os.environ.get('PYTHONPATH')))),
               'HDC':str(folder/'bin'/'hdc')}
    for tool in TOOLS:
        real = shutil.which(hdc if tool == 'hdc' else tool)
        if real:
            real = os.path.abspath(real)
        updates['OH_LEDGER_REAL_'+tool.upper()] = real or ''
        shim = folder/'bin'/tool
        command = [sys.executable, '-S', str(HERE/'host_input_ledger.py'), '_dispatch', str(folder), tool, real or '']
        shim.write_text('#!/bin/sh\nexec '+shlex.join(command)+' "$0" "$@"\n')
        shim.chmod(0o700)
    append(folder, 'before', dict(collectorPid=os.getpid(), processes=snapshot()))
    previous = {key:os.environ.get(key) for key in updates}
    os.environ.update(updates)
    original = install_hook()
    subprocess._oh_ledger_armed = True
    try:
        yield
    finally:
        subprocess.Popen.__init__ = original
        del subprocess._oh_ledger_armed
        for key, value in previous.items():
            if value is None:
                del os.environ[key]
            else:
                os.environ[key] = value
        append(folder, 'after', dict(collectorPid=os.getpid(), processes=snapshot()))
        verify(folder)


def launch(command):
    child = None
    interrupted = False

    def forward(signum, frame):
        nonlocal interrupted
        interrupted = True
        if child is not None:
            child.send_signal(signal.SIGINT)

    previous = {sig:signal.signal(sig,forward) for sig in (signal.SIGINT,signal.SIGTERM)}
    try:
        child = subprocess.Popen(command, start_new_session=True)
        if interrupted:
            child.send_signal(signal.SIGINT)
        result = child.wait()
        return 130 if interrupted else result
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main():
    if sys.argv[1:2] == ['_start']:
        argv = sys.argv[2:]
        append(Path(os.environ[ENV]), 'process', identity(argv))
        os.execvp(argv[0], argv)
    if sys.argv[1:2] == ['_dispatch']:
        folder, tool, target, *argv = sys.argv[2:]
        dispatch(Path(folder), tool, target, argv)
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    run = modes.add_parser('run')
    run.add_argument('--output', required=True, type=Path)
    run.add_argument('--hdc', default=os.environ.get('HDC','hdc'))
    run.add_argument('command', nargs='+')
    check = modes.add_parser('verify')
    check.add_argument('output', type=Path)
    check.add_argument('--live', action='store_true')
    check.add_argument('--save-before-start', action='store_true')
    check.add_argument('--require-before-start', action='store_true')
    args = parser.parse_args()
    if args.mode == 'verify':
        folder = args.output.resolve()
        total = seal_before_start(folder) if args.save_before_start else verify(folder,args.live,require_prefix=args.require_before_start)
        print(json.dumps(dict(dispatches=total)))
        return 0
    with session(args.output, args.hdc):
        command = args.command
        if os.path.basename(command[0]) not in TOOLS:
            command = [sys.executable, '-S', __file__, '_start', *command]
        return launch(command)


if __name__ == '__main__':
    sys.exit(main())
