#!/bin/sh
set -eu
source_dir=$(cd "${1:?supply a Ladybird source tree with 0052 and 0056 applied}" && pwd)
tests=$(cd "$(dirname "$0")" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

for setting in OFF ON; do
    cmake -DSOURCE="$source_dir" -DCMAKE_SYSTEM_NAME=OHOS -DENABLE_JS_JIT="$setting" \
        '-DEXPECTED=allocator;jit' -P "$tests/test-features.cmake"
done
cmake -DSOURCE="$source_dir" -DCMAKE_SYSTEM_NAME=Linux -DENABLE_JS_JIT=OFF \
    -DEXPECTED=allocator -P "$tests/test-features.cmake"
"${CXX:-c++}" -std=c++17 -Wall -Wextra -Werror "$tests/test-probe.cpp" -o "$scratch/test-probe"
"$scratch/test-probe"

cat > "$scratch/Cargo.toml" <<EOF
[package]
name = "ohos-installer-test"
version = "0.1.0"
edition = "2024"
[[bin]]
name = "check"
path = "main.rs"
[dependencies]
libc = "0.2"
libjs_jit = { path = "$source_dir/Libraries/LibJS/JIT/Rust" }
EOF
cp "$tests/test-installer.rs" "$scratch/main.rs"
cp "$source_dir/Libraries/LibJS/Rust/src/jit/ohos_executable_memory.rs" "$scratch/allocator.rs"
cp "$source_dir/Libraries/LibJS/Rust/src/jit_options.rs" "$scratch/options.rs"
(cd "$source_dir" && cargo rustc --offline --manifest-path "$scratch/Cargo.toml" -- --cfg 'target_env="ohos"' -Aexplicit_builtin_cfgs_in_flags)
for setting in off on invalid; do
    LIBJS_JIT="$setting" "$scratch/target/debug/check" disabled
done
for scenario in denied mmap protect rollback success; do
    LIBJS_JIT=on "$scratch/target/debug/check" "$scenario"
done
echo 'PASS: crate features, WebContent policy and LibJS VM options'
