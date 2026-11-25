#!/usr/bin/env bash
# The HAP presets inherit ohos-toolchain-smoke, so packaging needs the C++/Rust
# toolchain probe libraries. Build them if missing; a no-op when up to date.
set -euo pipefail

probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export OHOS_SDK_ROOT="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}"
build_dir="${1:-$probe_root/build/ohos-toolchain-probe}"
cmake -S "$probe_root/probes/toolchain" -B "$build_dir" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$probe_root/cmake/ohos-arm64.cmake" \
    -DOH_LADYBIRD_SOURCE="${LADYBIRD_SOURCE_DIR:-$probe_root/.local/src/ladybird}" \
    -DCMAKE_BUILD_TYPE="${2:-Debug}" -DOH_LADYBIRD_NATIVE_API=26
CARGO_NET_OFFLINE=true cmake --build "$build_dir"
