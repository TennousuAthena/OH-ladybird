import argparse
import hashlib
import json
from pathlib import Path
import tarfile


def verify(here, full):
    here = here.resolve()
    index = json.loads((here / 'index.json').read_bytes())
    files = index['files']
    with tarfile.open(here / 'raw.tar.gz') as archive:
        expected = {name for name, row in files.items() if row['archived']}
        assert set(archive.getnames()) == expected
        for member in archive:
            assert member.isfile() and member.size == files[member.name]['bytes']
            with archive.extractfile(member) as stream:
                assert hashlib.file_digest(stream, 'sha256').hexdigest() == files[member.name]['sha256'], member.name
        assert (here / 'release.json').read_bytes() == archive.extractfile(index['finalRelease']).read()
        for case in index['cases']:
            receipt = json.load(archive.extractfile(case['page']))
            assert receipt['runId'] == case['runId']
            print(case['edition'], case['suite'], case['runId'])
    if full:
        root = here.parents[2]
        for name, row in files.items():
            if not row['archived']:
                with (root / name).open('rb') as stream:
                    assert hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256'], name


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--full', action='store_true', help='同时核对本机完整 perf、trace 和 dump')
    parser.add_argument('--directory', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    verify(args.directory, args.full)
