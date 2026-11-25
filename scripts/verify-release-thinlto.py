#!/usr/bin/env python3
"""Audit HAP libraries and detach matching symbols, optionally comparing a baseline."""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import zipfile


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path, nargs='?')
    parser.add_argument('candidate', type=Path)
    parser.add_argument('native', type=Path)
    parser.add_argument('launcher', type=Path)
    parser.add_argument('symbols', type=Path)
    parser.add_argument('--llvm-bin', type=Path, required=True)
    parser.add_argument('--final-release', action='store_true', help='Require release entry and Rust probe evidence')
    args = parser.parse_args()
    readelf = args.llvm_bin / 'llvm-readelf'
    objcopy = args.llvm_bin / 'llvm-objcopy'

    def read(binary, flag):
        return subprocess.check_output([readelf, flag, binary], text=True)

    def build_id(binary):
        ids = re.findall(r'Build ID: ([0-9a-f]+)', read(binary, '-n'))
        if len(ids) != 1:
            raise ValueError(f'Missing unique build ID in {binary}')
        return ids[0]

    entry_library = args.launcher.parent / 'harmonyos-build/entry/build/default/intermediates/cmake/default/obj/arm64-v8a/libentry.so'
    owned = {args.launcher.name: args.launcher, entry_library.name: entry_library}
    probe = args.launcher.parent / 'toolchain-probe'
    if args.final_release or probe.is_dir():
        for path in (probe / 'libohos_platform_probe.so', probe / 'cargo/aarch64-unknown-linux-ohos/release/libohos_rust_probe.so'):
            if not path.is_file():
                raise ValueError(f'Missing release toolchain probe: {path}')
            owned[path.name] = path
    services = {'lib' + name + '.so' for name in ('WebContent', 'Compositor', 'ImageDecoder', 'RequestServer',
                                                   'MediaServer', 'AudioServer', 'VideoDecoderServer')}
    for path in args.native.rglob('*.so'):
        if path.name in owned:
            raise ValueError(f'Ambiguous native library {path.name}')
        owned[path.name] = path
    if args.symbols.exists():
        parser.error('Choose a new symbols directory')
    args.symbols.parent.mkdir(parents=True, exist_ok=True)
    report = dict(candidate=digest(args.candidate), libraries={})
    if args.final_release:
        entry_root = args.launcher.parent / 'harmonyos-build/entry'
        databases = list(entry_root.glob('.cxx/default/default/*/arm64-v8a/compile_commands.json'))
        if len(databases) != 1:
            raise ValueError('Expected one entry compilation database')
        commands = [row['command'] for row in json.loads(databases[0].read_text()) if 'CMakeFiles/entry.dir/' in row['command']]
        if not commands:
            raise ValueError('Missing entry compilation command')
        for command in commands:
            flags = shlex.split(command)
            optimization = [flag for flag in flags if flag.startswith('-O')]
            if optimization[-1:] != ['-O2'] or '-DNDEBUG' not in flags:
                raise ValueError('Entry was not compiled with final release options')
        graph = subprocess.check_output(['ninja', '-C', probe, '-t', 'commands', 'ohos_rust_probe_build'], text=True)
        cargo = [line for line in graph.splitlines() if 'cargo build ' in line]
        if len(cargo) != 1 or '--release' not in shlex.split(cargo[0]):
            raise ValueError('Missing Cargo release build rule')
        report.update(entryCompileCommands=commands, rustReleaseCommand=cargo[0])
    if args.baseline:
        report['baseline'] = digest(args.baseline)
    comparison = zipfile.ZipFile(args.baseline) if args.baseline else nullcontext()
    with (comparison as old, zipfile.ZipFile(args.candidate) as new,
          tempfile.TemporaryDirectory(dir=args.symbols.parent) as tmp):
        detached = Path(tmp) / 'symbols'
        detached.mkdir()
        def names(archive):
            return sorted(name for name in archive.namelist() if name.endswith('.so'))
        entries = names(new)
        packaged = {Path(entry).name for entry in entries}
        if args.final_release and not {'libohos_rust_probe.so', 'libohos_platform_probe.so', 'libLadybird.so'} <= packaged & owned.keys():
            raise ValueError('Missing project library or matching release symbols input')
        if not services.issubset(owned) or not (services | {args.launcher.name, entry_library.name}).issubset(packaged):
            raise ValueError('Missing native services or launcher')
        if (old and names(old) != entries) or len(packaged) != len(entries):
            raise ValueError('The packaged shared library sets differ or contain duplicates')
        for member in new.infolist():
            if member.filename in entries:
                continue
            with new.open(member) as stream:
                if member.filename.endswith(('.debug', '.dwo', '.dwp')) or stream.read(4) == b'\x7fELF':
                    raise ValueError(f'Unexpected symbols or ELF outside the shared library set: {member.filename}')
        for entry in entries:
            path = Path(tmp) / Path(entry).name
            path.write_bytes(new.read(entry))
            row = report['libraries'][entry] = dict(candidate=digest(path))
            if old:
                with old.open(entry) as stream:
                    row['baseline'] = hashlib.file_digest(stream, 'sha256').hexdigest()
            sections = read(path, '-SW').split()
            if any(section.startswith(('.debug_', '.zdebug_')) or section in {'.gdb_index', '.gnu_debugdata', '.stab', '.stabstr'} for section in sections):
                raise ValueError(f'DWARF in signed HAP: {entry}')
            if args.final_release and 'SYMTAB' in sections:
                raise ValueError(f'Static symbol table in signed HAP: {entry}')
            if path.name in services:
                exports = subprocess.check_output([args.llvm_bin / 'llvm-nm', '-D', '--defined-only', path], text=True)
                if not any(line.split()[-1:] == ['LadybirdServiceMain'] for line in exports.splitlines()):
                    raise ValueError(f'Missing NCP entry: {entry}')
                row['serviceEntry'] = 'LadybirdServiceMain'
            source = owned.get(path.name)
            if source is None:
                if old and row['baseline'] != row['candidate']:
                    raise ValueError(f'Prebuilt dependency changed: {entry}')
                continue
            identifier = build_id(path)
            if identifier != build_id(source):
                raise ValueError(f'Build ID mismatch: {entry}')
            if args.final_release:
                image = Path(tmp) / 'loadable.bin'
                subprocess.run([objcopy, '-O', 'binary', path, image], check=True)
                row['loadableSha256'] = digest(image)
                subprocess.run([objcopy, '-O', 'binary', source, image], check=True)
                if digest(image) != row['loadableSha256']:
                    raise ValueError(f'Loadable content mismatch: {entry}')
            symbols = detached / (path.name + '.debug')
            subprocess.run([objcopy, '--only-keep-debug', source, symbols], check=True)
            debug_sections = read(symbols, '-SW').split()
            if build_id(symbols) != identifier or not {'.debug_info', '.debug_line'}.issubset(debug_sections):
                raise ValueError(f'Invalid detached symbols: {symbols}')
            row.update(buildId=identifier, symbols=symbols.name, symbolsSha256=digest(symbols))
            if args.final_release and path.name in ('libentry.so', 'libohos_rust_probe.so'):
                function, filename = ('RegisterEntryModule', 'hello.cpp') if path.name == 'libentry.so' else ('ohos_rust_probe', 'lib.rs')
                exports = subprocess.check_output([args.llvm_bin / 'llvm-nm', '-D', '--defined-only', path], text=True)
                addresses = [line.split()[0] for line in exports.splitlines() if line.split()[-1:] == [function]]
                if len(addresses) != 1:
                    raise ValueError(f'Missing unique {function} in {entry}')
                pc = '0x' + addresses[0]
                location = subprocess.check_output([args.llvm_bin / 'llvm-addr2line', '-e', symbols, pc], text=True).strip()
                source_file, _, line = location.rpartition(':')
                if Path(source_file).name != filename or not line.isdecimal() or int(line) < 1:
                    raise ValueError(f'Unresolved {function} at {pc}: {location}')
                row['symbolization'] = dict(function=function, pc=pc, location=location)
        detached.rename(args.symbols)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
