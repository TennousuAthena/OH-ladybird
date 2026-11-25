#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
reference=${1:?请指定已有上游 Build/release 目录}
run=${2:?请指定新输出目录}
mkdir -p "$(dirname "$run")"
mkdir "$run"
run=$(cd "$run" && pwd -P)
reference=$(cd "$reference" && pwd -P)
frozen=d8ecca1344ade9afc29c14992333cc32b5cabc9d
git clone --quiet --no-checkout --local "$root/.local/src/ladybird-d8ecca134" "$run/src"
git -C "$run/src" checkout --quiet --detach "$frozen"
test -z "$(git -C "$run/src" status --porcelain)"
mkdir -p "$run/cache"
cp -cR "$reference/../caches/HSTSPreload" "$run/cache/"
cp -cR "$reference/vcpkg_installed" "$run/deps"
toolchain="$reference/../vcpkg-release/scripts/buildsystems/vcpkg.cmake"
export VCPKG_ROOT="$reference/../vcpkg-release"
cd "$run/src"
export CARGO_BUILD_JOBS=4
cmake -G Ninja -S . -B "$run/native" -DCMAKE_BUILD_TYPE=Release -DLADYBIRD_VCPKG_TYPE=release \
    -DCMAKE_TOOLCHAIN_FILE="$toolchain" -DVCPKG_MANIFEST_INSTALL=OFF -DVCPKG_INSTALLED_DIR="$run/deps" \
    -DVCPKG_TARGET_TRIPLET=arm64-osx-dynamic -DVCPKG_HOST_TRIPLET=arm64-osx-dynamic \
    -DLADYBIRD_CACHE_DIR="$run/cache" \
    -DENABLE_JS_JIT=ON -DENABLE_ADDRESS_SANITIZER=OFF -DENABLE_MEMORY_SANITIZER=OFF \
    -DENABLE_THREAD_SANITIZER=OFF -DENABLE_UNDEFINED_SANITIZER=OFF -DBUILD_TESTING=OFF \
    2>&1 | tee "$run/configure.log"
cmake --build "$run/native" --target sign_ladybird_bundle --parallel 8 > "$run/build.log" 2>&1
