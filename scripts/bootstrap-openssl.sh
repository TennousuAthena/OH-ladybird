#!/usr/bin/env bash
set -euo pipefail
probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
openssl_source="$probe_root/.local/src/openssl"
openssl_revision=aae016bfd52fcad2bc9657c2c782cfdf73b1ed5f
sdk_root="${OHOS_SDK_ROOT:?Set OHOS_SDK_ROOT}"
sdk_clang="$sdk_root/native/llvm/bin"
if [[ "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["apiVersion"])' "$sdk_root/native/oh-uni-package.json")" != 26 ]]; then
    printf 'This OpenSSL baseline requires OHOS SDK API 26.\n' >&2
    exit 2
fi
mkdir -p "$probe_root/.local/src" "$probe_root/build/stage1" "$probe_root/.local/build/openssl-ohos"
if [[ ! -d "$openssl_source/.git" ]]; then
    git clone --depth 1 --branch openssl-3.6.3 https://github.com/openssl/openssl.git "$openssl_source"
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
cd "$probe_root/.local/build/openssl-ohos"
CC="$sdk_clang/clang" CXX="$sdk_clang/clang++" AR="$sdk_clang/llvm-ar" RANLIB="$sdk_clang/llvm-ranlib" \
    CPPFLAGS="" \
    CFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot -fPIC" \
    CXXFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot -fPIC" \
    LDFLAGS="--target=aarch64-linux-ohos26.0.0 --sysroot=$sdk_root/native/sysroot" \
    perl "$openssl_source/Configure" ohos-aarch64 shared no-tests no-apps no-docs no-module no-engine no-afalgeng \
        --prefix="$probe_root/.local/openssl-ohos-3.6.3" --libdir=lib \
        --openssldir=/data/storage/el2/base/files/openssl \
        > "$probe_root/build/stage1/openssl-configure.log" 2>&1
make -j4 > "$probe_root/build/stage1/openssl-build.log" 2>&1
# Development installation copies libraries/headers/pkg-config to the local
# prefix, without creating the target device's runtime configuration directory.
make install_dev > "$probe_root/build/stage1/openssl-install.log" 2>&1
printf 'Built OpenSSL 3.6.3 for OHOS in %s\n' "$probe_root/.local/openssl-ohos-3.6.3"
