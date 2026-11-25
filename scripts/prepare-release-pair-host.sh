#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
if [[ $# -lt 1 || $# -gt 2 ]]; then
    echo '用法：bash scripts/prepare-release-pair-host.sh 新证据目录 [项目提交]' >&2
    exit 2
fi
revision=$(git -C "$root" rev-parse --verify "${2:-HEAD}^{commit}")
mkdir -p "$(dirname "$1")"
mkdir "$1"
out=$(cd "$1" && pwd -P)
exec > >(tee "$out/preparation.log") 2>&1
printf '%s\n' "$revision" > "$out/project-commit.txt"
git -C "$root" status --porcelain --untracked-files=no > "$out/worktree-at-start.txt"
chromium=${CHROMIUM:-/Applications/Chromium.app/Contents/MacOS/Chromium}
for pass in first second; do
    project="$out/$pass/project"
    mkdir -p "$project/.local/src"
    git -C "$root" archive "$revision" | tar -x -C "$project"
    cd "$project"
    shasum -a 256 patches/{ladybird,qt}/*.patch > "$out/$pass/patches.sha256"
    ladybird_revision=$(python3 -c 'import json; print(json.load(open("probes/core/dependencies.json"))["ladybirdRevision"])')
    qt_revision=$(sed -n 's/^qt_revision="\([0-9a-f]*\)"$/\1/p' scripts/bootstrap-qt.sh)
    for component in ladybird qtbase; do
        src="$project/.local/src/$component"
        base=$qt_revision
        seed=${QT_GIT_SEED:-$root/.local/src/qtbase}
        if [[ $component == ladybird ]]; then
            base=$ladybird_revision
            seed=${LADYBIRD_GIT_SEED:-$root/.local/src/ladybird-${base:0:9}}
        fi
        git init -q "$src"
        git -C "$src" fetch -q --depth=1 --no-tags "$seed" "$base"
        git -C "$src" checkout -q --detach FETCH_HEAD
        test "$(git -C "$src" rev-parse HEAD)" = "$base"
        test -z "$(git -C "$src" status --porcelain)"
        for replay in initial repeat; do
            if [[ $component == ladybird ]]; then
                LADYBIRD_SOURCE_DIR="$src" bash scripts/bootstrap-ladybird-source.sh
            else
                python3 scripts/bootstrap-qt-source.py
            fi
            GIT_INDEX_FILE="$out/$pass/$component.index" git -C "$src" read-tree "$base"
            GIT_INDEX_FILE="$out/$pass/$component.index" git -C "$src" add -A
            GIT_INDEX_FILE="$out/$pass/$component.index" git -C "$src" write-tree > "$out/$pass/$component-$replay.tree"
        done
        cmp "$out/$pass/$component-initial.tree" "$out/$pass/$component-repeat.tree"
    done
done
for item in patches.sha256 ladybird-initial.tree qtbase-initial.tree; do
    cmp "$out/first/$item" "$out/second/$item"
done
cmake --list-presets > "$out/presets.txt"
for preset in ohos-browser ohos-browser-webgl-shared-gpu; do
    grep -E "^[[:space:]]*\"$preset\"([[:space:]]|$)" "$out/presets.txt"
done
for entry in build-browser-release-pair build-browser verify-browser-release run-frozen-device-regression install-browser-preserving-settings; do
    bash -n "scripts/$entry.sh"
done
for entry in collect-browser-startup collect-upstream-device-pages collect-browser-https collect-chinese-input collect-touch-gestures collect-navigation-tabs run-render-pixels; do
    python3 "scripts/$entry.py" --help > "$out/$entry-help.txt"
done
python3 scripts/test-platform-io-collect.py
python3 scripts/window-acceptance/test_evidence.py
python3 scripts/libjs-jit-0052/test_accept.py
for mode in off on; do
    python3 scripts/run-render-pixels.py --browser "$chromium" --webgl "$mode" | tee "$out/pixels-$mode.json"
done
printf '主机源码与功能脚本核查通过，项目提交 %s\n' "$revision" | tee "$out/completed.txt"
