#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
if [[ ( $# != 1 && $# != 2 ) || -z $1 ]]; then
    echo '用法：bash scripts/build-browser-release-pair.sh 新输出目录 [已完成的独立 Qt kit]' >&2
    exit 2
fi
mkdir -p "$(dirname "$1")"
mkdir "$1"
output=$(cd "$1" && pwd -P)
cd "$root"
git rev-parse HEAD > "$output/revision.txt"
git status --porcelain=v1 > "$output/worktree.txt"
shasum -a 256 patches/{ladybird,qt}/*.patch > "$output/patches.sha256"
if [[ $# == 2 ]]; then
    export OH_LADYBIRD_RELEASE_QT_KIT
    OH_LADYBIRD_RELEASE_QT_KIT=$(cd "$2" && pwd -P)
    qt_revision=$(cat "$OH_LADYBIRD_RELEASE_QT_KIT/project-commit.txt")
    git diff --exit-code "$qt_revision" HEAD -- patches/qt scripts/{bootstrap-qt.sh,bootstrap-qt-source.py,apply-recorded-source-patches.py,remove-elf-rpath.py}
    python3 scripts/release-qt-proof.py verify "$OH_LADYBIRD_RELEASE_QT_KIT"
else
    export OH_LADYBIRD_RELEASE_QT_KIT="$output/qt-kit"
    bash scripts/bootstrap-release-qt.sh "$OH_LADYBIRD_RELEASE_QT_KIT" "$(cat "$output/revision.txt")"
fi
export OH_LADYBIRD_QT_HOST_PREFIX="$OH_LADYBIRD_RELEASE_QT_KIT/.local/qt-host-6.12.0"
export OH_LADYBIRD_QT_OHOS_PREFIX="$OH_LADYBIRD_RELEASE_QT_KIT/.local/qt-ohos-6.12.0"
mkdir -p "$root/.local/src"
export LADYBIRD_SOURCE_DIR
LADYBIRD_SOURCE_DIR=$(mktemp -d "$root/.local/src/ladybird-release.XXXXXX")
bash scripts/bootstrap-ladybird-source.sh 2>&1 | tee "$output/bootstrap.log"
git -C "$LADYBIRD_SOURCE_DIR" rev-parse HEAD > "$output/upstream-revision.txt"
git -C "$LADYBIRD_SOURCE_DIR" diff --binary HEAD > "$output/upstream-tracked.diff"
git -C "$LADYBIRD_SOURCE_DIR" ls-files --others --exclude-standard > "$output/upstream-additions.txt"
if git -C "$LADYBIRD_SOURCE_DIR" grep --untracked -n -e '^<<<<<<< ' -e '^>>>>>>> ' > "$output/conflict-markers.txt"; then
    echo '新源码树含未解决的冲突标记' >&2
    exit 1
else
    status=$?
    [[ $status == 1 ]] || exit "$status"
fi
rust_sysroot=$(rustc --print sysroot)
mkdir -p "$output/llvm/bin" "$output/llvm/lib"
cp "$rust_sysroot/lib/rustlib/aarch64-apple-darwin/bin/rust-lld" "$output/llvm/bin/ld.lld"
ln -s "$rust_sysroot/lib/libLLVM.dylib" "$output/llvm/lib/libLLVM.dylib"
export OH_LADYBIRD_RELEASE_LTO_LINKER="$output/llvm/bin/ld.lld"
"$OH_LADYBIRD_RELEASE_LTO_LINKER" --version > "$output/lld-version.txt"
export DYLD_LIBRARY_PATH="$rust_sysroot/lib${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"
for preset in ohos-browser ohos-browser-webgl-shared-gpu; do
    shasum -a 256 patches/{ladybird,qt}/*.patch > "$output/$preset-patches.sha256"
    cmp "$output/patches.sha256" "$output/$preset-patches.sha256"
    mkdir "$output/$preset"
    export OH_LADYBIRD_CORE_BUILD="$output/$preset/native"
    export OH_LADYBIRD_PACKAGE_BUILD="$output/$preset/hap"
    bash scripts/build-browser.sh "$preset" 2>&1 | tee "$output/$preset/build.log"
    python3 scripts/verify-engine-thinlto.py "$OH_LADYBIRD_CORE_BUILD" "$OH_LADYBIRD_RELEASE_LTO_LINKER" > "$output/$preset/engine.json.tmp"
    mv "$output/$preset/engine.json.tmp" "$output/$preset/engine.json"
    entry="$OH_LADYBIRD_PACKAGE_BUILD/harmonyos-build/entry"
    python3 scripts/release-qt-proof.py package "$OH_LADYBIRD_RELEASE_QT_KIT" \
        "$entry/build/default/outputs/default/entry-default-signed.hap" "$entry" > "$output/$preset/qt-plugin.json.tmp"
    mv "$output/$preset/qt-plugin.json.tmp" "$output/$preset/qt-plugin.json"
done
shasum -a 256 patches/{ladybird,qt}/*.patch | cmp - "$output/patches.sha256"
