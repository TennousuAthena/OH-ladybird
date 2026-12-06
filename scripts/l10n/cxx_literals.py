"""Find C++ string literals and the code around them, for localizing Ladybird's Qt interface.

Only what the localization scripts need: comments, character literals and raw strings are skipped, adjacent literals
are joined into one, escapes are decoded to the text the program sees, and the call a literal is an argument of is
found by walking back to the unmatched '('.
"""
from dataclasses import dataclass
import re

SUFFIXES = ('_short_string', '_string', '_fly_string', 'sv')
_RAW = re.compile(r'(u8|u|U|L)?R"([^()\\ ]{0,16})\(')
_OPEN = re.compile(r'(u8|u|U|L)?"')


@dataclass
class Literal:
    start: int          # first character of the first quote (or of its encoding prefix)
    end: int            # one past the last character, suffix included
    value: str          # the text at run time
    suffix: str         # 'sv', '_string', ... or ''
    prefix: str         # 'u8', 'u', 'U', 'L' or ''


def _decode(body):
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c != '\\':
            out.append(c); i += 1; continue
        n = body[i + 1]
        simple = {'n': '\n', 't': '\t', 'r': '\r', '0': '\0', '\\': '\\', '"': '"', "'": "'", '?': '?', 'a': '\a', 'b': '\b', 'f': '\f', 'v': '\v'}
        if n in simple and not (n == '0' and i + 2 < len(body) and body[i + 2].isdigit()):
            out.append(simple[n]); i += 2
        elif n == 'x':
            m = re.match(r'[0-9a-fA-F]+', body[i + 2:]); out.append(bytes([int(m.group(0), 16) & 0xff]).decode('latin-1')); i += 2 + len(m.group(0))
        elif n == 'u':
            out.append(chr(int(body[i + 2:i + 6], 16))); i += 6
        elif n == 'U':
            out.append(chr(int(body[i + 2:i + 10], 16))); i += 10
        elif n in '01234567':
            m = re.match(r'[0-7]{1,3}', body[i + 1:]); out.append(chr(int(m.group(0), 8))); i += 1 + len(m.group(0))
        else:
            out.append(n); i += 2
    return ''.join(out)


def iter_literals(text):
    """Yields Literal for every (adjacent-joined) ordinary string literal outside comments and preprocessor lines."""
    i, n = 0, len(text)
    pending = None
    line_start = True
    while i < n:
        c = text[i]
        if c == '\n':
            line_start = True; i += 1; continue
        if c in ' \t\r':
            i += 1; continue
        if line_start and c == '#':
            # preprocessor directive, with continuation lines
            while i < n and text[i] != '\n':
                if text[i] == '\\' and i + 1 < n and text[i + 1] == '\n':
                    i += 2; continue
                i += 1
            continue
        line_start = False
        if text.startswith('//', i):
            j = text.find('\n', i); i = n if j < 0 else j; continue
        if text.startswith('/*', i):
            j = text.find('*/', i + 2); i = n if j < 0 else j + 2; continue
        m = _RAW.match(text, i)
        if m and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == '_')):
            close = ')' + m.group(2) + '"'
            j = text.find(close, m.end()); i = n if j < 0 else j + len(close)
            if pending: yield pending; pending = None
            continue
        if c == "'":
            j = i + 1
            while j < n and text[j] != "'":
                j += 2 if text[j] == '\\' else 1
            i = j + 1; continue
        m = _OPEN.match(text, i)
        if m and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == '_') or m.group(1) is None):
            j = m.end()
            while j < n and text[j] != '"':
                if text[j] == '\n': break
                j += 2 if text[j] == '\\' else 1
            body = text[m.end():j]
            j += 1
            suffix = ''
            for s in SUFFIXES:
                if text.startswith(s, j) and not (j + len(s) < n and (text[j + len(s)].isalnum() or text[j + len(s)] == '_')):
                    suffix = s; break
            end = j + len(suffix)
            value = _decode(body)
            if pending and text[pending.end:i].strip() == '' and not pending.suffix and pending.prefix == (m.group(1) or ''):
                pending = Literal(pending.start, end, pending.value + value, suffix, pending.prefix)
            else:
                if pending: yield pending
                pending = Literal(i, end, value, suffix, m.group(1) or '')
            i = end; continue
        if pending and not c.isspace():
            yield pending; pending = None
        i += 1
    if pending: yield pending


def enclosing_call(text, pos, limit=600):
    """The name of the call whose argument list contains pos, '<stmt>' when there is none, and the '(' position."""
    depth, i = 0, pos - 1
    stop = max(0, pos - limit)
    while i >= stop:
        c = text[i]
        if c in ')]':
            depth += 1
        elif c in '([':
            if depth == 0:
                if c == '[':
                    return '[', i
                m = re.search(r'([A-Za-z_][A-Za-z0-9_]*(?:::[A-Za-z_][A-Za-z0-9_]*)*)\s*(<[^<>()]*>)?\s*$', text[max(0, i - 120):i])
                return (m.group(1) if m else '('), i
            depth -= 1
        elif c in ';{}' and depth == 0:
            return '<stmt>', i
        i -= 1
    return '?', i


def statement_text(text, pos):
    """The text of the statement or declaration around pos, roughly: from the previous ';', '{' or '}' to the next ';'."""
    a = max(text.rfind(';', 0, pos), text.rfind('{', 0, pos), text.rfind('}', 0, pos)) + 1
    b = text.find(';', pos)
    return text[a:b if b >= 0 else len(text)]
