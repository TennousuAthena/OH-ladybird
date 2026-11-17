#!/usr/bin/env bash
set -euo pipefail
probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
icu_source="$probe_root/.local/src/icu"
icu_revision=21d1eb0f306e1141c10931e914dfc038c06121da
sdk_root="${OHOS_SDK_ROOT:?Set OHOS_SDK_ROOT to the SDK containing native/}"
sdk_clang="$sdk_root/native/llvm/bin"
if [[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["apiVersion"])' "$sdk_root/native/oh-uni-package.json")" != 26 ]]; then
    printf 'This ICU baseline requires OHOS SDK API 26.\n' >&2
    exit 2
fi
icu_host="$probe_root/.local/build/icu-host"
icu_target="$probe_root/.local/build/icu-ohos"
mkdir -p "$probe_root/.local/src" "$probe_root/build/stage1" "$icu_host" "$icu_target"
if [[ ! -d "$icu_source/.git" ]]; then
    git clone --no-checkout --depth 1 --filter=blob:none --branch release-78.3 \
        https://github.com/unicode-org/icu.git "$icu_source"
    git -C "$icu_source" checkout --detach "$icu_revision"
fi
if [[ "$(git -C "$icu_source" rev-parse HEAD)" != "$icu_revision" ]]; then
    printf 'Unexpected ICU revision; preserve and inspect %s\n' "$icu_source" >&2
    exit 2
fi
for patch in "$probe_root"/patches/icu/*.patch; do
    if git -C "$icu_source" apply --reverse --check "$patch" 2>/dev/null; then
        continue
    fi
    git -C "$icu_source" apply --check "$patch"
    git -C "$icu_source" apply "$patch"
done
(
    cd "$icu_host"
    "$icu_source/icu4c/source/configure" --prefix="$probe_root/.local/icu-host-78.3" \
        --enable-static --disable-shared --disable-tests --disable-samples --disable-extras \
        > "$probe_root/build/stage1/icu-host-configure.log" 2>&1
    make -j4 > "$probe_root/build/stage1/icu-host-build.log" 2>&1
)
(
    cd "$icu_target"
    target_flags="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot"
    CC="$sdk_clang/clang" CXX="$sdk_clang/clang++" AR="$sdk_clang/llvm-ar" RANLIB="$sdk_clang/llvm-ranlib" \
        CFLAGS="$target_flags -fPIC -O2" CXXFLAGS="$target_flags -fPIC -O2" LDFLAGS="$target_flags" \
        "$icu_source/icu4c/source/configure" --host=aarch64-linux-ohos \
        --prefix="$probe_root/.local/icu-ohos-78.3" --with-cross-build="$icu_host" \
        --enable-shared --disable-static --disable-tests --disable-samples --disable-extras \
        --disable-tools --disable-rpath --with-data-packaging=library \
        > "$probe_root/build/stage1/icu-ohos-configure.log" 2>&1
    make -j4 > "$probe_root/build/stage1/icu-ohos-build.log" 2>&1
    make install > "$probe_root/build/stage1/icu-ohos-install.log" 2>&1
)
printf 'ICU 78.3 OHOS prefix: %s\n' "$probe_root/.local/icu-ohos-78.3"
