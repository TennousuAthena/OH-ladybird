#!/usr/bin/env python3
"""Host test of platform/ohos/OhosLocalization.cpp with the catalogs in l10n/.

    python3 scripts/l10n/test-localization.py

Builds the library with the host C++ compiler and checks which language each system language list picks, that every
catalog loads completely, and that lookups return translations, or the text itself when there is none.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRIVER = r'''
#include "OhosLocalization.h"
#include <cstdio>
#include <cstring>
#include <vector>
int main(int argc, char** argv)
{
    char const* override_language = nullptr;
    std::vector<char const*> preferred;
    std::vector<char const*> lookups;
    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--override")) override_language = argv[++i];
        else if (!strcmp(argv[i], "--lookup")) lookups.push_back(argv[++i]);
        else preferred.push_back(argv[i]);
    }
    if (LadybirdLocalizeUIText("New Tab") != std::strchr("New Tab", 'N') && strcmp(LadybirdLocalizeUIText("New Tab"), "New Tab"))
        return 3;  // nothing is translated before the language is configured
    auto const* language = LadybirdConfigureUILanguage(preferred.data(), preferred.size(), override_language);
    if (strcmp(LadybirdConfigureUILanguage(nullptr, 0, "zh-Hant"), language)) return 4;  // the first choice stays
    std::printf("%s\n%zu\n", language, LadybirdUITranslationCount());
    for (auto const* text : lookups) {
        size_t length = 0;
        auto const* view = LadybirdLocalizeUITextView(text, strlen(text), &length);
        auto const* translated = LadybirdLocalizeUIText(text);
        if (length != strlen(translated) || strncmp(view, translated, length)) return 5;
        std::printf("%s\t%s\n", translated == text ? "same" : "translated", translated);
    }
}
'''


def main():
    catalogs = {name: json.loads((ROOT / 'l10n' / (name + '.json')).read_text())['strings'] for name in ('zh-Hans', 'zh-Hant')}
    # The engine's own texts (patch 0074) are looked up by their English text: each needs a translation.
    patch = (ROOT / 'patches/ladybird/0074-ohos-localize-engine-ui-text.patch').read_text()
    engine_texts = {text for line in patch.splitlines() if line.startswith('+')
                    for text in re.findall(r'ui_text_(?:view|string|formatted)\("((?:[^"\\]|\\.)*)"sv', line)}
    assert engine_texts
    for language, strings in catalogs.items():
        assert not engine_texts - set(strings), (language, sorted(engine_texts - set(strings)))
        # l10n.js tries %name% patterns in catalog order and a placeholder takes any text, so the narrower one goes first.
        order = list(strings)
        for first, second in (('%h% hours %m% minutes left', '%n% minutes left'), ('%done% of %total% bytes', '%n% bytes')):
            assert order.index(first) < order.index(second), (language, first, second)
    with tempfile.TemporaryDirectory() as temporary:
        program = Path(temporary) / 'localization'
        subprocess.run(['c++', '-std=c++20', '-Wall', '-Wextra', '-Werror', '-I', ROOT / 'platform/ohos', '-x', 'c++', '-',
                        ROOT / 'platform/ohos/OhosLocalization.cpp', '-o', program], input=DRIVER, text=True, check=True)

        def run(*arguments, directory=ROOT / 'l10n'):
            result = subprocess.run([program, *arguments], capture_output=True, text=True,
                                    env={'LADYBIRD_L10N_DIR': str(directory)})
            assert result.returncode == 0, (arguments, result.returncode, result.stderr)
            return result.stdout.splitlines()

        choices = [
            (['zh-Hans'], None, 'zh-Hans'), (['zh-Hant'], None, 'zh-Hant'), (['zh-Hans-CN'], None, 'zh-Hans'),
            (['zh-Hant-TW'], None, 'zh-Hant'), (['zh-HK'], None, 'zh-Hant'), (['zh_TW'], None, 'zh-Hant'),
            (['zh-Hans-HK'], None, 'zh-Hans'), (['zh-MO'], None, 'zh-Hant'), (['zh-CN'], None, 'zh-Hans'), (['zh'], None, 'zh-Hans'),
            (['en-Latn-US'], None, 'en'), (['ja-JP', 'zh-Hant'], None, 'zh-Hant'), (['ja-JP', 'fr-FR'], None, 'en'),
            (['en-GB', 'zh-Hans'], None, 'en'), ([], None, 'en'), (['zh-Hans'], 'zh-Hant', 'zh-Hant'), (['zh-Hant'], 'en', 'en'),
            (['zh-Hans'], 'xx', 'zh-Hans'),
        ]
        for preferred, override, expected in choices:
            arguments = list(preferred) + (['--override', override] if override else [])
            language, count = run(*arguments)[:2]
            assert language == expected, (preferred, override, language)
            assert int(count) == (len(catalogs[language]) if language != 'en' else 0), (language, count)
        lookups = ['New Tab', '{} left', 'Couldn’t save “{}”: {}.', 'No such interface text', 'The certificate of']
        for language, strings in catalogs.items():
            lines = run(language, *[a for text in lookups for a in ('--lookup', text)])[2:]
            for text, line in zip(lookups, lines):
                state, translated = (line.split('\t') + [''])[:2]
                if text in strings:
                    assert state == 'translated' and translated == strings[text], (language, text, line)
                else:
                    assert state == 'same' and translated == text, (language, text, line)
        # An unreadable catalog leaves the interface in English.
        language, count = run('zh-Hans', directory=Path(temporary) / 'missing')[:2]
        assert (language, count) == ('zh-Hans', '0')
        broken = Path(temporary) / 'broken'
        broken.mkdir()
        (broken / 'zh-Hans.json').write_text('{"language": "zh-Hans", "strings": {"New Tab": "新标签页",}}')
        assert run('zh-Hans', '--lookup', 'New Tab', directory=broken)[1:] == ['0', 'same\tNew Tab']
        escaped = Path(temporary) / 'escaped'
        escaped.mkdir()
        (escaped / 'zh-Hant.json').write_text(json.dumps({'language': 'zh-Hant', 'other': [1, 2.5e3, True, None, {'a': 'b'}],
                                                          'strings': {'Tab\t"A"\\': '分頁\n😀', 'é': 'é'}}, ensure_ascii=True))
        assert run('zh-Hant', '--lookup', 'Tab\t"A"\\', '--lookup', 'é', directory=escaped)[1:] == ['2', 'translated\t分頁', '😀', 'translated\té']
    print('OhosLocalization: %d language choices, %s catalogs, %d engine texts and error cases passed' % (len(choices), ' and '.join(catalogs), len(engine_texts)))


if __name__ == '__main__':
    sys.exit(main())
