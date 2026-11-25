"""Inspect the build and observed macOS processes used for supervision 14."""
import ctypes
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

FROZEN = 'd8ecca1344ade9afc29c14992333cc32b5cabc9d'
libproc = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
SAN = re.compile(r'clang_rt\.(asan|ubsan|tsan|msan)|___(asan|ubsan|tsan|msan)_')


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def stamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def record(file, **data):
    with file.open('a') as log:
        print(json.dumps(dict(time=stamp(), **data)), file=log)


def build_inputs(build, qt):
    native = build / 'native'
    src = build / 'src'
    if (output('git', '-C', src, 'rev-parse', 'HEAD') != FROZEN or output('git', '-C', src, 'status', '--porcelain')
            or (native / 'COMMIT').read_text().strip() != FROZEN):
        raise ValueError('源码或构建版本不符')
    cache = (native / 'CMakeCache.txt').read_text().splitlines()
    required = ['CMAKE_BUILD_TYPE:STRING=Release', 'ENABLE_JS_JIT:BOOL=ON',
                *['ENABLE_' + kind + '_SANITIZER:BOOL=OFF' for kind in ('ADDRESS', 'UNDEFINED', 'MEMORY', 'THREAD')]]
    if not set(required).issubset(cache) or '-fsanitize=' in (native / 'compile_commands.json').read_text():
        raise ValueError('编译选项不符')
    binaries = sorted(set(path.resolve() for path in [*qt.iterdir(), *(native / 'lib').glob('liblagom*.dylib')] if path.is_file()))
    report = {}
    for path in binaries:
        links = output('otool', '-L', path)
        if SAN.search(links) or SAN.search(output('nm', '-u', path)):
            raise ValueError(('Sanitizer', path))
        report[str(path)] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), links=links.splitlines()[1:])
    if not re.search(r'Qt6?Widgets', str(report[str(qt / 'Ladybird')])):
        raise ValueError('未链接 QtWidgets')
    return dict(commit=FROZEN, cache=required, binaries=report, host=output('uname', '-smr'))


def snapshot(work, label):
    rows = []
    for line in output('ps', '-axo', 'pid=,ppid=,%cpu=,comm=').splitlines():
        pid, parent, cpu, path = line.split(None, 3)
        rows.append(dict(pid=int(pid), parent=int(parent), cpu=float(cpu), path=path))
    blockers = [row for row in rows if re.fullmatch(r'(clang(\+\+)?(-\d+)?|cc1(plus)?|rustc|cargo|ninja|cmake|ld|ld64|swift-frontend|qemu-system-.+|emulator|hvd|Simulator)', Path(row['path']).name, re.I)]
    record(work / 'host.jsonl', label=label, load=os.getloadavg(), top=sorted(rows, key=lambda row: -row['cpu'])[:12], blockers=blockers)
    return rows, blockers


def quiet(work, label):
    count = 0
    while count < 3:
        _, blockers = snapshot(work, label + '-gate')
        count = 0 if blockers else count + 1
        if count < 3:
            time.sleep(10)


def audit(rows, browser, mode, seen, label, work, qt, build):
    children = {browser}
    while True:
        expanded = children | {row['pid'] for row in rows if row['parent'] in children}
        if expanded == children:
            break
        children = expanded
    for row in rows:
        pid = row['pid']
        if pid not in children or pid in seen:
            continue
        buffer = ctypes.create_string_buffer(4096)
        if libproc.proc_pidpath(pid, buffer, len(buffer)) <= 0:
            if subprocess.run(['ps', '-p', str(pid)], capture_output=True).returncode:
                continue
            raise OSError(ctypes.get_errno(), 'proc_pidpath', pid)
        path = Path(os.fsdecode(buffer.value)).resolve()
        if path.parent != qt or not path.is_file():
            raise ValueError(('外部进程', row))
        mapped = subprocess.run(['lsof', '-nP', '-a', '-p', str(pid), '-d', 'txt', '-Fn'], capture_output=True, text=True)
        if mapped.returncode:
            if subprocess.run(['ps', '-p', str(pid)], capture_output=True).returncode:
                continue
            raise ValueError(('无法核对映射', pid))
        images = [Path(line[1:]).resolve() for line in mapped.stdout.splitlines() if line.startswith('n/')]
        relevant = [img for img in images if img.name.startswith(('liblagom', 'libQt', 'Qt')) or SAN.search(str(img))]
        for img in relevant:
            expected = build / ('native' if img.name.startswith('liblagom') else 'deps')
            if not img.is_relative_to(expected) or SAN.search(str(img)):
                raise ValueError(('外部动态库', img))
        if path not in images:
            continue
        if path.name == 'Ladybird' and not any(re.search(r'Qt6?Widgets', img.name) for img in relevant):
            continue
        if path.name == 'WebContent':
            cmd = subprocess.run(['ps', 'eww', '-p', str(pid), '-o', 'command='], capture_output=True, text=True)
            if cmd.returncode:
                continue
            match = re.findall(r'(?:^|\s)LIBJS_JIT=(\S+)', cmd.stdout)
            if match != [mode] or not any(img.name.startswith('liblagom-web.') for img in relevant):
                raise ValueError((pid, match, relevant))
        seen[pid] = path.name
        record(work / 'processes.jsonl', label=label, pid=pid, parent=row['parent'], exe=str(path), jit=mode if path.name == 'WebContent' else None, images=list(map(str, relevant)))
