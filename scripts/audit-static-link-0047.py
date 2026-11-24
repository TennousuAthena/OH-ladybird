"""Inspect the frozen arm64 HAP and replay only the Qt frontend's final link."""

import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
from zipfile import ZipFile


root = Path(__file__).resolve().parents[1]
native = root / 'build/ipc-0047/native'
hap = native.parent / 'hap/entry/build/default/outputs/default/entry-default-signed.hap'
digest = hashlib.sha256(hap.read_bytes()).hexdigest()
if digest != '3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62':
    raise SystemExit('Expected frozen 0047 signed HAP')
directory = root / 'build/static-link-audit'
directory.mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(dir=directory))
print(work, flush=True)
cache = (native / 'CMakeCache.txt').read_text()
tool = Path(re.search(r'^CMAKE_LINKER:FILEPATH=(.+)$', cache, re.M)[1]).parent


def run(*args, cwd=work):
    return subprocess.check_output(args, cwd=cwd, text=True)


def needed(path):
    return sorted(line.split('[', 1)[1].split(']', 1)[0] for line in
                  run(tool / 'llvm-readelf', '-d', path).splitlines() if '(NEEDED)' in line)


def symbols(path, mode):
    listing = run(tool / 'llvm-nm', '-D', mode, '--format=just-symbols', path)
    return set(listing.splitlines())


def build_id(path):
    notes = subprocess.check_output([tool / 'llvm-readelf', '-n', path])
    return re.search(rb'Build ID: ([0-9a-f]+)', notes)[1].decode()


graph = {}
roles = 'WebContent RequestServer ImageDecoder MediaServer AudioServer VideoDecoderServer Compositor'.split()
bootstrap = 'libohos_service_bootstrap.so'
singletons = ['_ZN4Core16EventLoopManager3theEv', '_ZN2GC4Heap3theEv', '_ZN8Ladybird4OHOS19ChildProcessManager3theEv']
owners = {symbol: {'definitions': [], 'imports': []} for symbol in singletons}
entries = {}
with ZipFile(hap) as package:
    for name in sorted(package.namelist()):
        if not name.startswith('libs/arm64-v8a/') or not name.endswith('.so'):
            continue
        path = work / Path(name).name
        if path.exists():
            raise ValueError(f'Ambiguous library name {path.name}')
        path.write_bytes(package.read(name))
        graph[path.name] = needed(path)
        defined = symbols(path, '--defined-only')
        imported = symbols(path, '--undefined-only')
        for symbol in singletons:
            if symbol in defined:
                owners[symbol]['definitions'].append(path.name)
            if symbol in imported:
                owners[symbol]['imports'].append(path.name)
        for role in roles:
            if path.name == f'lib{role}.so':
                assert 'LadybirdServiceMain' in defined
                entries[role] = path.name
            if path.name == bootstrap:
                assert f'Ladybird{role}Main' in defined
assert len(entries) == len(roles) and bootstrap in graph
assert all(len(row['definitions']) == 1 and row['imports'] for row in owners.values())
leaf = 'liblagom-wakelock.so'
assert [lib for lib, deps in graph.items() if leaf in deps] == ['libLadybird.so']

target = 'UI/Qt/libLadybird.so'
line = run('ninja', '-t', 'commands', target, cwd=native).splitlines()[-1]
tokens = shlex.split(line)
assert tokens[:2] == [':', '&&'] and tokens[-2:] == ['&&', ':']
link = tokens[2:-2]
assert not {'&&', ';', '||', '>'}.intersection(link)
archive = work / 'libprivate-wakelock.a'
original = work / 'libLadybird.so'
assert build_id(original) == build_id(native / target)
obj, = (native / 'Libraries/LibWakeLock/CMakeFiles/LibWakeLock.dir').rglob('OhosDisplaySleepInhibitor.cpp.o')
run(tool / 'llvm-ar', 'rcs', archive, obj)
candidate = work / 'candidate.so'
assert link[link.index('-o') + 1] == target
link[link.index('-o') + 1] = str(candidate)
depfile, = [arg for arg in link if arg.startswith('--dependency-file=')]
link[link.index(depfile)] = f'--dependency-file={work}/link.d'
index = link.index(f'Libraries/LibWakeLock/{leaf}')
link[index:index + 1] = [str(archive), '-lnative_window_manager']
link.extend(['-Wl,--threads=1', f'-Wl,--exclude-libs,{archive.name}', f'-Wl,-Map,{work}/frontend.map'])
(work / 'link-command.txt').write_text(shlex.join(link))
run(*link, cwd=native)
before = symbols(original, '--defined-only')
after = symbols(candidate, '--defined-only')
assert 'main' in before & after and leaf not in needed(candidate)
registry = [line.strip() for line in run(tool / 'llvm-nm', '-C', candidate).splitlines() if 'WakeLock::Detail::s_windows' in line]
assert registry and f'{archive.name}(OhosDisplaySleepInhibitor.cpp.o)' in (work / 'frontend.map').read_text()
sizes = {}
for label, path in [('baselineFrontend', native / target), ('baselineLeaf', native / 'Libraries/LibWakeLock' / leaf), ('candidateFrontend', candidate)]:
    stripped = work / f'{label}.stripped'
    run(tool / 'llvm-strip', '--strip-unneeded', '-o', stripped, path)
    sizes[label] = stripped.stat().st_size
role_archives = {}
for role, library in entries.items():
    command = run('ninja', '-t', 'commands', f'Services/{role}/{library}', cwd=native).splitlines()[-1]
    service_archive, = [arg for arg in shlex.split(command) if arg.startswith(f'Services/{role}/') and arg.endswith('service.a')]
    role_archives[role] = service_archive
imports_before = symbols(original, '--undefined-only')
imports_after = symbols(candidate, '--undefined-only')
result = {'hapSha256': digest, 'needed': graph, 'serviceEntries': entries, 'singletons': owners,
          'baselineFrontendBuildID': build_id(original), 'roleArchives': role_archives, 'strippedBytes': sizes,
          'addedImports': sorted(imports_after - imports_before), 'removedImports': sorted(imports_before - imports_after),
          'removedNeeded': sorted(set(needed(original)) - set(needed(candidate))),
          'addedNeeded': sorted(set(needed(candidate)) - set(needed(original))),
          'addedExports': sorted(after - before), 'removedExports': sorted(before - after),
          'candidateRegistry': registry}
(work / 'audit.json').write_text(json.dumps(result, indent=2) + chr(10))
print('ELF', len(graph), 'roles', len(entries), 'exports + / -', len(after - before), len(before - after))
