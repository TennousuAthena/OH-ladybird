// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <cstddef>

// The interface language of Ladybird's own interface (Qt widgets, download messages). The catalogs in l10n/ are keyed by
// the English text and installed in resfile/Lagom/ladybird/l10n/; text without a translation stays in English.
//
// The launcher configures the language once, before the interface is built. Until then, and in processes that never
// configure it (WebContent and the services), every text is returned unchanged.

// Picks the first language of `preferred` (BCP 47 tags, most preferred first) that has a catalog, or `override_language`
// when it is set, and loads its catalog. Returns "en", "zh-Hans" or "zh-Hant". Later calls keep the first choice.
extern "C" __attribute__((visibility("default"))) char const* LadybirdConfigureUILanguage(char const* const* preferred, size_t count, char const* override_language);
extern "C" __attribute__((visibility("default"))) char const* LadybirdUILanguage();
// The translation of `text`, or `text` itself. Translations live as long as the process.
extern "C" __attribute__((visibility("default"))) char const* LadybirdLocalizeUIText(char const* text);
extern "C" __attribute__((visibility("default"))) char const* LadybirdLocalizeUITextView(char const* text, size_t length, size_t* translated_length);
// How many texts the loaded catalog translates (0 for English or when no catalog could be read).
extern "C" __attribute__((visibility("default"))) size_t LadybirdUITranslationCount();
