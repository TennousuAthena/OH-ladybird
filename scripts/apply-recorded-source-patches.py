#!/usr/bin/env python3
"""Apply a pinned patch series without discarding unrelated source edits."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--patch-dir', type=Path, required=True)
    parser.add_argument('--verify-only', action='store_true', help='Require the complete series without changing the source')
    args = parser.parse_args()
    source = args.source.resolve()
    def git(*arguments, cwd=source, check=True):
        return subprocess.run(['git', *arguments], cwd=cwd, capture_output=True, check=check)
    if git('rev-parse', 'HEAD').stdout.decode().strip() != args.revision:
        raise SystemExit('Unexpected source revision')
    patches = sorted(args.patch_dir.resolve().glob('*.patch'))
    paths = set()
    for patch in patches:
        for record in git('apply', '--numstat', '-z', str(patch)).stdout.split(b'\0'):
            if record:
                path = record.split(b'\t', 2)[2].decode()
                if Path(path).is_absolute() or '..' in Path(path).parts:
                    raise SystemExit('Unsafe patch path')
                paths.add(path)
    changed = set(filter(None, git('diff', '--name-only', '-z', 'HEAD').stdout.decode().split('\0')))
    untracked = set(filter(None, git('ls-files', '--others', '--exclude-standard', '-z').stdout.decode().split('\0')))
    if changed - paths or untracked - paths:
        raise SystemExit('Source edits outside recorded patches; preserve them before rebuilding')
    def signature(directory):
        return {path: hashlib.sha256((directory / path).read_bytes()).hexdigest()
                if (directory / path).exists() else None for path in paths}
    current = signature(source)
    # Later patches may change earlier patch context. Reconstruct the stack
    # and checkpoints instead of reverse-checking each patch independently.
    with tempfile.TemporaryDirectory(prefix='oh-ladybird-source-patches-') as directory:
        expected = Path(directory)
        for path in paths:
            baseline = git('show', f'HEAD:{path}', check=False)
            if baseline.returncode == 0:
                output = expected / path
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(baseline.stdout)
        checkpoint = 0 if signature(expected) == current else None
        for index, patch in enumerate(patches, 1):
            git('apply', '--check', str(patch), cwd=expected)
            git('apply', str(patch), cwd=expected)
            if signature(expected) == current:
                checkpoint = index
        if checkpoint is None:
            raise SystemExit('Cached source differs from every recorded patch checkpoint')
        if args.verify_only and checkpoint != len(patches):
            raise SystemExit('Source is missing recorded patches')
        for patch in patches[checkpoint:]:
            git('apply', '--check', str(patch))
            git('apply', str(patch))
        if signature(source) != signature(expected):
            raise SystemExit('Source patch result mismatch')
    print(f'{source.name} {args.revision}: {len(patches)} recorded patches applied and matched')


if __name__ == '__main__':
    main()
