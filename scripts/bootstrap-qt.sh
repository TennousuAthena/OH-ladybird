#!/usr/bin/env bash
# Build the minimal Qt 6.12.0 kit used by the Stage 0 Widgets probe.
set -euo pipefail

probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
qt_revision="025bdad181de241e81bf853c8a2d7bf3d19261a9"
qt_source="$probe_root/.local/src/qtbase"
qt_host_prefix="$probe_root/.local/qt-host-6.12.0"
qt_ohos_prefix="$probe_root/.local/qt-ohos-6.12.0"
qt_dependencies="$probe_root/.local/ohos-deps/additional-packages"
qt_archive="$probe_root/.local/downloads/ohos-additional-packages-20260415.zip"
qt_sdk_root="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}"
qt_jobs="${OH_LADYBIRD_JOBS:-8}"

if [[ ! -f "$qt_sdk_root/native/build/cmake/ohos.toolchain.cmake" ]]; then
    printf 'OHOS_SDK_ROOT must contain native/build/cmake/ohos.toolchain.cmake\n' >&2
    exit 2
fi
if [[ ! "$qt_jobs" =~ ^[1-9][0-9]*$ ]]; then
    printf 'OH_LADYBIRD_JOBS must be a positive integer\n' >&2
    exit 2
fi
mkdir -p "$probe_root/.local/src" "$probe_root/.local/downloads" \
    "$probe_root/.local/build/qt-host" "$probe_root/.local/build/qt-ohos" \
    "$probe_root/build/stage0"
if [[ ! -d "$qt_source/.git" ]]; then
    git clone --depth 1 --branch v6.12.0 --single-branch https://github.com/qt/qtbase.git "$qt_source"
fi
if [[ "$(git -C "$qt_source" rev-parse HEAD)" != "$qt_revision" ]]; then
    printf 'Unexpected Qt source revision; expected %s\n' "$qt_revision" >&2
    exit 2
fi
python3 "$probe_root/scripts/bootstrap-qt-source.py"
if [[ ! -f "$qt_archive" ]]; then
    curl -fL --max-time 180 --max-filesize 536870912 \
        'https://drive.usercontent.google.com/download?id=1muyUjBPS8B0CLEoLAhtGgxNY6C6W7TTl&export=download&confirm=t' \
        -o "$qt_archive"
fi
python3 - "$qt_archive" "$probe_root/.local/ohos-deps" <<'PY'
import hashlib
from pathlib import Path
import sys
import zipfile
archive = Path(sys.argv[1])
destination = Path(sys.argv[2]).resolve()
expected = 'fe3b77744659922977efd926b54a2534ff142f6a'
if hashlib.sha1(archive.read_bytes()).hexdigest() != expected:
    raise SystemExit('Qt additional packages checksum mismatch')
with zipfile.ZipFile(archive) as package:
    for name in package.namelist():
        if not (destination / name).resolve().is_relative_to(destination):
            raise SystemExit('Unsafe archive path')
    package.extractall(destination)
PY

python3 "$probe_root/scripts/remove-elf-rpath.py" "$qt_dependencies/lib/libjpeg.so" \
    "$probe_root/.local/clean-libs/libjpeg.so" \
    > "$probe_root/build/stage0/libjpeg-rpath-cleanup.json"

common_options=(-opensource -confirm-license -release -nomake examples -nomake tests
    -no-feature-network -no-feature-dbus -no-feature-sql -no-feature-xml
    -no-feature-testlib -no-feature-concurrent)
(
    cd "$probe_root/.local/build/qt-host"
    "$qt_source/configure" -prefix "$qt_host_prefix" "${common_options[@]}" \
        -no-gui -no-widgets -feature-harmonydeployqt
) > "$probe_root/build/stage0/qt-host-configure.log" 2>&1
cmake --build "$probe_root/.local/build/qt-host" --parallel "$qt_jobs" \
    > "$probe_root/build/stage0/qt-host-build.log" 2>&1
cmake --install "$probe_root/.local/build/qt-host" \
    > "$probe_root/build/stage0/qt-host-install.log" 2>&1
(
    cd "$probe_root/.local/build/qt-ohos"
    "$qt_source/configure" -prefix "$qt_ohos_prefix" "${common_options[@]}" \
        -no-use-gold-linker -no-pch -no-feature-printsupport \
        -ohos-sdk "$qt_sdk_root" -qt-host-path "$qt_host_prefix" -ohos-arch arm64-v8a -- \
        "-DCMAKE_FIND_ROOT_PATH=$qt_dependencies" \
        "-DNodeAddonApi_INCLUDE_DIR=$qt_dependencies/include" -DOHOS_STL=c++_shared \
        -DCMAKE_SKIP_RPATH=ON
) > "$probe_root/build/stage0/qt-ohos-configure.log" 2>&1
cmake --build "$probe_root/.local/build/qt-ohos" --parallel "$qt_jobs" \
    > "$probe_root/build/stage0/qt-ohos-build.log" 2>&1
cmake --install "$probe_root/.local/build/qt-ohos" \
    > "$probe_root/build/stage0/qt-ohos-install.log" 2>&1
printf 'Qt host kit: %s\nQt HarmonyOS kit: %s\nSDK: %s\n' "$qt_host_prefix" "$qt_ohos_prefix" "$qt_sdk_root"
