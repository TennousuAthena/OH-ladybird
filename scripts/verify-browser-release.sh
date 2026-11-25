#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 ]]; then
    echo '用法: bash scripts/verify-browser-release.sh 签名HAP 原生构建目录 新证据目录' >&2
    exit 2
fi
hap=$1
native=$2
evidence=$3
scripts=$(cd "$(dirname "$0")" && pwd)
sdk=${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}
java_home=${JAVA_HOME:-/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home}
mkdir "$evidence"
shasum -a 256 "$hap" > "$evidence/package.sha256"
python3 "$scripts/generate-resource-catalog.py" --root "$native/share/Lagom" --header "$evidence/ResourceExpected.inc" --manifest "$evidence/resource-catalog.json"
cmp "$native/ResourceExpected.inc" "$evidence/ResourceExpected.inc"
python3 "$scripts/check-native-libs.py" --hap "$hap" --output "$evidence/native-libraries.json"
python3 "$scripts/check-packaged-resources.py" --hap "$hap" --catalog "$evidence/resource-catalog.json" --output "$evidence/packaged-resources.json"
unzip -Z1 "$hap" > "$evidence/entries.txt"
for pdf_file in web/viewer.html build/pdf.worker.mjs; do
    grep -Fx "resources/resfile/Lagom/ladybird/pdfjs/$pdf_file" "$evidence/entries.txt"
done
grep -F '/pdfjs-ladybird-transport.mjs' "$evidence/entries.txt"
if grep -Eq '/liblagom-js.so($|\.)' "$evidence/entries.txt"; then
    echo '浏览器携带了重复的 JS 运行时' >&2
    exit 1
fi
"$java_home/bin/java" -jar "$sdk/toolchains/lib/hap-sign-tool.jar" verify-app -inFile "$hap" -outCertChain "$evidence/chain.cer" -outProfile "$evidence/profile.p7b" > "$evidence/signature.log" 2>&1
grep -F 'verify-app success' "$evidence/signature.log"
node "$scripts/verify-jit-signing.cjs" package "$evidence/profile.p7b" "$hap" > "$evidence/jit-signing.json"
