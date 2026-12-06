#!/usr/bin/env python3
"""Write l10n/zh-Hant.json from l10n/zh-Hans.json.

    pip install opencc      # once
    python3 scripts/l10n/make-zh-hant.py

Traditional Chinese follows the Simplified catalog: OpenCC's s2twp conversion (Taiwan characters and vocabulary), then
the browser words people in Taiwan and Hong Kong expect (分頁 for tabs, 網址列, 瀏覽記錄, 「」 quotes), then
l10n/zh-Hant.overrides.json for single texts. Edit zh-Hans.json or the overrides, never zh-Hant.json, and commit both
catalogs: building the browser does not need OpenCC.
"""
import json
import re
import sys
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from catalog_checks import problems  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# Applied in order to the converted text.
PHRASES = [
    ('網頁尾本', '網頁指令碼'),          # OpenCC splits 网页脚本 as 网 + 页脚 + 本
    ('新標籤頁', '新分頁'),
    ('標籤頁', '分頁'),
    ('位址列', '網址列'),
    ('地址欄', '網址列'),
    ('IP 地址', 'IP 位址'),
    ('連結地址', '連結網址'),
    ('圖片地址', '圖片網址'),
    ('音訊地址', '音訊網址'),
    ('影片地址', '影片網址'),
    ('網站地址', '網站網址'),
    ('瀏覽歷史記錄', '瀏覽記錄'),
    ('下載歷史記錄', '下載記錄'),
    ('歷史記錄', '瀏覽記錄'),
    ('會話', '工作階段'),
    (re.compile(r'(?<!處理)程序'), '處理程序'),
    (re.compile(r'應用(?!程式)'), '應用程式'),
    ('彈出視窗', '彈出式視窗'),
    ('崩潰', '當機'),
    ('全屏', '全螢幕'),
    ('工具欄', '工具列'),
    ('導航', '導覽'),
    ('證書', '憑證'),
    ('新建', '新增'),
    ('開發者工具', '開發人員工具'),
    ('許可權', '權限'),
    ('訪問過', '造訪過'),
    ('訪問', '存取'),
    ('子域名', '子網域'),
    ('域名', '網域'),
    ('站點', '網站'),
    ('列表', '清單'),
    ('重啟', '重新啟動'),
    ('條目', '項目'),
    ('匹配', '相符'),
    ('插件', '外掛程式'),
    ('擴展', '擴充功能'),
    ('平臺', '平台'),
    ('書籤欄', '書籤列'),
    ('選單欄', '選單列'),
    ('狀態欄', '狀態列'),
    ('自定義', '自訂'),
    ('反饋', '意見回饋'),
    ('高階', '進階'),
    ('拖動', '拖曳'),
    ('質量', '品質'),
    ('獲取', '取得'),
    ('“', '「'), ('”', '」'), ('‘', '『'), ('’', '』'),
]


def convert(converter, text):
    text = converter.convert(text)
    for old, new in PHRASES:
        text = old.sub(new, text) if isinstance(old, re.Pattern) else text.replace(old, new)
    return text


def main():
    simplified = json.loads((ROOT / 'l10n/zh-Hans.json').read_text())['strings']
    overrides_path = ROOT / 'l10n/zh-Hant.overrides.json'
    overrides = json.loads(overrides_path.read_text()) if overrides_path.exists() else {}
    unknown = sorted(set(overrides) - set(simplified))
    if unknown:
        sys.exit('overrides for texts zh-Hans.json does not have: %s' % ', '.join(map(repr, unknown)))
    converter = opencc.OpenCC('s2twp')
    strings = {key: overrides.get(key, convert(converter, value)) for key, value in simplified.items()}
    failures = ['%s: %r → %r' % (problem, key, value) for key, value in strings.items() for problem in problems(key, value)]
    if failures:
        sys.exit('\n'.join(failures))
    output = ROOT / 'l10n/zh-Hant.json'
    output.write_text(json.dumps({'language': 'zh-Hant', 'strings': strings}, ensure_ascii=False, indent=1) + '\n')
    print('%s: %d texts, %d overridden' % (output, len(strings), len(overrides)), file=sys.stderr)


if __name__ == '__main__':
    main()
