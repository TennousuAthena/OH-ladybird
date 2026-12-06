// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QCoreApplication>
#include <QString>
#include <QTranslator>
#include <dlfcn.h>

// The interface language (platform/ohos/OhosLocalization.h). The launcher picks it from the system's languages when
// Qt starts, before Ladybird builds its windows; the launcher's own text, Ladybird's interface and Qt's tr() texts are
// all looked up in the catalogs in l10n/, which are keyed by the English text.
struct UILanguageFunctions {
    char const* (*configure)(char const* const*, size_t, char const*) = nullptr;
    char const* (*localize)(char const*) = nullptr;
    size_t (*translation_count)() = nullptr;
};

inline UILanguageFunctions const& ui_language_functions()
{
    static UILanguageFunctions const functions = [] {
        UILanguageFunctions result;
        // The same library libLadybird.so links, so the language configured here is the one it reads.
        if (auto* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL)) {
            result.configure = reinterpret_cast<decltype(result.configure)>(dlsym(library, "LadybirdConfigureUILanguage"));
            result.localize = reinterpret_cast<decltype(result.localize)>(dlsym(library, "LadybirdLocalizeUIText"));
            result.translation_count = reinterpret_cast<decltype(result.translation_count)>(dlsym(library, "LadybirdUITranslationCount"));
        }
        return result;
    }();
    return functions;
}

inline char const* ui_text(char const* text)
{
    auto* localize = ui_language_functions().localize;
    return localize ? localize(text) : text;
}

inline QString ui_qstring(char const* text)
{
    return QString::fromUtf8(ui_text(text));
}

// Qt's own texts (standard buttons, context menus) and the tr() texts of Ladybird's interface, whatever their context.
class UICatalogTranslator final : public QTranslator {
public:
    using QTranslator::QTranslator;

    QString translate(char const*, char const* source_text, char const* = nullptr, int = -1) const override
    {
        if (!source_text || !*source_text)
            return {};
        auto const* translated = ui_text(source_text);
        return translated == source_text || !*translated ? QString {} : QString::fromUtf8(translated);
    }

    bool isEmpty() const override { return false; }
};
