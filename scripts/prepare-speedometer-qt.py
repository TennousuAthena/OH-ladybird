#!/usr/bin/env python3
"""Relink the cached Qt front end with the upstream entry point into a private bundle."""
import hashlib
import shlex
import subprocess
import tempfile
from pathlib import Path


root = Path(__file__).resolve().parents[1]
work = root / 'build/speedometer-supervision11'
work.mkdir(exist_ok=True)
cache = root / 'build/host-qt-window-capture'
objects = cache / 'obj'
archive = cache / 'mac-ci.zip'
digest = '00a176658ba0db72cf70072a824cb5a18bd9f0a98e6a545ba3f335998274f698'
with archive.open('rb') as stream:
    if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
        raise ValueError('主机归档哈希不匹配')
with tempfile.TemporaryDirectory(dir=work) as temporary:
    stage = Path(temporary)
    bundle = stage / 'Ladybird.app'
    with subprocess.Popen(['unzip', '-p', archive, 'ladybird-app-bundle.tar.gz'], stdout=subprocess.PIPE) as unzip:
        subprocess.run(['tar', 'xz', '-C', stage], stdin=unzip.stdout, check=True)
        if unzip.wait():
            raise RuntimeError('原始 bundle 提取失败')
    main = stage / 'main.cpp'
    main.write_bytes(subprocess.check_output(['git', '-C', root / '.local/src/ladybird-d8ecca134',
        'show', 'd8ecca1344ade9afc29c14992333cc32b5cabc9d:UI/Qt/main.cpp']))
    commands = subprocess.check_output(['ninja', '-t', 'commands', 'ladybird'], cwd=objects, text=True).splitlines()
    original = 'qt/CMakeFiles/ladybird.dir/main.cpp.o'
    compile_args = shlex.split(next(line for line in commands if f' -o {original} ' in line))
    compile_args[compile_args.index('-o') + 1] = str(stage / 'main.o')
    compile_args[compile_args.index('-MF') + 1] = str(stage / 'main.d')
    compile_args[-1] = str(main)
    subprocess.run(compile_args, cwd=objects, check=True)
    link = shlex.split(commands[-1])
    if link[:2] != [':', '&&'] or link[-2:] != ['&&', ':'] or sum(x.endswith('/capture.mm.o') for x in link) != 1:
        raise ValueError('无法识别 Qt 链接图')
    link = [arg for arg in link[2:-2] if not arg.endswith('/capture.mm.o')]
    link[link.index(original)] = str(stage / 'main.o')
    link[link.index('-o') + 1] = str(bundle / 'Contents/MacOS/Ladybird')
    subprocess.run(link, cwd=objects, check=True)
    bundle.rename(work / 'Ladybird.app')
