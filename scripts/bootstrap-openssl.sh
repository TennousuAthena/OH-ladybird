#!/usr/bin/env bash
set -euo pipefail
probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
openssl_source="$probe_root/.local/src/openssl-3.6.5"
openssl_revision=c8bd5a57108599ac650bbae77fcabe3109dab2e8
sdk_root="${OHOS_SDK_ROOT:?Set OHOS_SDK_ROOT}"
sdk_clang="$sdk_root/native/llvm/bin"
if [[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["apiVersion"])' "$sdk_root/native/oh-uni-package.json")" != 26 ]]; then
    printf 'This OpenSSL baseline requires OHOS SDK API 26.\n' >&2
    exit 2
fi
mkdir -p "$probe_root/.local/src" "$probe_root/build/stage1" "$probe_root/.local/build/openssl-ohos-3.6.5"
if [[ ! -d "$openssl_source/.git" ]]; then
    git clone --depth 1 --branch openssl-3.6.5 https://github.com/openssl/openssl.git "$openssl_source"
fi
if [[ "$(git -C "$openssl_source" rev-parse HEAD)" != "$openssl_revision" ]]; then
    printf 'Unexpected OpenSSL revision; source preserved.\n' >&2
    exit 2
fi
for patch in "$probe_root"/patches/openssl/*.patch; do
    if git -C "$openssl_source" apply --reverse --check "$patch" 2>/dev/null; then
        continue
    fi
    git -C "$openssl_source" apply --check "$patch"
    git -C "$openssl_source" apply "$patch"
done
cd "$probe_root/.local/build/openssl-ohos-3.6.5"
CC="$sdk_clang/clang" CXX="$sdk_clang/clang++" AR="$sdk_clang/llvm-ar" RANLIB="$sdk_clang/llvm-ranlib" \
    CPPFLAGS="" \
    CFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot -fPIC" \
    CXXFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot -fPIC" \
    LDFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot" \
    perl "$openssl_source/Configure" ohos-aarch64 shared no-tests no-apps no-docs no-module no-engine no-afalgeng \
        --prefix="$probe_root/.local/openssl-ohos-3.6.5" --libdir=lib \
        --openssldir=/data/storage/el2/base/files/openssl \
        > "$probe_root/build/stage1/openssl-configure.log" 2>&1
make -j4 > "$probe_root/build/stage1/openssl-build.log" 2>&1
# Development installation copies libraries/headers/pkg-config to the local
# prefix, without creating the target device's runtime configuration directory.
make install_dev > "$probe_root/build/stage1/openssl-install.log" 2>&1
printf 'Built OpenSSL 3.6.5 for OHOS in %s\n' "$probe_root/.local/openssl-ohos-3.6.5"
