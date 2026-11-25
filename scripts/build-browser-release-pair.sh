#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
if [[ $# != 1 || -z $1 ]]; then
    echo '用法：bash scripts/build-browser-release-pair.sh 新输出目录' >&2
    exit 2
fi
mkdir -p "$(dirname "$1")"
mkdir "$1"
output=$(cd "$1" && pwd -P)
cd "$root"
git rev-parse HEAD > "$output/revision.txt"
git status --porcelain=v1 > "$output/worktree.txt"
shasum -a 256 patches/{ladybird,qt}/*.patch > "$output/patches.sha256"
rust_sysroot=$(rustc --print sysroot)
export DYLD_LIBRARY_PATH="$rust_sysroot/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
for preset in ohos-browser ohos-browser-webgl-shared-gpu; do
    mkdir "$output/$preset"
    export OH_LADYBIRD_CORE_BUILD="$output/$preset/native"
    export OH_LADYBIRD_PACKAGE_BUILD="$output/$preset/hap"
    bash scripts/build-browser.sh "$preset" 2>&1 | tee "$output/$preset/build.log"
done
