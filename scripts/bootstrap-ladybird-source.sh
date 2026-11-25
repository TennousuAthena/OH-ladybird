#!/usr/bin/env bash
set -euo pipefail
probe_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ladybird_source="${LADYBIRD_SOURCE_DIR:-$probe_root/.local/src/ladybird}"
ladybird_revision="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["ladybirdRevision"])' "$probe_root/probes/core/dependencies.json")"
mkdir -p "$(dirname "$ladybird_source")"
if [[ ! -d "$ladybird_source/.git" ]]; then
    git clone --no-checkout --depth 1 --filter=blob:none --single-branch \
        https://github.com/LadybirdBrowser/ladybird.git "$ladybird_source"
    git -C "$ladybird_source" fetch --depth 1 origin "$ladybird_revision"
    git -C "$ladybird_source" checkout --detach "$ladybird_revision"
fi
if [[ "$(git -C "$ladybird_source" rev-parse HEAD)" != "$ladybird_revision" ]]; then
    printf 'Unexpected Ladybird source revision; expected %s\n' "$ladybird_revision" >&2
    exit 2
fi
patch_dir="$probe_root/patches/ladybird"
if [[ $# -gt 0 ]]; then
    [[ $# == 1 && $1 == --without-parser-0054 && -n ${LADYBIRD_SOURCE_DIR:-} ]]
    patch_dir=$(mktemp -d)
    trap 'rm -rf "$patch_dir"' EXIT
    cp "$probe_root"/patches/ladybird/*.patch "$patch_dir/"
    rm "$patch_dir/0054-ohos-parser-zone-reservation.patch"
fi
python3 "$probe_root/scripts/apply-recorded-source-patches.py" \
    --source "$ladybird_source" --revision "$ladybird_revision" \
    --patch-dir "$patch_dir"
printf 'Ladybird source: %s\nRevision: %s\n' "$ladybird_source" "$ladybird_revision"
