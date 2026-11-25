#!/usr/bin/env bash
set -euo pipefail
umask 077
root=$(cd "$(dirname "$0")/.." && pwd -P)
if [[ $# != 2 ]]; then
    echo '用法：bash scripts/bootstrap-release-qt.sh 全新目录 项目提交' >&2
    exit 2
fi
revision=$(git -C "$root" rev-parse --verify "$2^{commit}")
mkdir "$1"
kit=$(cd "$1" && pwd -P)
git -C "$root" archive "$revision" patches/qt scripts/bootstrap-qt.sh scripts/bootstrap-qt-source.py \
    scripts/apply-recorded-source-patches.py scripts/remove-elf-rpath.py | tar -x -C "$kit"
printf '%s\n' "$revision" > "$kit/project-commit.txt"
cd "$kit"
shasum -a 256 patches/qt/*.patch > qt-patches.sha256
(cd "$root" && shasum -a 256 patches/qt/*.patch) | cmp - qt-patches.sha256
seed="$root/.local/src/qtbase"
base=$(sed -n 's/^qt_revision="\([0-9a-f]*\)"$/\1/p' scripts/bootstrap-qt.sh)
if git -C "$seed" cat-file -e "$base^{commit}" 2>/dev/null; then
    mkdir -p .local/src/qtbase
    git -C .local/src/qtbase init -q
    git -C .local/src/qtbase fetch -q --no-tags --depth=1 "$seed" "$base"
    git -C .local/src/qtbase checkout -q --detach FETCH_HEAD
fi
archive=ohos-additional-packages-20260415.zip
if [[ -f "$root/.local/downloads/$archive" ]]; then
    mkdir -p .local/downloads
    cp "$root/.local/downloads/$archive" .local/downloads/
fi
bash scripts/bootstrap-qt.sh 2>&1 | tee bootstrap.log
python3 "$root/scripts/release-qt-proof.py" record "$kit"
