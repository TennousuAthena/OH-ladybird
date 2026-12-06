#!/usr/bin/env python3
"""Check the catalogs in l10n/ before they are installed.

    python3 scripts/l10n/catalog_checks.py [l10n/zh-Hans.json ...]

A translation must keep the placeholders of its English text, or the interface breaks: AK format strings ({} and {N},
passed to String::vformatted at run time) abort the browser when a translation has a stray brace or a field the call
does not have; Qt's %1 texts and the browser pages' %name% texts lose their values. The keys must be the exact English
text of the source, so they are left as they are.
"""
import json
import re
import sys
from pathlib import Path

AK_FIELD = re.compile(r'\{(\d*)(:[^{}]*)?\}')


def ak_fields(text):
    """The replacement fields of an AK format string, as a list of indices (None for {}), or None if it does not
    parse the way AK::FormatParser does: braces only as {}, {N}, {:spec}, {{ and }}."""
    fields, i = [], 0
    while i < len(text):
        if text.startswith('{{', i) or text.startswith('}}', i):
            i += 2
            continue
        if text[i] == '}':
            return None
        if text[i] == '{':
            m = AK_FIELD.match(text, i)
            if not m:
                return None
            fields.append(int(m.group(1)) if m.group(1) else None)
            i = m.end()
            continue
        i += 1
    return fields


def is_ak_format(text):
    return bool(AK_FIELD.search(text)) and ak_fields(text) is not None


def problems(key, value):
    """What is wrong with `value` as the translation of `key`, as a list of messages."""
    found = []
    if not isinstance(value, str):
        return ['translation is not a string']
    if is_ak_format(key):
        english, translated = ak_fields(key), ak_fields(value)
        count = len(english)
        if translated is None:
            found.append('braces that AK cannot parse')
        elif any(index is None for index in translated) and any(index is not None for index in translated):
            found.append('mixes {} and {N}')
        elif all(index is None for index in translated):
            if len(translated) != count:
                found.append('%d fields instead of %d' % (len(translated), count))
        elif sorted(translated) != list(range(count)):
            found.append('fields %s instead of each of 0..%d once' % (translated, count - 1))
    for pattern, name in ((r'%\d', 'Qt'), (r'%[a-z_]+%', 'page'), (r'%[sd]', 'printf')):
        english, translated = sorted(re.findall(pattern, key)), sorted(re.findall(pattern, value))
        if english != translated:
            found.append('%s placeholders %s instead of %s' % (name, translated, english))
    if '\0' in value:
        found.append('NUL character')
    return found


def check(path):
    catalog = json.loads(Path(path).read_text())
    failures = []
    if not isinstance(catalog.get('language'), str) or not isinstance(catalog.get('strings'), dict):
        return ['%s: needs "language" and a "strings" object' % path]
    for key, value in catalog['strings'].items():
        for problem in problems(key, value):
            failures.append('%s: %s: %s → %s' % (path, problem, json.dumps(key, ensure_ascii=False), json.dumps(value, ensure_ascii=False)))
    return failures


def main():
    paths = sys.argv[1:] or sorted(str(p) for p in (Path(__file__).resolve().parents[2] / 'l10n').glob('*.json') if not p.name.endswith('.overrides.json'))
    failures = [failure for path in paths for failure in check(path)]
    for failure in failures:
        print(failure, file=sys.stderr)
    print('%d catalogs, %d problems' % (len(paths), len(failures)), file=sys.stderr)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
