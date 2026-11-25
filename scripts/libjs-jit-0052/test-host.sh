#!/bin/sh
set -eu
source_dir=$(cd "${1:?supply a Ladybird source tree with 0052 applied}" && pwd)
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

rustc --edition=2024 --crate-name=jit_options --crate-type=rlib --cfg 'target_env="ohos"' \
    -Aexplicit_builtin_cfgs_in_flags "$source_dir/Libraries/LibJS/Rust/src/jit_options.rs" -o "$scratch/libjit_options.rlib"
rustc --edition=2024 --extern "jit_options=$scratch/libjit_options.rlib" -o "$scratch/check-vm" - <<'RUST'
fn main() {
    let options = jit_options::Options::from_environment();
    assert!(!options.enabled && !options.collects_feedback());
}
RUST
for setting in off on invalid; do
    LIBJS_JIT="$setting" "$scratch/check-vm"
done
echo 'PASS: crate features, WebContent policy and LibJS VM options'
