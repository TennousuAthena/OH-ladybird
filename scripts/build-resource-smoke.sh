#!/usr/bin/env bash
set -euo pipefail

probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rust_toolchain="$(sed -n 's/^channel = "\(.*\)"$/\1/p' "$probe_root/rust-toolchain.toml")"
export OHOS_SDK_ROOT="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}"
export OH_LADYBIRD_MODERN_CLANG_ROOT="${OH_LADYBIRD_MODERN_CLANG_ROOT:-/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin}"
export OH_LADYBIRD_QT_HOST_PREFIX="${OH_LADYBIRD_QT_HOST_PREFIX:-$probe_root/.local/qt-host-6.12.0}"
export OH_LADYBIRD_QT_OHOS_PREFIX="${OH_LADYBIRD_QT_OHOS_PREFIX:-$probe_root/.local/qt-ohos-6.12.0}"
export CARGO_NET_OFFLINE=true
export CARGO_BUILD_JOBS=4

# Prerequisite: the pinned dependencies and completed original Qt resource-copy target.
# A fresh native cache first runs build-service-smoke.sh to build that target.
if [[ ! -d "$probe_root/build/ohos-core-probe/share/Lagom" ]]; then
    bash "$probe_root/scripts/build-service-smoke.sh"
fi
# Keep the source patch checks and all feature switches explicit for fresh caches.
bash "$probe_root/scripts/bootstrap-ladybird-source.sh"
python3 "$probe_root/scripts/bootstrap-web-dependencies.py" --only angle
cmake -S "$probe_root/probes/core" -B "$probe_root/build/ohos-core-probe" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$probe_root/cmake/ohos-arm64.cmake" \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DBUILD_TESTING=OFF \
    -DOH_LADYBIRD_NATIVE_API=26 \
    -DOH_LADYBIRD_RUST_TOOLCHAIN="$rust_toolchain" \
    -DOH_LADYBIRD_MODERN_CLANG_ROOT="$OH_LADYBIRD_MODERN_CLANG_ROOT" \
    -DOH_LADYBIRD_ENABLE_IPC_PROBE=ON \
    -DOH_LADYBIRD_ENABLE_ENGINE_FOUNDATION=ON \
    -DOH_LADYBIRD_ENABLE_JS_ENGINE=ON \
    -DOH_LADYBIRD_ENABLE_GFX=ON \
    -DOH_LADYBIRD_ENABLE_IMAGE_DECODERS=ON \
    -DOH_LADYBIRD_ENABLE_CHILD_PROCESS=ON \
    -DOH_LADYBIRD_ENABLE_WEB_FOUNDATION=ON \
    -DOH_LADYBIRD_ENABLE_WEB_ENGINE=ON \
    -DOH_LADYBIRD_ENABLE_BROWSER_FOUNDATION=ON \
    -DOH_LADYBIRD_ENABLE_BROWSER_SERVICES=ON \
    -DOH_LADYBIRD_ENABLE_RESOURCE_PROBE=ON \
    -DOH_LADYBIRD_ENABLE_QT_FRONTEND=ON
cmake --build "$probe_root/build/ohos-core-probe" --parallel 4

export HVIGOR_USER_HOME="$probe_root/.local/hvigor"
export npm_config_cache="$probe_root/.local/npm"
export NODE_HOME="${NODE_HOME:-/Applications/DevEco-Studio.app/Contents/tools/node}"
export JAVA_HOME="${JAVA_HOME:-/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home}"
export DEVECO_SDK_HOME="${DEVECO_SDK_HOME:-/Applications/DevEco-Studio.app/Contents/sdk}"
export QT_HARMONYOS_HVIGOR="${QT_HARMONYOS_HVIGOR:-/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw}"
cd "$probe_root"
bash "$probe_root/scripts/build-toolchain-probe.sh"
cmake --preset ohos-resource-smoke \
    -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-resource-smoke
printf 'Native resource smoke HAP: %s\n' "$probe_root/build/ohos-resource-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap"
