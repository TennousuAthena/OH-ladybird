#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 8 || $# -gt 9 ]]; then
    echo '用法：bash scripts/run-frozen-device-regression.sh 无线目标 保活JSON 普通HAP GPU包 上游源码 OCR程序 新证据目录 本机空闲端口 [normal|gpu|both]' >&2
    exit 2
fi
device=$1
conditions=$2
normal=$3
gpu=$4
source_root=$5
ocr=$6
output=$7
port=$8
case ${9:-both} in
    both) editions=(normal gpu);;
    normal|gpu) editions=("$9");;
    *) exit 2;;
esac
mkdir "$output"
mkdir "$output/pages"
cp probes/browser/{ime-acceptance.html,submit-acceptance.js} "$output/pages/"
python3 scripts/serve-browser-acceptance.py --directory "$output/pages" --port "$port" --results-dir "$output/results" >"$output/http.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true; wait "$server" 2>/dev/null || true' EXIT
for attempt in {1..30}; do
    if ! kill -0 "$server" 2>/dev/null; then exit 1; fi
    if curl --silent --fail "http://127.0.0.1:$port/ime-acceptance.html" | cmp -s - "$output/pages/ime-acceptance.html"; then break; fi
    sleep 0.2
done
kill -0 "$server"
curl --silent --fail "http://127.0.0.1:$port/ime-acceptance.html" | cmp - "$output/pages/ime-acceptance.html"
for edition in "${editions[@]}"; do
    hap=$normal
    pages_args=()
    webgl=off
    if [[ $edition == gpu ]]; then
        hap=$gpu
        pages_args+=(--expect-webgl)
        webgl=on
    fi
    bash scripts/install-browser-preserving-settings.sh "$device" "$hap" "$conditions" "$output/$edition-install"
    common=(--device "$device" --conditions "$conditions" --hap "$hap")
    python3 scripts/collect-browser-startup.py "${common[@]}" --expected-title 'Welcome - Ladybird' --service-model site-isolated --runs 10 --output-dir "$output/$edition-startup"
    python3 scripts/collect-upstream-device-pages.py "${common[@]}" --source "$source_root" --ocr "$ocr" --output-dir "$output/$edition-pages" ${pages_args[@]+"${pages_args[@]}"}
    python3 scripts/collect-browser-https.py "${common[@]}" --ocr "$ocr" --output-dir "$output/$edition-https"
    python3 scripts/collect-chinese-input.py --device "$device" --port "$port" --results "$output/results" --ocr "$ocr" --output-dir "$output/$edition-ime"
    python3 scripts/collect-touch-gestures.py --device "$device" --output-dir "$output/$edition-touch"
    python3 scripts/run-render-pixels.py "${common[@]}" --webgl "$webgl" --output-dir "$output/$edition-pixels"
    python3 scripts/collect-navigation-tabs.py --device "$device" --ocr "$ocr" --new-tab --output-dir "$output/$edition-tabs"
done
