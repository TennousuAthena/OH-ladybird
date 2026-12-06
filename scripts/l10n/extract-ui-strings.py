#!/usr/bin/env python3
"""List the English text of Ladybird's own interface, and what the catalogs in l10n/ do not translate yet.

Looks at the Qt interface (UI/Qt) and the browser's own pages (Base/res/ladybird/about-pages and templates) of a
Ladybird source tree. A literal counts as interface text when Qt is asked to translate it (tr, QT_TRANSLATE_NOOP) or
when it is passed where people read it (labels, buttons, menus, tool tips, the browser's own helpers for those).
Lookups, comparisons, object names, style sheets and paths are left out.

    python3 scripts/l10n/extract-ui-strings.py SOURCE [--json OUT] [--missing]
"""
import argparse
import html.parser
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cxx_literals import enclosing_call, iter_literals, statement_text  # noqa: E402

QT_TRANSLATED = {'tr', 'QObject::tr', 'translate', 'QCoreApplication::translate', 'QT_TRANSLATE_NOOP', 'QT_TR_NOOP',
                 'QT_TRANSLATE_N_NOOP', 'QT_TR_N_NOOP'}
# Calls whose string arguments are never interface text.
NOT_TEXT_CALLS = {
    'setObjectName', 'objectName', 'setProperty', 'property', 'findChild', 'findChildren', 'inherits', 'setStyleSheet',
    'QIcon', 'fromTheme', 'load_icon', 'icon_for', 'QUrl', 'fromUserInput', 'QPixmap', 'QImage', 'QFile', 'QDir',
    'contains', 'contains_slow', 'starts_with', 'ends_with', 'startsWith', 'endsWith', 'equals_ignoring_ascii_case',
    'is_one_of', 'find', 'index_of', 'indexOf', 'get', 'get_string', 'get_bool', 'get_integer', 'get_object', 'get_array',
    'has', 'has_string', 'set', 'value', 'value_or', 'remove', 'take', 'ensure', 'dbgln', 'warnln', 'outln', 'VERIFY',
    'TRY', 'MUST', 'from_string_literal', 'Error::from_string_literal', 'Error::from_errno', 'qputenv', 'qgetenv',
    'getenv', 'setenv', 'dlsym', 'dlopen', 'connect', 'disconnect', 'SIGNAL', 'SLOT', 'metaObject', 'QSettings',
    'setValue', 'QRegularExpression', 'QKeySequence', 'fromString', 'toString', 'startTimer', 'QFont', 'setFamily',
    'QVariant', 'emit', 'register_page', 'g_variant_get', 'g_variant_new', 'G_VARIANT_TYPE', 'QDBusMessage',
    'createMethodCall', 'QDBusInterface', 'callWithArgumentList', 'call', 'asyncCall', 'append_path', 'join',
    'LexicalPath', 'open_path', 'getOpenFileUrl', 'getSaveFileUrl', 'QFileDialog', 'is', 'if', 'while', 'switch',
    'case', 'static_assert', 'on', 'send_message', 'async_send_message', 'sendMessage', 'invokeMethod',
    'QMetaObject::invokeMethod', 'setText_mime', 'setData', 'mimeData', 'hasFormat', 'data', 'setUrls', 'formatted',
    'String::formatted', 'ByteString::formatted', 'appendff', 'append_code_point',
}
# Formatting calls whose format string, when it is the first argument, is interface text that
# mark-ui-strings.py can translate (Ladybird::ui_formatted, Ladybird::ui_qformatted).
FORMAT_CALLS = {'String::formatted', 'qformatted'}
LETTER = re.compile(r'[A-Za-z]')


def looks_like_text(value):
    """Words people read, rather than keys, identifiers, paths, markup or style sheets."""
    if len(value) < 2 or not LETTER.search(value):
        return False
    if re.fullmatch(r'[a-z0-9_\-.:/%#=&?+]+', value):          # keys, file names, paths, URLs
        return False
    if re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', value) and (re.search(r'[a-z][A-Z]', value) or '_' in value):
        return False                                               # identifiers
    if re.match(r'^(Ladybird|OHOS|Qt|Q[A-Z])[A-Za-z]+$', value):    # object and class names
        return False
    if value.startswith((':/', 'qrc:', 'resource:', 'http:', 'https:', 'about:', 'file:', 'data:', 'mailto:')):
        return False
    if re.search(r'[{};]\s*$|^\s*[a-z-]+\s*:|^#[0-9a-fA-F]{3,8}$|^\s*<|^%[0-9.]*[a-z]$', value):
        return False                                               # style sheets, markup, formats
    if value.strip() != value and not value.strip():
        return False
    return True


def looks_like_format(value):
    """A format string with words around its {} placeholders, rather than CSS (rgba({}, ...)) or file names."""
    words = re.sub(r'\{[^{}]*\}', ' ', value)
    return bool(re.search(r'[A-Za-z]{2,}', words)) and ' ' in value.strip() and not re.match(r'\s*[a-z-]+\(', value)


def cxx_candidates(path, relative):
    text = path.read_text(errors='replace')
    for literal in iter_literals(text):
        value = literal.value
        if literal.prefix not in ('', 'u8'):
            continue
        call, paren = enclosing_call(text, literal.start)
        is_format = call in FORMAT_CALLS and text[paren + 1:literal.start].strip() == ''
        if not (looks_like_format(value) if is_format else looks_like_text(value)):
            continue
        short = call.split('::')[-1]
        statement = statement_text(text, literal.start)
        before = text[max(0, literal.start - 3):literal.start]
        after = text[literal.end:literal.end + 3]
        if call in QT_TRANSLATED or short in QT_TRANSLATED:
            kind = 'qt'
        elif is_format:
            kind = 'format'
        elif short in NOT_TEXT_CALLS or call in NOT_TEXT_CALLS:
            continue
        elif re.search(r'(==|!=)\s*$', before) or re.match(r'\s*(==|!=)', after):
            continue
        elif call == '[':
            continue
        else:
            kind = 'code'
        line = text.count('\n', 0, literal.start) + 1
        yield {'text': value, 'kind': kind, 'call': short, 'literal': literal.suffix or ('QStringLiteral' if call == 'QStringLiteral' else 'char*'),
               'constexpr': bool(re.search(r'\bconstexpr\b|\bconsteval\b', statement)), 'where': '%s:%d' % (relative, line)}


class PageText(html.parser.HTMLParser):
    """Text nodes and readable attributes of a page, scripts and styles left out."""
    ATTRIBUTES = {'title', 'placeholder', 'aria-label', 'alt', 'label', 'aria-description'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.texts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        kind = dict(attrs).get('type', '')
        for name, value in attrs:
            if value and (name in self.ATTRIBUTES or (name == 'value' and (tag == 'button' or (tag == 'input' and kind in ('button', 'submit', 'reset'))))):
                self.texts.append((value, 'attribute:' + name, self.getpos()[0]))

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        text = ' '.join(data.split())
        if not self.skip and text and LETTER.search(text):
            self.texts.append((text, 'text', self.getpos()[0]))


JS_TEXT = re.compile(r'(?:textContent|innerText|title|placeholder|ariaLabel|label|alt)\s*=\s*$|'
                     r'(?:createTextNode|setAttribute\(\s*"(?:title|aria-label|placeholder|alt)"\s*,|confirm|alert|'
                     r'append|prepend|replaceChildren|textContent\s*\+=|\?|:|\|\||return)\s*\(?\s*$')


def page_candidates(path, relative):
    text = path.read_text(errors='replace')
    if path.suffix == '.html':
        parser = PageText()
        parser.feed(text)
        for value, kind, line in parser.texts:
            yield {'text': value, 'kind': 'page-' + kind, 'where': '%s:%d' % (relative, line)}
        scripts = re.finditer(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', text, re.S)
        bodies = [(m.group(1), text.count('\n', 0, m.start(1))) for m in scripts]
    else:
        bodies = [(text, 0)]
    for body, offset in bodies:
        for m in re.finditer(r'(["\'`])((?:(?!\1)[^\\\n]|\\.)*)\1', body):
            value = m.group(2)
            if m.group(1) == '`' and '${' in value:
                continue
            if not looks_like_text(value) or not (value[0].isupper() or ' ' in value):
                continue
            prefix = body[max(0, m.start() - 60):m.start()]
            if re.search(r'(querySelector(All)?|getElementById|addEventListener|sendMessage|classList\.\w+|dataset|matches|closest|'
                         r'createElement|import|fetch|new URL|localStorage\.\w+)\(\s*$', prefix):
                continue
            line = offset + body.count('\n', 0, m.start()) + 1
            yield {'text': value, 'kind': 'page-script', 'where': '%s:%d' % (relative, line)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('source', type=Path)
    parser.add_argument('--json', type=Path, help='write every candidate with its locations')
    parser.add_argument('--catalog', type=Path, nargs='*', default=[p for p in sorted((Path(__file__).resolve().parents[2] / 'l10n').glob('*.json')) if not p.name.endswith('.overrides.json')])
    parser.add_argument('--missing', action='store_true', help='list only the texts some catalog does not translate')
    args = parser.parse_args()
    found = {}
    for path in sorted((args.source / 'UI/Qt').glob('*.cpp')) + sorted((args.source / 'UI/Qt').glob('*.h')):
        for item in cxx_candidates(path, path.relative_to(args.source)):
            found.setdefault(item['text'], []).append(item)
    for folder in ('Base/res/ladybird/about-pages', 'Base/res/ladybird/templates'):
        for path in sorted((args.source / folder).rglob('*')):
            if path.suffix in ('.html', '.js'):
                for item in page_candidates(path, path.relative_to(args.source)):
                    found.setdefault(item['text'], []).append(item)
    catalogs = {}
    for catalog in args.catalog:
        catalogs[catalog.stem] = json.loads(catalog.read_text())['strings']
    rows = []
    for text, items in sorted(found.items(), key=lambda kv: kv[1][0]['where']):
        missing = [name for name, strings in catalogs.items() if text not in strings]
        if args.missing and not missing:
            continue
        rows.append({'text': text, 'missingIn': missing, 'uses': items})
    if args.json:
        args.json.write_text(json.dumps(rows, ensure_ascii=False, indent=1) + '\n')
    for row in rows:
        first = row['uses'][0]
        print('%-44s %-10s %s' % (first['where'], first.get('call', first['kind'])[:10], json.dumps(row['text'], ensure_ascii=False)))
    print('%d texts%s' % (len(rows), ' missing a translation' if args.missing else ''), file=sys.stderr)


if __name__ == '__main__':
    main()
