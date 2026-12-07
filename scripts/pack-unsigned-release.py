#!/usr/bin/env python3
"""Pack an unsigned, release-mode HAP from an already built and tested HarmonyOS project.

The staged project (the `harmonyos-build` directory produced by scripts/build-browser.sh) is copied fresh, then:
  * AppScope/app.json5 gets the requested versionName/versionCode (the native libraries do not embed either);
  * the signing configuration is removed, so hvigor produces only the unsigned HAP and nothing of this computer's
    debug signing is involved;
  * the earlier build's intermediates (.hvigor, entry/build, entry/.cxx, build) are dropped;
  * hvigor assembles it with buildMode=release (app.debug false, no ArkTS source maps).

The HAP is saved in a new directory under the output root together with its SHA-256, a manifest summary, the native
library check, the SDK's verify-app report (which must say there is no signature) and a comparison with the tested
signed package.

Usage:
  python3 scripts/pack-unsigned-release.py --project build/scroll-opt-hap/harmonyos-build \
      --tested build/scroll-opt-hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
      --version-name 0.2.0 --version-code 5
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
studio = Path('/Applications/DevEco-Studio.app/Contents')


def run(args, cwd, env):
    print(' '.join(map(str, args))[:300], flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--project', required=True, type=Path, help='staged harmonyos-build project to copy')
    parser.add_argument('--tested', required=True, type=Path, help='signed HAP that was installed and tested')
    parser.add_argument('--version-name', required=True)
    parser.add_argument('--version-code', required=True, type=int)
    parser.add_argument('--output-root', type=Path, default=root/'build/packages')
    parser.add_argument('--name', default='qixing-browser', help='file name prefix of the saved HAP')
    args = parser.parse_args()

    project = args.project.resolve()
    tested = args.tested.resolve()
    assert (project/'AppScope/app.json5').is_file(), project
    assert tested.is_file(), tested
    assert re.fullmatch(r'\d+\.\d+\.\d+', args.version_name), args.version_name

    env = dict(os.environ, JAVA_HOME=str(studio/'jbr/Contents/Home'), NODE_HOME=str(studio/'tools/node'),
               DEVECO_SDK_HOME=str(studio/'sdk'), HVIGOR_USER_HOME=str(root/'.local/hvigor'),
               npm_config_cache=str(root/'.local/npm'))
    env['PATH'] = str(studio/'tools/node/bin') + ':' + env['PATH']

    stamp = time.strftime('%Y%m%d-%H%M%S')
    package = args.output_root.resolve()/f'browser-{stamp}-unsigned'
    package.mkdir(parents=True)
    stage = package/'.stage'
    run(['cp', '-cR', project, stage], root, env)
    for leftover in ('.hvigor', 'entry/build', 'entry/.cxx', 'build'):
        shutil.rmtree(stage/leftover, ignore_errors=True)

    app = stage/'AppScope/app.json5'
    text = app.read_text()
    text, codes = re.subn(r'("versionCode"\s*:\s*)\d+', rf'\g<1>{args.version_code}', text, count=1)
    text, names = re.subn(r'("versionName"\s*:\s*)"[^"]*"', rf'\g<1>"{args.version_name}"', text, count=1)
    assert codes == 1 and names == 1, (codes, names)
    app.write_text(text)

    profile = stage/'build-profile.json5'
    text = profile.read_text()
    text, configs = re.subn(r'"signingConfigs"\s*:\s*\[.*?\n    \],', '"signingConfigs": [],', text, count=1, flags=re.S)
    text, products = re.subn(r'\n\s*"signingConfig"\s*:\s*"[^"]*",', '', text)
    assert configs == 1 and products == 1, (configs, products)
    assert 'storeFile' not in text and 'Password' not in text and 'certpath' not in text
    profile.write_text(text)

    run([studio/'tools/hvigor/bin/hvigorw', '--mode', 'module', '-p', 'module=entry@default', '-p', 'product=default',
         '-p', 'buildMode=release', 'assembleHap', '--no-daemon'], stage, env)

    outputs = stage/'entry/build/default/outputs/default'
    built = outputs/'entry-default-unsigned.hap'
    assert built.exists(), sorted(p.name for p in outputs.iterdir())
    assert not (outputs/'entry-default-signed.hap').exists()

    hap = package/f'{args.name}-{args.version_name}-unsigned.hap'
    shutil.copy2(built, hap)
    shutil.rmtree(stage)
    digest = hashlib.sha256(hap.read_bytes()).hexdigest()
    (package/'sha256.txt').write_text(f'{digest}  {hap.name}\n')

    with zipfile.ZipFile(hap) as archive, zipfile.ZipFile(tested) as reference:
        module = json.loads(archive.read('module.json'))
        names_here = set(archive.namelist())
        names_tested = set(reference.namelist())
        libraries = sorted(n for n in names_here if n.startswith('libs/'))
        same = [n for n in libraries if n in names_tested and archive.read(n) == reference.read(n)]
        summary = {
            'hap': hap.name,
            'sha256': digest,
            'size': hap.stat().st_size,
            'bundleName': module['app']['bundleName'],
            'versionName': module['app']['versionName'],
            'versionCode': module['app']['versionCode'],
            'debug': module['app'].get('debug', False),
            'buildMode': module['app'].get('buildMode'),
            'targetAPIVersion': module['app'].get('targetAPIVersion'),
            'deviceTypes': module['module'].get('deviceTypes'),
            'requestPermissions': [p['name'] for p in module['module'].get('requestPermissions', [])],
            'entries': len(names_here),
            'sourceMaps': sorted(n for n in names_here if n.endswith('.map')),
            'tested_package': str(tested),
            'only_here': sorted(names_here - names_tested),
            'only_in_tested': sorted(names_tested - names_here),
            'native_libraries': len(libraries),
            'native_libraries_identical_to_tested': len(same),
            'native_libraries_differing': sorted(set(libraries) - set(same)),
        }

    verify = subprocess.run([studio/'jbr/Contents/Home/bin/java', '-jar',
                             studio/'sdk/default/openharmony/toolchains/lib/hap-sign-tool.jar', 'verify-app',
                             '-inFile', hap, '-outCertChain', package/'no-cert.cer', '-outProfile', package/'no-profile.p7b'],
                            capture_output=True, text=True)
    (package/'verify-app.log').write_text(verify.stdout + verify.stderr)
    for leftover in (package/'no-cert.cer', package/'no-profile.p7b'):
        leftover.unlink(missing_ok=True)
    summary['verify_app_exit'] = verify.returncode
    summary['verify_app_success'] = 'verify-app success' in verify.stdout + verify.stderr
    assert not summary['verify_app_success'], 'the package is signed'
    (package/'package-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=1) + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    run([sys.executable, root/'scripts/check-native-libs.py', '--hap', hap, '--output', package/'native-libraries.json'],
        root, env)
    print('package', package)


main()
