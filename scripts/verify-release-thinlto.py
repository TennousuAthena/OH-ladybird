#!/usr/bin/env python3
"""Audit HAP libraries and detach matching symbols, optionally comparing a baseline."""
import argparse
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import re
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
    if probe.is_dir():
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
            if re.search(r' [.]((z?debug_\w+)|gdb_index|gnu_debugdata|stab(str)?)\s', read(path, '-SW')):
                raise ValueError(f'DWARF in signed HAP: {entry}')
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
            symbols = detached / (path.name + '.debug')
            subprocess.run([objcopy, '--only-keep-debug', source, symbols], check=True)
            if build_id(symbols) != identifier or '.debug_info' not in read(symbols, '-SW'):
                raise ValueError(f'Invalid detached symbols: {symbols}')
            row.update(buildId=identifier, symbols=symbols.name, symbolsSha256=digest(symbols))
        detached.rename(args.symbols)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
