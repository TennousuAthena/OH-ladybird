"""Build and audit two signed ordinary HAPs against the frozen local 0047 graph."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import zipfile


here = Path(__file__).resolve().parent
root = here.parents[1]
base = root / 'build/ipc-0047'
native = base / 'native'
project = base / 'hap'
outputs = Path('entry/build/default/outputs/default')
baseline = project / outputs / 'entry-default-signed.hap'
candidate = '4961ecbae0b830d35ba8a1bac15cc5980471d0b8'
output_root = root / 'build/gc-hap-pair'
output_root.mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix='pair-', dir=output_root))
print(work, flush=True)
log = (work / 'build.log').open('w', buffering=1)
studio = Path('/Applications/DevEco-Studio.app/Contents')
llvm = studio / 'sdk/default/openharmony/native/llvm/bin'
env = dict(os.environ, JAVA_HOME=str(studio / 'jbr/Contents/Home'),
           NODE_HOME=str(studio / 'tools/node'), DEVECO_SDK_HOME=str(studio / 'sdk'),
           HVIGOR_USER_HOME=str(root / '.local/hvigor'), CARGO_BUILD_JOBS='2')


def run(args, cwd=work):
    args = list(map(str, args))
    print(shlex.join(args), file=log)
    subprocess.run(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def graph(target):
    return subprocess.check_output(['ninja', '-C', native, '-t', 'commands', target], text=True).splitlines()


def replace_arg(args, flag, value):
    args[args.index(flag) + 1] = str(value)


def compile_entry(lines, name, target, folder, flags=()):
    line, = [line for line in lines if ' -c ' in line and line.endswith('/' + name)
             and target in line.split(' -o ')[1]]
    args = shlex.split(line)
    original = args[args.index('-o') + 1]
    obj = folder / (name + '.o')
    for flag, value in [('-o', obj), ('-MT', obj), ('-MF', str(obj) + '.d'), ('-c', work / name)]:
        replace_arg(args, flag, value)
    run(args + ['-I' + str(root / 'platform/ohos'), *flags], native)
    return {original: str(obj)}


def link(lines, folder, inputs):
    args = shlex.split(lines[-1].removeprefix(': && ').removesuffix(' && :'))
    output = folder / Path(args[args.index('-o') + 1]).name
    replace_arg(args, '-o', output)
    for old in inputs:
        if args.count(old) != 1:
            raise ValueError(old)
    args = [inputs.get(arg, arg) if not arg.startswith('--dependency-file=') else
            '--dependency-file=' + str(output) + '.d' for arg in args]
    run(args, native)
    return output


def entries(package):
    with zipfile.ZipFile(package) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError('Duplicate archive member')
        return {name: digest(archive.read(name)) for name in names}


def delta(left, right):
    return sorted(name for name in left.keys() | right.keys() if left.get(name) != right.get(name))


if digest(baseline.read_bytes()) != '3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62':
    raise ValueError('Unexpected signed 0047 baseline')
src = root / '.local/src/ladybird-ipc-0047'
run(['cp', '-cR', src, work / 'source'])
run(['patch', '-p1', '-i', here / 'config-report.patch'], work / 'source')
shutil.copy2(here / 'cache-test.rs', work / 'cache-test.rs')
run(['rustc', '+1.98.1', '--edition=2024', '-Adead_code', 'cache-test.rs', '-o', 'cache-test'])
for initial in ('unset', 'invalid', '0', '2', '65'):
    assignment = ['-u', 'LIBGC_MARKER_THREADS'] if initial == 'unset' else [f'LIBGC_MARKER_THREADS={initial}']
    run(['env', *assignment, './cache-test', initial])
for name in ('NativeServiceEntry.cpp', 'NativeServiceBootstrap.c'):
    (work / name).write_bytes(subprocess.check_output(['git', '-C', root, 'show', f'{candidate}:platform/ohos/{name}']))
run(['patch', '-p1', '-i', here / 'ready-report.patch'])
gc = graph('LibGC')
command, = [line for line in gc if '/cargo rustc ' in line and '--package libgc_rust ' in line]
args = shlex.split(command.split(' -- ', 1)[1].split(' && ', 1)[0])
ffi = work / 'ffi'
ffi.mkdir()
args = [arg.replace(str(src), str(work / 'source')) if not arg.startswith('FFI_OUTPUT_DIR=')
        else f'FFI_OUTPUT_DIR={ffi}' for arg in args]
replace_arg(args, '--target-dir', work / 'cargo')
run(args, work / 'source')
archive = 'aarch64-unknown-linux-ohos/release/liblibgc_rust.a'
libgc = link(gc, work, {'cargo/build/' + archive: str(work / 'cargo' / archive)})
web = graph('WebContent')
inputs = compile_entry(web, 'NativeServiceEntry.cpp', 'Services/WebContent/', work)
inputs['Libraries/LibGC/liblagom-gc.so'] = str(libgc)
webcontent = link(web, work, inputs)
bootstrap = graph('ohos_service_bootstrap')
stage = work / 'hap'
run(['rsync', '-a', '--exclude=.hvigor', '--exclude=.cxx', '--exclude=/entry/build', str(project) + '/', stage])
libs = stage / 'entry/libs/arm64-v8a'
frozen_entry = project / 'entry/build/default/intermediates/cmake/default/obj/arm64-v8a/libentry.so'
with (stage / 'entry/src/main/cpp/CMakeLists.txt').open('a') as cmake:
    cmake.write('\nadd_custom_command(TARGET entry POST_BUILD COMMAND cmake -E copy '
                f'"{frozen_entry}" "$<TARGET_FILE:entry>" VERBATIM)\n')
for lib in (libgc, webcontent):
    shutil.copy2(lib, libs / lib.name)
reports = {}
packages = {}
for mode in ('OFF', 'ON'):
    folder = work / mode
    folder.mkdir()
    flags = ['-DOHOS_WEB_GC_TWO_THREADS'] if mode == 'ON' else []
    inputs = compile_entry(bootstrap, 'NativeServiceBootstrap.c', 'ohos_service_bootstrap.dir', folder, flags)
    boot = link(bootstrap, folder, inputs)
    shutil.copy2(boot, libs / boot.name)
    run([studio / 'tools/hvigor/bin/hvigorw', '--mode', 'module', '-p', 'module=entry@default',
         '-p', 'product=default', 'assembleHap', '--no-daemon'], stage)
    signed = folder / ('gc-' + mode + '.hap')
    shutil.copy2(stage / outputs / 'entry-default-signed.hap', signed)
    run(['bash', root / 'scripts/verify-browser-release.sh', signed, native, folder / 'verify'])
    for signature in ('chain.cer', 'profile.p7b'):
        if (folder / 'verify' / signature).read_bytes() != (base / 'verification' / signature).read_bytes():
            raise ValueError(signature)
    reports[mode] = entries(signed)
    with zipfile.ZipFile(signed) as package:
        for lib, symbol, symbol_type in [(libgc, 'ohos_gc_marker_config', 'T'),
                                         (webcontent, 'ohos_gc_marker_config', 'U'),
                                         (boot, 'setenv', 'U')]:
            packaged = folder / ('packaged-' + lib.name)
            packaged.write_bytes(package.read('libs/arm64-v8a/' + lib.name))
            symbols = subprocess.check_output([llvm / 'llvm-nm', '-D', packaged], text=True)
            found = any(line.split()[-2:] == [symbol_type, symbol] for line in symbols.splitlines())
            if found != (lib != boot or mode == 'ON'):
                raise ValueError((mode, lib.name, symbol))
            print(mode, lib.name, symbol_type, symbol, found, file=log)
    (folder / 'entries.json').write_text(json.dumps(reports[mode], indent=2))
    packages[mode] = {'file': str(signed.relative_to(work)), 'sha256': digest(signed.read_bytes()),
                      'bytes': signed.stat().st_size, 'entries': len(reports[mode])}
    print(mode, packages[mode], file=log)
old = entries(baseline)
differences = {mode: delta(old, report) for mode, report in reports.items()}
differences['pair'] = delta(reports['OFF'], reports['ON'])
(work / 'differences.json').write_text(json.dumps(differences, indent=2))
prefix = 'libs/arm64-v8a/'
allowed = {prefix + name for name in (libgc.name, webcontent.name, boot.name)} | {'.pages.info'}
if differences['pair'] != [prefix + boot.name] or any(set(differences[m]) - allowed for m in reports):
    raise ValueError(differences)
run(['python3', here / 'test-report.py'])
summary = {'candidate': candidate, 'baselineSha256': digest(baseline.read_bytes()),
           'packages': packages, 'changedEntries': differences,
           'certificateChainSha256': digest((base / 'verification/chain.cer').read_bytes()),
           'profileSha256': digest((base / 'verification/profile.p7b').read_bytes())}
(work / 'verified.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(packages, indent=2))
