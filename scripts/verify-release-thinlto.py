#!/usr/bin/env python3
"""Compare signed ordinary HAP libraries and retain matching out-of-package symbols."""
import argparse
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
    parser.add_argument('baseline', type=Path)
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
    services = {'lib' + name + '.so' for name in ('WebContent', 'Compositor', 'ImageDecoder', 'RequestServer',
                                                   'MediaServer', 'AudioServer', 'VideoDecoderServer')}
    for path in args.native.rglob('*.so'):
        if path.name in owned:
            raise ValueError(f'Ambiguous native library {path.name}')
        owned[path.name] = path
    if args.symbols.exists():
        parser.error('Choose a new symbols directory')
    args.symbols.parent.mkdir(parents=True, exist_ok=True)
    report = dict(baseline=digest(args.baseline), candidate=digest(args.candidate), libraries={})
    with (zipfile.ZipFile(args.baseline) as old, zipfile.ZipFile(args.candidate) as new,
          tempfile.TemporaryDirectory(dir=args.symbols.parent) as tmp):
        detached = Path(tmp) / 'symbols'
        detached.mkdir()
        def names(archive):
            return sorted(name for name in archive.namelist() if name.endswith('.so'))
        entries = names(new)
        if not services.issubset(owned) or args.launcher.name not in {Path(entry).name for entry in entries}:
            raise ValueError('Missing native services or launcher')
        if names(old) != entries or len(set(entries)) != len(entries):
            raise ValueError('The packaged shared library sets differ or contain duplicates')
        for entry in entries:
            path = Path(tmp) / Path(entry).name
            path.write_bytes(new.read(entry))
            with old.open(entry) as stream:
                original = hashlib.file_digest(stream, 'sha256').hexdigest()
            row = report['libraries'][entry] = dict(baseline=original, candidate=digest(path))
            if re.search(r' [.](?:debug|zdebug)_[a-zA-Z0-9_]+', read(path, '-SW')):
                raise ValueError(f'DWARF in signed HAP: {entry}')
            if path.name in services:
                exports = subprocess.check_output([args.llvm_bin / 'llvm-nm', '-D', '--defined-only', path], text=True)
                if not any(line.split()[-1:] == ['LadybirdServiceMain'] for line in exports.splitlines()):
                    raise ValueError(f'Missing NCP entry: {entry}')
                row['serviceEntry'] = 'LadybirdServiceMain'
            source = owned.get(path.name)
            if source is None:
                if row['baseline'] != row['candidate']:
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
