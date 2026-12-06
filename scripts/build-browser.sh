#!/usr/bin/env bash
set -euo pipefail

probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rust_toolchain="$(sed -n 's/^channel = "\(.*\)"$/\1/p' "$probe_root/rust-toolchain.toml")"
browser_preset="${1:-ohos-browser}"
consent_smoke=OFF
webgl_validation=OFF
webgl2_validation=OFF
bootstrap_args=()
if [[ "${2:-}" == --exercise-webgl-consent && "$browser_preset" == ohos-browser-webgl-shared-smoke && $# -eq 2 ]]; then
    consent_smoke=ON
elif [[ "${2:-}" == --validate-webgl1 && "$browser_preset" == ohos-browser-webgl-shared-smoke && $# -eq 2 ]]; then
    consent_smoke=ON
    webgl_validation=ON
elif [[ "${2:-}" == --validate-webgl2 && "$browser_preset" == ohos-browser-webgl-shared-smoke && $# -eq 2 ]]; then
    consent_smoke=ON
    webgl2_validation=ON
elif [[ "${2:-}" == --validate-webgl1-rendering && "$browser_preset" == ohos-browser-webgl-shared-smoke && $# -eq 2 ]]; then
    webgl_validation=ON
elif [[ "${2:-}" == --validate-webgl2-rendering && "$browser_preset" == ohos-browser-webgl-shared-smoke && $# -eq 2 ]]; then
    webgl2_validation=ON
elif [[ $# == 2 && $browser_preset == ohos-browser && $2 == --without-parser-0054 ]]; then
    : "${LADYBIRD_SOURCE_DIR:?0054 control needs its own source}" "${OH_LADYBIRD_CORE_BUILD:?0054 control needs its own native build}" "${OH_LADYBIRD_PACKAGE_BUILD:?0054 control needs its own package build}"
    [[ ! -e $OH_LADYBIRD_CORE_BUILD && ! -e $OH_LADYBIRD_PACKAGE_BUILD ]]
    bootstrap_args=(--without-parser-0054)
elif [[ $# -gt 1 ]]; then
    printf 'Diagnostics require ohos-browser-webgl-shared-smoke with --exercise-webgl-consent, --validate-webgl1 / --validate-webgl2, or --validate-webgl1-rendering / --validate-webgl2-rendering\n' >&2
    exit 2
fi
case "$browser_preset" in
    ohos-browser|ohos-browser-smoke|ohos-browser-webgl|ohos-browser-webgl-smoke|ohos-browser-webgl-shared|ohos-browser-webgl-shared-smoke|ohos-browser-webgl-shared-gpu) ;;
    *) printf 'Unsupported browser preset: %s\n' "$browser_preset" >&2; exit 2 ;;
esac
export OHOS_SDK_ROOT="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}"
export OH_LADYBIRD_MODERN_CLANG_ROOT="${OH_LADYBIRD_MODERN_CLANG_ROOT:-/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin}"
export OH_LADYBIRD_QT_HOST_PREFIX="${OH_LADYBIRD_QT_HOST_PREFIX:-$probe_root/.local/qt-host-6.12.0}"
export OH_LADYBIRD_QT_OHOS_PREFIX="${OH_LADYBIRD_QT_OHOS_PREFIX:-$probe_root/.local/qt-ohos-6.12.0}"
export CARGO_NET_OFFLINE=true
export CARGO_BUILD_JOBS=4

native_build="${OH_LADYBIRD_CORE_BUILD:-$probe_root/build/ohos-core-probe}"
package_build="${OH_LADYBIRD_PACKAGE_BUILD:-$probe_root/build/$browser_preset}"
# Keep the source patch checks and all feature switches explicit for fresh caches.
bash "$probe_root/scripts/bootstrap-ladybird-source.sh" ${bootstrap_args[@]+"${bootstrap_args[@]}"}
qt_kit=${OH_LADYBIRD_RELEASE_QT_KIT:-}
qt_package_args=()
if [[ -n $qt_kit ]]; then
    test "$OH_LADYBIRD_QT_HOST_PREFIX" = "$qt_kit/.local/qt-host-6.12.0"
    test "$OH_LADYBIRD_QT_OHOS_PREFIX" = "$qt_kit/.local/qt-ohos-6.12.0"
    python3 "$probe_root/scripts/release-qt-proof.py" verify "$qt_kit"
    qt_package_args+=("-DOH_LADYBIRD_JPEG_LIBRARY=$qt_kit/.local/clean-libs/libjpeg.so")
else
    bash "$probe_root/scripts/build-qt-ohos-platform.sh"
fi
python3 "$probe_root/scripts/bootstrap-web-dependencies.py" --only angle ffmpeg
# Device diagnostics ship only in smoke and the experimental GPU package unless overridden.
case "$browser_preset" in
    *-smoke|ohos-browser-webgl-shared-gpu) diagnostics_default=ON ;;
    *) diagnostics_default=OFF ;;
esac
diagnostics="${OH_LADYBIRD_DIAGNOSTICS:-$diagnostics_default}"
webgl_enabled=OFF
shared_compositor=OFF
page_gpu=OFF
skia_prefix="$probe_root/.local/skia-ohos-148"
if [[ "$browser_preset" == ohos-browser-webgl-shared-gpu ]]; then
    page_gpu=ON
    skia_prefix="$probe_root/.local/skia-ohos-148-gles"
    python3 "$probe_root/scripts/bootstrap-skia.py" --backend gles
fi
if [[ "$browser_preset" == ohos-browser-webgl* ]]; then
    python3 "$probe_root/scripts/bootstrap-angle.py"
    webgl_enabled=ON
fi
if [[ "$browser_preset" == ohos-browser-webgl-shared* ]]; then
    shared_compositor=ON
fi
# The native resource catalog is generated during configure. Refresh the
# original Qt copy target first so edited about-page assets and their signed
# catalog describe the same bytes in both normal and isolated processes.
pdfjs_dir="$(python3 "$probe_root/scripts/bootstrap-pdfjs.py" "${LADYBIRD_SOURCE_DIR:-$probe_root/.local/src/ladybird}")"
engine_profile=(-DCMAKE_BUILD_TYPE=RelWithDebInfo)
if [[ -n ${OH_LADYBIRD_RELEASE_LTO_LINKER:-} ]]; then
    engine_profile=(-DCMAKE_BUILD_TYPE=Release "-DCMAKE_PROJECT_INCLUDE=$probe_root/cmake/ohos-release-thinlto.cmake"
        -DOH_LADYBIRD_RELEASE_THINLTO=ON "-DOH_LADYBIRD_LTO_LINKER=$OH_LADYBIRD_RELEASE_LTO_LINKER")
fi
cmake -S "$probe_root/probes/core" -B "$native_build" -G Ninja \
    -DPDFJS_DIR="$pdfjs_dir" \
    -DLADYBIRD_SOURCE_DIR="${LADYBIRD_SOURCE_DIR:-$probe_root/.local/src/ladybird}" \
    -DCMAKE_TOOLCHAIN_FILE="$probe_root/cmake/ohos-arm64.cmake" \
    "${engine_profile[@]}" \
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
    -DOH_LADYBIRD_ENABLE_RESOURCE_PROBE=OFF \
    -DOH_LADYBIRD_ENABLE_QT_FRONTEND=ON \
    -DOHOS_QT_PREFIX="$OH_LADYBIRD_QT_OHOS_PREFIX" \
    -DQT_HOST_PATH="$OH_LADYBIRD_QT_HOST_PREFIX" \
    -DOH_LADYBIRD_ENABLE_DIAGNOSTICS="$diagnostics" \
    -DOH_LADYBIRD_ENABLE_PAGE_GPU="$page_gpu" \
    -DOHOS_SKIA_PREFIX="$skia_prefix" \
    -DOH_LADYBIRD_ENABLE_WEBGL="$webgl_enabled" \
    -DOH_LADYBIRD_WEBGL_COMPOSITOR_SHARED_SANDBOX="$shared_compositor"
cmake --build "$native_build" --target ladybird_build_resource_files --parallel 4
cmake -S "$probe_root/probes/core" -B "$native_build" -DOH_LADYBIRD_ENABLE_RESOURCE_PROBE=ON
cmake --build "$native_build" --parallel 4

export HVIGOR_USER_HOME="$probe_root/.local/hvigor"
export npm_config_cache="$probe_root/.local/npm"
export NODE_HOME="${NODE_HOME:-/Applications/DevEco-Studio.app/Contents/tools/node}"
export JAVA_HOME="${JAVA_HOME:-/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home}"
export DEVECO_SDK_HOME="${DEVECO_SDK_HOME:-/Applications/DevEco-Studio.app/Contents/sdk}"
export QT_HARMONYOS_HVIGOR="${QT_HARMONYOS_HVIGOR:-/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw}"
cd "$probe_root"
toolchain_mode=Debug
rust_profile=debug
case "$browser_preset" in
    ohos-browser|ohos-browser-webgl-shared-gpu) toolchain_mode=Release; rust_profile=release ;;
esac
toolchain_build="$package_build/toolchain-probe"
bash "$probe_root/scripts/build-toolchain-probe.sh" "$toolchain_build" "$toolchain_mode"
cmake --preset "$browser_preset" -B "$package_build" -DOH_LADYBIRD_CORE_BUILD="$native_build" \
    ${qt_package_args[@]+"${qt_package_args[@]}"} \
    -DOH_LADYBIRD_TOOLCHAIN_BUILD="$toolchain_build" -DOH_LADYBIRD_TOOLCHAIN_RUST_PROFILE="$rust_profile" \
    -DOH_LADYBIRD_ENABLE_PAGE_GPU="$page_gpu" -DOHOS_SKIA_PREFIX="$skia_prefix" \
    -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26 \
    -DOH_LADYBIRD_ENABLE_WEBGL_CONSENT_SMOKE="$consent_smoke" \
    -DOH_LADYBIRD_ENABLE_WEBGL_VALIDATION="$webgl_validation" \
    -DOH_LADYBIRD_ENABLE_WEBGL2_VALIDATION="$webgl2_validation" \
    -DOH_LADYBIRD_PASTEBOARD_PERMISSION="${OH_LADYBIRD_PASTEBOARD_PERMISSION:-AUTO}" \
    -DOH_LADYBIRD_JIT_SIGNING_PROFILE:FILEPATH="${OH_LADYBIRD_JIT_SIGNING_PROFILE:-}"
cmake --build "$package_build" --target qt_widgets_probe_make_hap --parallel 4
hap="$package_build/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap"
case "$browser_preset" in
    ohos-browser|ohos-browser-webgl-shared-gpu)
        evidence=$(mktemp -d "$package_build/release-evidence.XXXXXX")
        bash "$probe_root/scripts/verify-browser-release.sh" "$hap" "$native_build" "$evidence/package"
        ffmpeg_prefix=$(sed -n 's/^OHOS_FFMPEG_PREFIX:PATH=//p' "$package_build/CMakeCache.txt")
        python3 "$probe_root/scripts/check-browser-platform-package.py" "$hap" \
            --qt "$OH_LADYBIRD_QT_OHOS_PREFIX" --ffmpeg "$ffmpeg_prefix" > "$evidence/platform.json"
        python3 "$probe_root/scripts/verify-release-thinlto.py" --final-release "$hap" "$native_build" \
            "$package_build/libqt_widgets_probe.so" "$evidence/symbols" \
            --llvm-bin "$OHOS_SDK_ROOT/native/llvm/bin" > "$evidence/symbols.json.tmp"
        mv "$evidence/symbols.json.tmp" "$evidence/symbols.json"
        printf 'Verified release evidence: %s\n' "$evidence"
        ;;
esac
printf 'Original Qt browser HAP: %s\n' "$hap"
