"""Exercise the Qt package verifier against the current kit and an archived signed package."""
import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import zipfile

proof = runpy.run_path(str(Path(__file__).with_name('release-qt-proof.py')))
parser = argparse.ArgumentParser()
parser.add_argument('kit', type=Path)
parser.add_argument('old_hap', type=Path)
parser.add_argument('old_entry', type=Path)
args = parser.parse_args()
kit = args.kit.resolve()
record = proof['build_record'](kit)
assert record == json.loads((kit / 'plugin-proof.json').read_text())
installed = Path(record['prefix']) / proof['PLUGIN']
member = proof['MEMBER']
old = args.old_entry / member
sdk = Path(os.environ.get('OHOS_SDK_ROOT', '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony'))
strip = sdk / 'native/llvm/bin/llvm-strip'
verify = proof['verify_member']
current_hash = record['pluginSha256']
old_hash = proof['digest'](old)
assert old_hash != current_hash
print('历史签名包', json.dumps(verify(args.old_hap, old, old, old_hash, strip), ensure_ascii=False))


def rejected(package, staged, source):
    try:
        verify(package, staged, source, current_hash, strip)
    except ValueError as error:
        print('按预期拒绝', error)
    else:
        raise AssertionError('接受了不匹配的插件')


with tempfile.TemporaryDirectory() as temporary:
    work = Path(temporary)
    package = work / 'member-only.zip'
    stripped = work / 'libqohos.so'
    subprocess.run([strip, '--strip-all', '-o', stripped, installed], check=True)
    for source in (installed, stripped):
        with zipfile.ZipFile(package, 'w') as archive:
            archive.write(source, member)
        print('独立成员样本', json.dumps(verify(package, installed, installed, current_hash, strip), ensure_ascii=False))
    rejected(package, installed, old)
    rejected(package, old, installed)
    rejected(args.old_hap, installed, installed)
    with zipfile.ZipFile(package, 'w') as archive:
        archive.writestr(member, stripped.read_bytes() + b'changed')
    rejected(package, installed, installed)
