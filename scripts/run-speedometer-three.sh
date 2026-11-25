#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=build/speedometer-supervision11
mkdir -p "$work"
out=$(mktemp -d "$work/matrix.XXXXXX")
echo "本轮索引 $out"
measure() {
    local name=$1
    shift
    python3 scripts/profile-speedometer-qt.py "$@" > "$out/$name.out" 2> "$out/$name.log"
    local folder
    folder=$(head -1 "$out/$name.out")
    python3 scripts/report-speedometer-rounds.py "$folder" > "$out/$name.json"
    echo "$name $folder"
}
measure trace --sample
measure geometry --geometry
measure guesttrace --interpreter --sample --geometry
measure mach-final --interpreter --mach-send
measure candidate-trace --interpreter --gc-threads 2 --sample
for name in A1 B1 B2 A2 C1 D1 D2 C2 C3 D3 E1 F1 F2 E2 E3 F3 G1 H1 H2 G2 G3 H3 I1 J1 J2 I2 I3 J3; do
    args=()
    case "$name" in
        B*) args=(--candidate) ;;
        D*) args=(--style-threads 4) ;;
        F*) args=(--compile-threads 2) ;;
        G*|I*) args=(--interpreter) ;;
        H*) args=(--interpreter --style-threads 1) ;;
        J*) args=(--interpreter --gc-threads 2) ;;
    esac
    measure "$name" ${args[@]+"${args[@]}"}
done
