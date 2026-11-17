// SPDX-License-Identifier: BSD-2-Clause
#include "FontCatalogMatcher.h"
#include "FontMatchPolicy.h"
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
    Optional<StringView> best_family;
    unsigned best_score = NumericLimits<unsigned>::max();
    for (auto const& face : m_faces) {
        if (!face.typeface->glyph_id_for_code_point(code_point)) continue;
        auto family = face.typeface->family().bytes_as_string_view();
        auto score = code_point_fallback_score({ family, face.typeface->weight(), face.typeface->width(), face.typeface->slope() },
            weight, width, slope, prefer_color_emoji);
        if (is_better_fallback(score, family, best_score, best_family)) { best = face.id; best_family = family; best_score = score; }
    }
    return best;
}

Optional<FlyString> FontCatalogMatcher::resolve_generic(StringView family, u16 weight, u8 slope) const
{
    for (auto candidate : generic_family_candidates(family)) {
        if (auto id = match_style(candidate, weight, Gfx::FontWidth::Normal, slope); id.has_value()) {
            for (auto const& face : m_faces)
                if (face.id == *id) return face.typeface->family();
        }
    }
    return {};
}
}
