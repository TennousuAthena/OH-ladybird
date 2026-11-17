// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/Optional.h>
#include <AK/StringView.h>
#include <AK/Types.h>
#include <AK/Vector.h>

// One matching policy shared by the browser font broker (FontCatalogMatcher)
// and the in-process SystemFontProvider, so both resolve the same face.
namespace Ladybird::OHOS {

inline Vector<StringView> generic_family_candidates(StringView family)
{
    if (family == "monospace"sv)
        return { "Noto Sans Mono"sv, "DejaVu Sans Mono"sv };
    if (family == "serif"sv)
        return { "Noto Serif"sv, "Noto Serif CJK SC"sv };
    if (family == "cursive"sv)
        return { "KaiTi"sv, "Noto Serif"sv };
    return { "HarmonyOS Sans"sv, "HarmonyOS Sans SC"sv, "Noto Sans"sv, "Roboto"sv };
}

struct FallbackFace {
    StringView family;
    u16 weight;
    u16 width;
    u8 slope;
};

inline unsigned code_point_fallback_score(FallbackFace const& face, u16 weight, u16 width, u8 slope, bool prefer_color_emoji)
{
    auto distance = [](int a, int b) { return static_cast<unsigned>(a > b ? a - b : b - a); };
    auto emoji = face.family.contains("Emoji"sv);
    unsigned family_score = 3000;
    if (prefer_color_emoji && emoji)
        family_score = 0;
    else if (face.family == "HarmonyOS Sans SC"sv || face.family == "HarmonyOS Sans"sv)
        family_score = 1000;
    else if (face.family == "Noto Sans CJK SC"sv || face.family == "Noto Sans"sv)
        family_score = 2000;
    if (!prefer_color_emoji && emoji)
        family_score = 5000;
    return family_score + distance(face.weight, weight) + 100 * distance(face.width, width)
        + 1000 * (face.slope != slope);
}

// Ties resolve to the lexicographically smaller family, independent of catalog order.
inline bool is_better_fallback(unsigned score, StringView family, unsigned best_score, Optional<StringView> best_family)
{
    return score < best_score || (score == best_score && best_family.has_value() && family < *best_family);
}

}
