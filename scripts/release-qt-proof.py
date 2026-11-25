"""Bind a fresh Qt kit to its patch inputs, compiler outputs and signed package member."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = 'plugins/platforms/libqohos.so'
MEMBER = 'libs/arm64-v8a/libqohos.so'


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def hashes(root, names):
    return {str(name): digest(root / name) for name in sorted(names)}


def output(*command):
    return subprocess.check_output(command, text=True).strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def patch_inputs(directory):
    return hashes(directory, [p.relative_to(directory) for p in (directory / 'patches/qt').glob('*.patch')])


def build_record(kit):
    revision = (kit / 'project-commit.txt').read_text().strip()
    patch_set = patch_inputs(kit)
    require(patch_set and patch_set == patch_inputs(ROOT), 'Qt 补丁与项目工作树不符')
    names = output('git', '-C', ROOT, 'ls-tree', '-r', '--name-only', revision, 'patches/qt').splitlines()
    require(set(patch_set) == {name for name in names if name.endswith('.patch')}, 'Qt 补丁与提交清单不符')
    for name, fingerprint in patch_set.items():
        blob = subprocess.check_output(['git', '-C', ROOT, 'show', f'{revision}:{name}'])
        require(hashlib.sha256(blob).hexdigest() == fingerprint, name)
    source = kit / '.local/src/qtbase'
    bootstrap = output('git', '-C', ROOT, 'show', revision + ':scripts/bootstrap-qt.sh')
    qt_revision = re.search(r'^qt_revision="([a-f0-9]{40})"$', bootstrap, re.M)[1]
    output(sys.executable, ROOT / 'scripts/apply-recorded-source-patches.py', '--verify-only', '--source', source,
           '--revision', qt_revision, '--patch-dir', kit / 'patches/qt')
    build = kit / '.local/build/qt-ohos'
    prefix = kit / '.local/qt-ohos-6.12.0'
    cache = dict(line.split('=', 1) for line in (build / 'CMakeCache.txt').read_text().splitlines()
                 if '=' in line and not line.startswith(('#', '//')))
    for key, expected in [('CMAKE_HOME_DIRECTORY:INTERNAL', source), ('CMAKE_INSTALL_PREFIX:PATH', prefix),
                          ('QT_HOST_PATH:PATH', kit / '.local/qt-host-6.12.0')]:
        require(Path(cache[key]).resolve() == expected, key + ' 指向其他 Qt 树')
    patched = set()
    for name in patch_set:
        data = subprocess.check_output(['git', '-C', source, 'apply', '--numstat', '-z', kit / name])
        patched.update(Path(row.split(b'\t', 2)[2].decode()) for row in data.split(b'\0') if row)
    ninja = cache['CMAKE_MAKE_PROGRAM:FILEPATH']
    log = (build / '.ninja_log').read_text().splitlines()[1:]
    executed = {line.split('\t')[3] for line in log}
    require(PLUGIN in executed, '缺少本轮插件链接记录')
    affected = {str(source / path): path for path in patched if path.suffix == '.cpp'}
    compiled = {}
    dependencies = set()
    commands = output(ninja, '-C', build, '-t', 'commands', 'QOhosPlatformIntegrationPlugin')
    for line in commands.splitlines():
        if ' -c ' not in line or not any(name in line for name in affected):
            continue
        args = shlex.split(line)
        path = affected.get(args[args.index('-c') + 1])
        if path is None:
            continue
        obj = args[args.index('-o') + 1]
        require(obj in executed, '缺少实际编译记录 ' + obj)
        compiled[str(path)] = dict(command=line, object=obj, sha256=digest(build / obj))
        deps = output(ninja, '-C', build, '-t', 'deps', obj)
        dependencies.update(Path(dep.strip()).resolve() for dep in deps.splitlines() if dep.strip().startswith('/'))
    require(set(compiled) == {str(path) for path in affected.values()}, '补丁翻译单元未全部进入插件构建')
    for path in patched:
        if path.suffix in ('.h', '.hpp'):
            require(source / path in dependencies, '缺少实际头文件依赖 ' + str(path))
    installed = digest(prefix / PLUGIN)
    require(installed == digest(build / PLUGIN), '安装插件与本次链接产物不同')
    return dict(project=revision, qt=qt_revision, patches=patch_set,
                sources=hashes(source, patched), compiled=compiled, pluginSha256=installed,
                buildDirectory=str(build), prefix=str(prefix), cmakeCacheSha256=digest(build / 'CMakeCache.txt'),
                ninjaLogSha256=digest(build / '.ninja_log'))


def verify_member(hap, staged, installed, expected, strip):
    require(digest(installed) == expected == digest(staged), '构建凭据、安装前缀或打包输入的插件不一致')
    with zipfile.ZipFile(hap) as archive:
        require(archive.namelist().count(MEMBER) == 1, '包内插件缺失或重复')
        with archive.open(MEMBER) as stream:
            packaged = hashlib.file_digest(stream, 'sha256').hexdigest()
    transform = 'unmodified'
    if packaged != expected:
        with tempfile.TemporaryDirectory() as tmp:
            stripped = Path(tmp) / 'libqohos.so'
            subprocess.run([strip, '--strip-all', '-o', stripped, installed], check=True)
            require(packaged == digest(stripped), '实际 HAP 插件与本次插件及其 SDK strip-all 输出均不一致')
        transform = 'llvm-strip --strip-all'
    return dict(hapSha256=digest(hap), member=MEMBER, packagedSha256=packaged, inputSha256=expected, transform=transform)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='mode', required=True)
    for mode in ('record', 'verify', 'package'):
        cmd = sub.add_parser(mode)
        cmd.add_argument('kit', type=Path)
        if mode == 'package':
            cmd.add_argument('hap', type=Path)
            cmd.add_argument('entry', type=Path)
    args = parser.parse_args()
    kit = args.kit.resolve(strict=True)
    proof = kit / 'plugin-proof.json'
    actual = build_record(kit)
    if args.mode == 'record':
        with proof.open('x') as stream:
            print(json.dumps(actual, indent=2), file=stream)
        return
    require(actual == json.loads(proof.read_text()), 'Qt 构建凭据已改变')
    if args.mode == 'package':
        sdk = Path(os.environ.get('OHOS_SDK_ROOT', '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony'))
        report = verify_member(args.hap, args.entry / MEMBER, Path(actual['prefix']) / PLUGIN,
                               actual['pluginSha256'], sdk / 'native/llvm/bin/llvm-strip')
        print(json.dumps(dict(project=actual['project'], proofSha256=digest(proof), **report), indent=2))


if __name__ == '__main__':
    main()
