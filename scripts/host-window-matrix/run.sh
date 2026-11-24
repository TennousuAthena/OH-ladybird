#!/bin/bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd -P)
root=$(cd "$here/../.." && pwd -P)
work="$root/build/host-qt-window-capture"
commit=d8ecca1344ade9afc29c14992333cc32b5cabc9d
archive="$work/mac-ci.zip"
sdk="$root/build/host-qt-sdk/6.12.0/macos"
mkdir -p "$work"
if [[ ! -f "$archive" ]]; then
    cached="$root/build/host-mainwindow-matrix/mac-ci.zip"
    if [[ -f "$cached" ]]; then
        cp "$cached" "$archive.part"
    else
        gh api repos/LadybirdBrowser/ladybird/actions/artifacts/14954148117/zip > "$archive.part"
    fi
    mv "$archive.part" "$archive"
fi
echo "00a176658ba0db72cf70072a824cb5a18bd9f0a98e6a545ba3f335998274f698  $archive" | shasum -a 256 -c -
if [[ ! -d "$work/ci" ]]; then
    bundle=$(mktemp -d "$work/bundle.XXXXXX")
    unzip -p "$archive" ladybird-app-bundle.tar.gz | tar xz -C "$bundle"
    mv "$bundle" "$work/ci"
fi
if [[ ! -d "$work/source" ]]; then
    source_dir=$(mktemp -d "$work/source.XXXXXX")
    git -C "$root/.local/src/ladybird-d8ecca134" archive "$commit" | tar x -C "$source_dir"
    (cd "$source_dir" && patch -p1 < "$root/patches/ladybird/0042-ohos-responsive-window-toolbar.patch")
    for file in "$source_dir"/UI/Qt/WindowToolbar.{cpp,h}; do
        sed -i '' -e 's/^#ifdef AK_OS_OHOS$/#if 1/' -e 's/^#ifndef AK_OS_OHOS$/#if 0/' -e 's/<OhosWindowDensity.h>/<HostToolbarDensity.h>/' "$file"
    done
    python3 - "$source_dir/UI/Qt/main.cpp" <<'PY'
from pathlib import Path
import sys
main = Path(sys.argv[1])
source = main.read_text()
anchor = '    auto exit_status = TRY(app->execute());'
assert source.count(anchor) == 1
main.write_text(source.replace(anchor, '    extern void start_host_window_matrix();\n    start_host_window_matrix();\n' + anchor))
PY
    mv "$source_dir" "$work/source"
fi
cmake -S "$here" -B "$work/obj" -G Ninja -DCMAKE_PREFIX_PATH="$sdk" -DCMAKE_BUILD_TYPE=Release -DCMAKE_Swift_COMPILER=NOTFOUND -DCMAKE_OSX_DEPLOYMENT_TARGET=14.4
cmake --build "$work/obj" --target ladybird -j 8
browser="$work/ci/Ladybird.app/Contents/MacOS/Ladybird"
cp "$work/obj/qt/ladybird" "$browser"
output=$(mktemp -d "$work/results.XXXXXX")
echo "截图和测量目录 $output"
OH_MATRIX_OUTPUT="$output" QT_PLUGIN_PATH="$sdk/plugins" "$browser" --temporary-profile --test-mode "file://$here/page.html" > "$output/browser.log" 2>&1
python3 "$here/report.py" "$output"
