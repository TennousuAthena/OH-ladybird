import fcntl
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile


root = Path(__file__).resolve().parents[1]
port = Path(sys.argv[1]).resolve() / 'Meta/CMake/vcpkg/overlay-ports/pdfjs'
version = json.loads((port / 'vcpkg.json').read_text())['version']
checksum = re.search(r'SHA512 +([a-f0-9]{128})', (port / 'portfile.cmake').read_text()).group(1)
patch = port / '0001-ladybird-embed.patch'
destination = root / '.local/src' / f'pdfjs-{version}-{hashlib.sha256(patch.read_bytes()).hexdigest()[:16]}'
cache = root / '.local/cache'
cache.mkdir(parents=True, exist_ok=True)
destination.parent.mkdir(parents=True, exist_ok=True)
archive = cache / f'pdfjs-{version}-dist.zip'
with (cache / 'pdfjs.lock').open('a') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    if not destination.is_dir():
        with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
            staging = Path(temp)
            if not archive.is_file() or hashlib.sha512(archive.read_bytes()).hexdigest() != checksum:
                download = staging / archive.name
                subprocess.run(['curl', '--fail', '--location', '--retry', '3', '--output', str(download),
                                f'https://github.com/mozilla/pdf.js/releases/download/v{version}/{archive.name}'], check=True)
                if hashlib.sha512(download.read_bytes()).hexdigest() != checksum:
                    sys.exit('PDF.js archive differs from the upstream SHA512')
                download.replace(archive)
            tree = staging / 'pdfjs'
            with ZipFile(archive) as package:
                package.extractall(tree)
            subprocess.run(['patch', '-p1', '-i', str(patch)], cwd=tree, check=True, stdout=sys.stderr)
            (tree / 'web/locale/locale.json').write_text('{"en-us":"en-US/viewer.ftl"}')
            tree.rename(destination)
print(destination)
