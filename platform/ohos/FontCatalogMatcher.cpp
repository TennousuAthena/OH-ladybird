// SPDX-License-Identifier: BSD-2-Clause
#include "FontCatalogMatcher.h"
#include <AK/NumericLimits.h>
#include <LibGfx/Font/Font.h>

namespace Ladybird::OHOS {
ErrorOr<void> FontCatalogMatcher::finish(ByteBuffer bytes, u64 generation)
{
    m_catalog = nullptr;
    m_bytes = move(bytes);
    m_catalog = TRY(Gfx::FontCatalog::parse(m_bytes.bytes(), generation));
    return {};
}

Optional<u64> FontCatalogMatcher::match_style(StringView family, u16 weight, u16 width, u8 slope) const
{
    if (!m_catalog) return {};
    auto face = m_catalog->match_style(family, weight, width, slope);
    if (face.has_value()) return face->face_id;
    return {};
}

Optional<u64> FontCatalogMatcher::match_code_point(u32 code_point, u16 weight, u16 width, u8 slope, bool prefer_color_emoji) const
{
    if (!m_catalog || code_point > 0x10ffff || (code_point >= 0xd800 && code_point <= 0xdfff)) return {};
    Optional<u64> best;
    unsigned best_score = NumericLimits<unsigned>::max();
    for (auto const& face : m_faces) {
        if (!face.typeface->glyph_id_for_code_point(code_point)) continue;
        auto family = face.typeface->family().bytes_as_string_view();
        auto emoji = family.contains("Emoji"sv);
        unsigned family_score = 3000;
        if (prefer_color_emoji && emoji) family_score = 0;
        else if (family == "HarmonyOS Sans SC"sv || family == "HarmonyOS Sans"sv) family_score = 1000;
        else if (family == "Noto Sans CJK SC"sv || family == "Noto Sans"sv) family_score = 2000;
        if (!prefer_color_emoji && emoji) family_score = 5000;
        auto score = family_score + abs(static_cast<int>(face.typeface->weight()) - weight)
            + 100 * abs(static_cast<int>(face.typeface->width()) - width)
            + 1000 * (face.typeface->slope() != slope);
        if (score < best_score) { best = face.id; best_score = score; }
    }
    return best;
}

Optional<FlyString> FontCatalogMatcher::resolve_generic(StringView family, u16 weight, u8 slope) const
{
    Vector<StringView> candidates;
    if (family == "monospace"sv) candidates = { "Noto Sans Mono"sv, "DejaVu Sans Mono"sv };
    else if (family == "serif"sv) candidates = { "Noto Serif"sv, "Noto Serif CJK SC"sv };
    else if (family == "cursive"sv) candidates = { "KaiTi"sv, "Noto Serif"sv };
    else candidates = { "HarmonyOS Sans"sv, "HarmonyOS Sans SC"sv, "Noto Sans"sv, "Roboto"sv };
    for (auto candidate : candidates) {
        if (auto id = match_style(candidate, weight, Gfx::FontWidth::Normal, slope); id.has_value()) {
            for (auto const& face : m_faces)
                if (face.id == *id) return face.typeface->family();
        }
    }
    return {};
}
}
