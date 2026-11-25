"""Prepare both source trees, optionally build the control against a frozen ordinary release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / 'patches/ladybird/0054-ohos-parser-zone-reservation.patch'
SIGNED = Path('hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(*args, cwd=ROOT, env=None):
    subprocess.run(args, cwd=cwd, env=env, check=True)


def output(*args, cwd=ROOT, env=None):
    return subprocess.check_output(args, cwd=cwd, env=env, text=True).strip()


def proof(out, name, data):
    (out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + chr(10))


def prepare(out, seed):
    base = json.loads((ROOT / 'probes/core/dependencies.json').read_bytes())['ladybirdRevision']
    trees = {}
    for arm in ('without', 'with'):
        src = out / arm / 'source'
        src.mkdir(parents=True)
        run('git', 'init', '-q', src)
        run('git', 'fetch', '-q', '--no-tags', '--depth=1', seed, base, cwd=src)
        run('git', 'checkout', '-q', '--detach', 'FETCH_HEAD', cwd=src)
        args = ['--without-parser-0054'] if arm == 'without' else []
        run('bash', 'scripts/bootstrap-ladybird-source.sh', *args, env=dict(os.environ, LADYBIRD_SOURCE_DIR=str(src)))
        index = dict(os.environ, GIT_INDEX_FILE=str(out / arm / 'proof.index'))
        run('git', 'read-tree', 'HEAD', cwd=src, env=index)
        run('git', 'add', '-A', cwd=src, env=index)
        trees[arm] = output('git', 'write-tree', cwd=src, env=index)
        if arm == 'without':
            run('git', 'apply', '--cached', PATCH, cwd=src, env=index)
            restored = output('git', 'write-tree', cwd=src, env=index)
    if restored != trees['with'] or trees['with'] == trees['without']:
        raise ValueError('补回 0054 后的源码树与完整序列不匹配')
    proof(out, 'sources.json', dict(upstream=base, project=output('git', 'rev-parse', 'HEAD'),
                                   patchSha256=digest(PATCH), trees=trees, restoredTree=restored))


def members(hap):
    with zipfile.ZipFile(hap) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError(f'HAP 条目重名 {hap}')
        result = {}
        for name in names:
            with archive.open(name) as stream:
                result[name] = hashlib.file_digest(stream, 'sha256').hexdigest()
        return result


def build_options(native):
    settings = {}
    for line in (native / 'CMakeCache.txt').read_text().splitlines():
        if not line or line.startswith(('#', '//')) or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.split(':', 1)[0]
        if key.startswith(('ENABLE_', 'OH_LADYBIRD_ENABLE_', 'OH_LADYBIRD_SERVICE_', 'CMAKE_CXX_FLAGS', 'CMAKE_C_FLAGS', 'CMAKE_SHARED_LINKER_FLAGS')) or key in ('CMAKE_BUILD_TYPE', 'CMAKE_TOOLCHAIN_FILE', 'OH_LADYBIRD_NATIVE_API', 'OH_LADYBIRD_RUST_TOOLCHAIN', 'OH_LADYBIRD_MODERN_CLANG_ROOT'):
            settings[key] = value
    return settings


def build(out, release):
    normal = release / 'ohos-browser'
    patched = normal / SIGNED
    revision = (release / 'revision.txt').read_text().strip()
    if revision != output('git', 'rev-parse', 'HEAD') or (release / 'worktree.txt').read_text().strip() or output('git', 'status', '--porcelain'):
        raise ValueError('需要与最终普通包相同的已冻结干净移植仓版本')
    reference_hash = digest(patched)
    receipts = list((normal / 'hap').glob('release-evidence.*/package/package.sha256'))
    if len(receipts) != 1 or receipts[0].read_text().split()[0] != reference_hash:
        raise ValueError('最终普通包与该冻结构建的签后 SHA-256 回执不一致')
    run('shasum', '-a', '256', '-c', release / 'patches.sha256')
    base = (release / 'upstream-revision.txt').read_text().strip()
    if base != json.loads((out / 'sources.json').read_bytes())['upstream']:
        raise ValueError('最终普通包的上游提交与源码复验不一致')
    cache = (normal / 'native/CMakeCache.txt').read_text().splitlines()
    final_source = next(line.split('=', 1)[1] for line in cache if line.startswith('LADYBIRD_SOURCE_DIR:'))
    run('python3', 'scripts/apply-recorded-source-patches.py', '--source', final_source,
        '--revision', base, '--patch-dir', ROOT / 'patches/ladybird', '--verify-only')
    kit = release / 'qt-kit'
    arm = out / 'without'
    env = dict(os.environ, OH_LADYBIRD_RELEASE_QT_KIT=str(kit),
               OH_LADYBIRD_QT_HOST_PREFIX=str(kit / '.local/qt-host-6.12.0'),
               OH_LADYBIRD_QT_OHOS_PREFIX=str(kit / '.local/qt-ohos-6.12.0'),
               OH_LADYBIRD_CORE_BUILD=str(arm / 'native'), OH_LADYBIRD_PACKAGE_BUILD=str(arm / 'hap'),
               LADYBIRD_SOURCE_DIR=str(arm / 'source'), OH_LADYBIRD_JIT_SIGNING_PROFILE='', OH_LADYBIRD_DIAGNOSTICS='OFF')
    rust_lib = output('rustc', '--print', 'sysroot') + '/lib'
    env['DYLD_LIBRARY_PATH'] = os.pathsep.join(filter(None, [rust_lib, env.get('DYLD_LIBRARY_PATH')]))
    run('bash', 'scripts/build-browser.sh', 'ohos-browser', '--without-parser-0054', env=env)
    control = arm / SIGNED
    for label, directory in [('without', arm), ('with', normal)]:
        hap = directory / SIGNED
        run('bash', 'scripts/verify-browser-release.sh', hap, directory / 'native', out / (label + '-verify'), env=env)
        run('python3', 'scripts/release-qt-proof.py', 'package', kit, hap, hap.parents[4])
    for file in ('chain.cer', 'profile.p7b', 'jit-signing.json'):
        if digest(out / 'with-verify' / file) != digest(out / 'without-verify' / file):
            raise ValueError('签名输入不一致 ' + file)
    if digest(patched) != reference_hash:
        raise ValueError('参考包在构建期间改变')
    settings = {label: build_options(directory / 'native') for label, directory in [('without', arm), ('with', normal)]}
    proof(out, 'build-options.json', settings)
    if settings['with'] != settings['without'] or settings['with'].get('OH_LADYBIRD_ENABLE_DIAGNOSTICS') != 'OFF':
        raise ValueError('编译参数或诊断开关未匹配，见 build-options.json')
    if json.loads((out / 'with-verify/jit-signing.json').read_bytes()).get('variant') is not False:
        raise ValueError('需要普通签名包')
    before, after = members(control), members(patched)
    changed = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    engine = 'libs/arm64-v8a/liblagom-web.so'
    matched = before.keys() == after.keys() and engine in changed and set(changed) <= {engine, '.pages.info'}
    proof(out, 'packages.json', dict(without=dict(path=str(control), sha256=digest(control)),
                                    with0054=dict(path=str(patched), sha256=reference_hash),
                                    changedMembers=changed, matchedForMeasurement=matched))
    if not matched:
        raise SystemExit('签名包有额外差异或没有引擎差异，请复核 packages.json 后再排期')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='全新输出目录')
    parser.add_argument('--seed', type=Path, default=ROOT / '.local/src/ladybird', help='含固定提交的本地上游仓库')
    parser.add_argument('--release', type=Path, help='最终 build-browser-release-pair 输出；省略时只校验前后源码')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    prepare(out, args.seed.resolve())
    if args.release:
        build(out, args.release.resolve())
