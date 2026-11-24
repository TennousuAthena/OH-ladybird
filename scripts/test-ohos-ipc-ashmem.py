"""Run the OHOS transport binaries against an ashmem-enabled ARM64 kernel on the host."""
import argparse
import gzip
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess


def build_peers(native, output, guest):
    spec = next(entry for entry in json.loads((native / 'compile_commands.json').read_text())
                if entry['file'].endswith('/LibIPC/TransportSocket.cpp'))
    source = Path(spec['file']).parents[2]
    if Path(spec['directory']).resolve() != native:
        raise ValueError('编译数据库指向其他构建目录')
    flags = shlex.split(spec['command'])
    sysroot = Path(next(flag.split('=', 1)[1] for flag in flags if flag.startswith('--sysroot=')))
    llvm = sysroot.parent / 'llvm/bin'
    peer = Path(__file__).resolve().parents[1] / 'probes/core/tests/ohos-ipc-0047-peer.cpp'
    subprocess.run([*flags[:flags.index('-o')], '-c', peer, '-o', output / 'peer.o'], cwd=native, check=True)
    objects = []
    for library in ['Libraries/LibIPC', 'ak-foundation/AK', 'Libraries/LibCore', 'Libraries/LibThreading']:
        objects.extend((native / library / 'CMakeFiles').rglob('*.cpp.o'))
    subprocess.run([llvm / 'llvm-ar', 'rcs', output / 'transport.a', *objects], check=True)
    deps = native / 'ak-foundation/dependencies'
    archives = [next(deps.rglob(name)) for name in ['libsimdutf-nostdlibcxx.a', 'libzmij.a', 'libmimalloc-secure.a', 'libfmt.a']]
    subprocess.run([llvm / 'clang++', '--target=aarch64-linux-ohos', '--sysroot=' + str(sysroot), '-static',
                    '-Wl,--gc-sections', output / 'peer.o', output / 'transport.a', *archives, '-o', guest / 'peer'], check=True)

    recipe = next(line for line in (native / 'build.ninja').read_text().splitlines()
                  if line.startswith('  COMMAND = ') and '/cargo-compositor_core.log ' in line)
    argv = shlex.split(recipe.split(' -E env ', 1)[1])
    cargo_index = next(index for index, word in enumerate(argv) if Path(word).name == 'cargo')
    env = dict(os.environ, CARGO_NET_OFFLINE='true')
    env.update(word.split('=', 1) for word in argv[:cargo_index])
    env.pop('FFI_OUTPUT_DIR', None)
    env['CARGO_TARGET_AARCH64_UNKNOWN_LINUX_OHOS_RUSTFLAGS'] += ' -C target-feature=+crt-static -C link-arg=-static'
    result = subprocess.run([argv[cargo_index], 'test', '--no-run', '--locked', '--release', '--lib', '-p', 'libipc_rust',
                             '--target', 'aarch64-unknown-linux-ohos', '--target-dir', output / 'cargo', '--message-format=json'],
                            cwd=source, env=env, stdout=subprocess.PIPE, text=True, check=True)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    binary = next(event['executable'] for event in events if event.get('executable') and event['target']['name'] == 'libipc_rust')
    shutil.copy2(binary, guest / 'ipc-tests')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ['native', 'kernel', 'busybox', 'output']:
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    guest = output / 'root'
    for directory in ['bin', 'dev', 'proc', 'tmp']:
        (guest / directory).mkdir(parents=True)
    shutil.copy2(args.busybox, guest / 'bin/busybox')
    build_peers(args.native.resolve(), output, guest)
    init = guest / 'init'
    init.write_text('''#!/bin/busybox sh
/bin/busybox --install -s /bin
export PATH=/bin
mknod /dev/console c 5 1
exec </dev/console >/dev/console 2>&1
mount -t proc proc /proc
mknod /dev/null c 1 3
mknod /dev/urandom c 1 9
mknod /dev/ashmem c 10 "$(awk '$2 == "ashmem" {print $1}' /proc/misc)"
chmod 666 /dev/ashmem /dev/null
chmod 1777 /tmp
ulimit -Hn 65536 && ulimit -Sn 65536
/ipc-tests --test-threads=1 && timeout 30 /peer && echo IPC_0047_PASS
poweroff -f
''')
    init.chmod(0o755)
    names = '\n'.join(str(path.relative_to(guest)) for path in sorted(guest.rglob('*'))) + '\n'
    archive = subprocess.run(['cpio', '-o', '-H', 'newc'], input=names.encode(), cwd=guest, capture_output=True, check=True)
    ramdisk = output / 'initramfs.gz'
    ramdisk.write_bytes(gzip.compress(archive.stdout, compresslevel=1))
    command = ['qemu-system-aarch64', '-machine', 'virt', '-accel', 'hvf', '-cpu', 'host', '-m', '768', '-smp', '2',
               '-nodefaults', '-display', 'none', '-serial', 'stdio', '-monitor', 'none', '-nic', 'none', '-no-reboot',
               '-kernel', args.kernel, '-initrd', ramdisk, '-append', 'console=ttyAMA0 rdinit=/init panic=-1 loglevel=3']
    log = output / 'guest.log'
    with log.open('wb') as stream:
        subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, timeout=90, check=True)
    if 'IPC_0047_PASS' not in log.read_text().splitlines():
        raise SystemExit('回归失败，详见 ' + str(log))
    print('跨 UID 双向互通通过，记录保存在 ' + str(log))


if __name__ == '__main__':
    main()
