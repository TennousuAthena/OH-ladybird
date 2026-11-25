"""Record the Release engine's actual ThinLTO compile and link commands."""
import argparse
import hashlib
import json
import re
import shlex
import subprocess
from pathlib import Path


def inspect(native, linker):
    database = native / 'compile_commands.json'
    commands = json.loads(database.read_bytes())
    compiled = [row for row in commands if '-flto=thin' in row['command'].split()]
    cache = (native / 'CMakeCache.txt').read_text().splitlines()
    if 'CMAKE_BUILD_TYPE:STRING=Release' not in cache or 'OH_LADYBIRD_RELEASE_THINLTO:BOOL=ON' not in cache:
        raise ValueError('Expected OHOS Release + ThinLTO')
    links = {}
    for name in ('LibWeb', 'LibWebView', 'LibMedia'):
        target_commands = subprocess.check_output(['ninja', '-C', native, '-t', 'commands', name], text=True)
        link = target_commands.splitlines()[-1]
        args = shlex.split(link)
        if '-flto=thin' not in args or '--ld-path=' + str(linker.resolve()) not in args:
            raise ValueError('Missing ThinLTO or incorrect linker for ' + name)
        outputs = [row for row in commands if '/CMakeFiles/' + name + '.dir/' in row['output']]
        if not outputs or any('-flto=thin' not in row['command'].split() for row in outputs):
            raise ValueError('Missing ThinLTO compile command for ' + name)
        links[name] = dict(units=len(outputs), link=link)
    cargo = [line for line in (native / 'build.ninja').read_text().splitlines() if re.search(r'cargo rustc .*--target[= ]aarch64-unknown-linux-ohos', line)]
    if not cargo or any('--release' not in line.split() for line in cargo):
        raise ValueError('Missing target Cargo release rules')
    return dict(profile='Release', totalUnits=len(commands), thinLtoUnits=len(compiled), links=links,
                cargoReleaseRules=len(cargo), compileDatabaseSha256=hashlib.sha256(database.read_bytes()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('native', type=Path)
    parser.add_argument('linker', type=Path)
    options = parser.parse_args()
    print(json.dumps(inspect(options.native, options.linker), indent=2))
