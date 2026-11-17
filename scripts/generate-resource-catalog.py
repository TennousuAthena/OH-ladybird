#!/usr/bin/env python3
"""Record the exact upstream resource bytes copied by the native Qt target."""
import argparse
import hashlib
import json
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--header', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    args = parser.parse_args()
    files = []
    for path in sorted(args.root.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'Resource symlink requires explicit handling: {path}')
        if path.is_file():
            data = path.read_bytes()
            files.append({'path': path.relative_to(args.root).as_posix(), 'bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest()})
    if not files:
        raise ValueError('Build the original Qt resource-copy target first')
    args.header.parent.mkdir(parents=True, exist_ok=True)
    lines = ['// Generated from actual upstream resources; do not edit.',
             'struct ResourceExpected { const char* path; size_t size; const char* sha256; };',
             'static constexpr ResourceExpected resource_expected[] = {']
    for item in files:
        lines.append('    { %s, %d, %s },' % (json.dumps(item['path']), item['bytes'], json.dumps(item['sha256'])))
    lines.append('};')
    header = '\n'.join(lines) + '\n'
    if not args.header.is_file() or args.header.read_text() != header:
        args.header.write_text(header)
    args.manifest.write_text(json.dumps({'files': files, 'totalBytes': sum(x['bytes'] for x in files)}, indent=2)+'\n')
    print(f'Resources: {len(files)} files, {sum(x["bytes"] for x in files)} bytes')

if __name__ == '__main__':
    main()
