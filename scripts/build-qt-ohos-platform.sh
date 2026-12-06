#!/usr/bin/env bash
# Rebuild only the recorded OHOS Qt platform changes in the prepared kit.
set -euo pipefail
probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
qt_build="$probe_root/.local/build/qt-ohos"
qt_prefix="${OH_LADYBIRD_QT_OHOS_PREFIX:-$probe_root/.local/qt-ohos-6.12.0}"
python3 "$probe_root/scripts/bootstrap-qt-source.py"
if [[ ! -f "$qt_build/CMakeCache.txt" ]]; then
    printf 'Prepare the pinned Qt kit with scripts/bootstrap-qt.sh first\n' >&2
    exit 2
fi
cmake --build "$qt_build" --target QOhosPlatformIntegrationPlugin --parallel 4
cmake "-DCMAKE_INSTALL_PREFIX=$qt_prefix" -DCMAKE_INSTALL_LOCAL_ONLY=ON \
    -P "$qt_build/src/plugins/platforms/ohos/cmake_install.cmake"
# The app template carries recorded changes too (system back, free window mode). Installing the plugin alone leaves
# the kit's old ETS files, and packages built from them silently lack those features.
cp -R "$probe_root/.local/src/qtbase/src/harmonyos/templates/entry/." "$qt_prefix/src/harmonyos/templates/entry/"
python3 - "$probe_root" "$qt_prefix" <<'PY'
from pathlib import Path
import hashlib, json, sys
root, prefix = map(Path, sys.argv[1:])
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
built = root / '.local/build/qt-ohos/plugins/platforms/libqohos.so'
installed = prefix / 'plugins/platforms/libqohos.so'
if digest(built) != digest(installed):
    raise SystemExit('Qt platform install differs from the built plugin')
data = {'revision': '025bdad181de241e81bf853c8a2d7bf3d19261a9',
        'patches': {str(p.relative_to(root)): digest(p) for p in sorted((root / 'patches/qt').glob('*.patch'))},
        'sourceSha256': digest(root / '.local/src/qtbase/src/plugins/platforms/ohos/qohosplatformbackingstore.cpp'),
        'sources': {name: digest(root / '.local/src/qtbase' / name) for name in
                    ('src/plugins/platforms/ohos/qohosplatformbackingstore.cpp',
                     'src/plugins/platforms/ohos/qohosplatformbackingstoregl.cpp',
                     'src/plugins/platforms/ohos/qohosplatformintegration.cpp',
                     'src/plugins/platforms/ohos/render/qohoswindowproxy.cpp')},
        'builtPlugin': str(built), 'installedPlugin': str(installed),
        'pluginSha256': digest(installed), 'matchingBuildAndInstall': True}
(prefix / 'ohos-platform-provenance.json').write_text(json.dumps(data, indent=2) + '\n')
print('Qt OHOS platform build and install match')
PY
