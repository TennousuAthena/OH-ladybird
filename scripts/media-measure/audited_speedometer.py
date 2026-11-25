"""Bind hosted Speedometer bytes to the audited Git tree and this arm's wrapper."""
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path
from tempfile import TemporaryFile


SUITE = 'Speedometer3.1'
TREE = 'f67a67ef89ac4fd2bd53febfabfc0a326951da4c'
EXPRESSIONS = ('<audio', '<video', 'AudioContext', 'new Audio', 'speechSynthesis', 'WebAudio', '.play(')


def scan(paths, root, receipt):
    files = {}
    hits = []
    for path in sorted(paths):
        data = path.read_bytes()
        name = str(path.relative_to(root))
        files[name] = hashlib.sha256(data).hexdigest()
        for expression in EXPRESSIONS:
            if expression.encode() in data:
                hits.append(dict(path=name, expression=expression))
    receipt.write_text(json.dumps(dict(tree=TREE, expressions=EXPRESSIONS, files=files, hits=hits), indent=2))
    if hits or not files:
        raise ValueError('无音频资源审计未通过，见 '+str(receipt))


def freeze(source, out):
    repo = subprocess.check_output(['git','-C',source,'rev-parse','--show-toplevel'], text=True).strip()
    frozen = out/'locked-source'
    suite = frozen/SUITE
    suite.mkdir(parents=True)
    with TemporaryFile() as archive:
        subprocess.run(['git','-C',repo,'archive','--format=tar',TREE], stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as tar:
            for member in tar:
                if member.isdir():
                    continue
                if not member.isfile() or Path(member.name).is_absolute() or '..' in Path(member.name).parts:
                    raise ValueError('锁定资源清单存在非普通文件')
                path = suite/member.name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(member).read())
                path.chmod(0o444)
    scan((p for p in suite.rglob('*') if p.is_file()), suite, out/'source-audit.json')
    return frozen.resolve()


class GuardedResources:
    def __init__(self, source, checkpoint):
        self.source = source
        self.checkpoint = checkpoint

    def verify_run(self, root, directory):
        suite = root/SUITE
        expected = {p.name for p in (self.source/SUITE).iterdir()} | {'browserbench-result.js'}
        if {p.name for p in suite.iterdir()} != expected or {p.name for p in root.iterdir()} != {SUITE,'start-state.json','benchmark-launcher.html'}:
            raise ValueError('实际发布的套件文件清单不符')
        for name in expected - {'index.html','browserbench-result.js'}:
            if not (suite/name).is_symlink() or (suite/name).resolve(strict=True) != self.source/SUITE/name:
                raise ValueError('基准资源未指向本批锁定副本 '+name)
        wrappers = [root/'start-state.json', root/'benchmark-launcher.html', suite/'index.html', suite/'browserbench-result.js']
        if any(p.is_symlink() or not p.is_file() for p in wrappers):
            raise ValueError('本轮启动文件不是独立普通文件')
        scan(wrappers, root, directory/'staged-audit.json')
