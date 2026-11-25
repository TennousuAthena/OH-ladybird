#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 4 ]]; then
    echo '用法: bash scripts/install-browser-preserving-settings.sh 无线目标 签名HAP 保活记录JSON 新证据目录' >&2
    exit 2
fi
device=$1
hap=$2
conditions=$3
output=$4
hdc_bin=${HDC:-$(command -v hdc || echo /Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc)}
bundle=moe.kiwi.ladybird
hdc_target() { "$hdc_bin" -t "$device" "$@"; }
mkdir "$output"
if [[ -n ${OH_LADYBIRD_SCROLL_CONDITIONS:-} ]]; then
    python3 "$(dirname "$0")/scroll_conditions.py" "$output/conditions-before-snapshot.txt"
else
hdc_target shell hidumper -s PowerManagerService -a -a > "$output/power.txt"
hdc_target shell hidumper -s BatteryService -a -i > "$output/battery.txt"
python3 - "$device" "$conditions" "$output" <<'PY'
import json, sys
from pathlib import Path
device, conditions, output = sys.argv[1:]
conditions = json.loads(Path(conditions).read_bytes())
last_off = conditions.get('lastScreenOff', conditions.get('lastOff'))
power = (Path(output) / 'power.txt').read_text()
battery = (Path(output) / 'battery.txt').read_text()
if not (conditions['device'] == device and conditions['keepAwakeVerified'] is True and conditions['idleForProject'] is True
        and 'Current State: AWAKE' in power and 'ScreenOffTime: Timeout=-1ms' in power
        and type(last_off) is int and 'Last Screen Off: ' + str(last_off) in [line.strip() for line in power.splitlines()]
        and 'pluggedType: 1' in [line.strip() for line in battery.splitlines()]):
    sys.exit('供电或保活条件已变化')
PY
fi
snapshot() {
    local dest=$1 name attempt
    mkdir "$dest"
    for name in browser-experimental.json browser-performance-options.json; do
        for attempt in {1..20}; do
            if hdc_target file recv -b "$bundle" "/data/storage/el2/base/files/$name" "$dest/$name.tmp" >> "$dest/transfer.log" && python3 -m json.tool "$dest/$name.tmp" > /dev/null 2>&1; then
                mv "$dest/$name.tmp" "$dest/$name"
                break
            fi
            rm -f "$dest/$name.tmp"
            sleep 1
        done
        python3 -m json.tool "$dest/$name" > /dev/null
    done
}
shasum -a 256 "$hap" > "$output/package.sha256"
snapshot "$output/before"
if [[ -n ${OH_LADYBIRD_SCROLL_CONDITIONS:-} ]]; then
    python3 "$(dirname "$0")/scroll_conditions.py" "$output/conditions-before-install.txt"
fi
hdc_target install -r "$hap" > "$output/install.log" 2>&1
grep -F 'install bundle successfully' "$output/install.log"
if [[ -n ${OH_LADYBIRD_SCROLL_CONDITIONS:-} ]]; then
    python3 "$(dirname "$0")/scroll_conditions.py" "$output/conditions-after-install.txt"
fi
snapshot "$output/after"
for name in browser-experimental.json browser-performance-options.json; do
    cmp "$output/before/$name" "$output/after/$name"
    shasum -a 256 "$output/before/$name" "$output/after/$name" >> "$output/settings.sha256"
done
