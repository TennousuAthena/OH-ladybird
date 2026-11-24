"""Rebuild the three document snapshots from pinned local inputs."""
import argparse
import hashlib
import json
import re
import tarfile
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TAGS = set('a b blockquote br caption code dd div dl dt em h1 h2 h3 h4 h5 hr i kbd li ol p pre samp section small span strong sub sup table tbody td th thead tr ul var'.split())


class Body(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in TAGS:
            return
        kept = []
        for name, value in attrs:
            if value and (name in ('class', 'id', 'name', 'colspan', 'rowspan', 'start') or
                          (tag == 'a' and name == 'href' and value.startswith('#'))):
                kept.append(f' {name}="{escape(value, quote=True)}"')
        self.parts.append(f'<{tag}{"".join(kept)}>')

    def handle_endtag(self, tag):
        if tag in TAGS:
            self.parts.append(f'</{tag}>')

    def handle_data(self, data):
        self.parts.append(escape(data, quote=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('output', type=Path, help='new directory')
    args = parser.parse_args()
    for name, source in json.loads((ROOT / 'sources.json').read_bytes()).items():
        if hashlib.sha256((args.sources / name).read_bytes()).hexdigest() != source['sha256']:
            parser.error(f'upstream hash mismatch: {name}')
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    with tarfile.open(args.sources / 'lua', 'r:gz') as archive:
        def member(name):
            return archive.extractfile('lua-5.4.7/doc/' + name).read().decode('latin1')
        lua = member('manual.html').split('<BODY>')[1].split('</BODY>')[0]
        notice = member('readme.html').split('<BLOCKQUOTE STYLE="padding-bottom: 0em">')[1].split('</BLOCKQUOTE>')[0]
        (output / 'lua-LICENSE.txt').write_text(unescape(notice.replace('<P>', '')).strip() + '\n', encoding='utf-8')
        (output / 'lua-manual.css').write_text(member('manual.css'), encoding='utf-8')
    python = (args.sources / 'python').read_text(encoding='utf-8')
    start = python.index('<section id="data-structures">')
    python = python[start:python.rindex('</section>') + len('</section>')]
    pages = [('python', 'Python 3.13.3 — Data Structures', python),
             ('go', 'The Go Programming Language Specification — go1.23', (args.sources / 'go').read_text(encoding='utf-8')),
             ('lua', 'Lua 5.4.7 Reference Manual', lua)]
    for name, title, content in pages:
        if re.search(r'<(?:script|style)\b', content, re.I):
            raise ValueError(f'unexpected active content: {name}')
        body = Body()
        body.feed(content)
        body.close()
        extra = '<link rel="stylesheet" href="lua-manual.css">' if name == 'lua' else ''
        heading = f'<h1>{title}</h1>' if name == 'go' else ''
        document = (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title>'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<link rel="icon" href="data:,"><link rel="stylesheet" href="reader.css">'
                    f'{extra}<script src="timing.js" defer></script><body><main>{heading}'
                    + ''.join(body.parts) + '</main></body></html>\n')
        (output / f'{name}.html').write_text(document, encoding='utf-8')
    for name in ('go', 'python'):
        (output / f'{name}-LICENSE.txt').write_bytes((args.sources / f'{name}_license').read_bytes())


if __name__ == '__main__':
    main()
