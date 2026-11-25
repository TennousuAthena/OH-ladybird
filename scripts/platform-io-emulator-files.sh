#!/bin/bash
set -eu
case "${1:-}" in normal|gpu) variant=$1;; *) exit 2;; esac
device=${2:-127.0.0.1:15285}
[[ $device =~ ^127[.]0[.]0[.]1:[0-9]+$ ]] || exit 2
sdk=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
hdc() { "$sdk/toolchains/hdc" -t "$device" "$@"; }
mkdir -p build/files-49-handoff
out=$(mktemp -d "build/files-49-handoff/$variant.XXXXXX")
printf '%s\n' "$out"
hdc shell 'param get const.product.model' >"$out/model"
hdc shell 'param get const.product.devicetype' >"$out/type"
[[ $(tr -d '\r\n' <"$out/model") == emulator && $(tr -d '\r\n' <"$out/type") == 2in1 ]] || exit 2
hdc shell 'uname -m' >"$out/arch"
case $(tr -d '\r\n' <"$out/arch") in aarch64|arm64) arch=aarch64;; x86_64) arch=x86_64;; *) exit 2;; esac
"$sdk/native/llvm/bin/$arch-unknown-linux-ohos-clang" --sysroot="$sdk/native/sysroot" scripts/platform-io-mkdir-probe.c -o "$out/probe"
nonce=$(uuidgen | tr -d '-')
remote=/data/local/tmp/lb49-$nonce
folder=/storage/Users/currentUser/Download/LB-${nonce:0:8}
hdc shell "mkdir '$remote' && echo LB_CREATED" >"$out/probe-dir.log"
grep -qx LB_CREATED "$out/probe-dir.log" || exit 2
cleanup() { hdc shell "rm -f '$remote/probe' && rmdir '$remote'" >"$out/probe-cleanup.log" 2>&1; }
trap cleanup EXIT
hdc file send "$out/probe" "$remote/probe" >"$out/probe-send.log"
hdc shell "chmod 700 '$remote/probe' && test -x '$remote/probe' && echo LB_EXEC" >"$out/chmod.log"
grep -qx LB_EXEC "$out/chmod.log" || exit 2
set +e
hdc shell "mkdir '$folder'; rc=\$?; echo LB_MKDIR_RC=\$rc; if [ \$rc -eq 0 ]; then rmdir '$folder'; fi" >"$out/mkdir.stdout" 2>"$out/mkdir.stderr"
echo "$?" >"$out/mkdir-hdc-status"
hdc shell "'$remote/probe' '$folder'" >"$out/errno.stdout" 2>"$out/errno.stderr"
echo "$?" >"$out/errno-hdc-status"
python3 scripts/check-platform-io-0049.py --device "$device" --isolated --timeout 420 --output "$out/files.json" 2>&1 | tee "$out/page.log"
status=${PIPESTATUS[0]}
set -e
echo "$status" >"$out/page-status"
token=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["run"])' "$out/files.json")
[[ $token =~ ^[0-9a-f]{24}$ ]] || exit 2
for suffix in '' ' (1)'; do
    name="ladybird-$token$suffix.txt"
    hdc file recv -b moe.kiwi.ladybird "/data/storage/el2/base/files/Downloads/$name" "$out/$name" >"$out/$name.recv" 2>&1 || continue
    if [[ -f "$out/$name" ]]; then shasum -a 256 "$out/$name" >>"$out/downloads.sha256"; fi
done
exit "$status"
