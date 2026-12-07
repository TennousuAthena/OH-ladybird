// SPDX-License-Identifier: BSD-2-Clause
#include "FontCatalogMatcher.h"
#include "FontMatchPolicy.h"
#include <AK/NumericLimits.h>
#include <LibGfx/Font/Font.h>

namespace Ladybird::OHOS {
static u64 pack_code_point_key(u32 code_point, u16 weight, u16 width, u8 slope, bool prefer_color_emoji)
{
    return static_cast<u64>(code_point)
        | (static_cast<u64>(weight) << 21)
        | (static_cast<u64>(width) << 37)
        | (static_cast<u64>(slope) << 53)
        | (static_cast<u64>(prefer_color_emoji ? 1u : 0u) << 61);
}

ErrorOr<void> FontCatalogMatcher::finish(ByteBuffer bytes, u64 generation)
{
    m_catalog = nullptr;
    m_code_point_cache.clear();
    m_page_face_indices.clear();
    m_face_index_by_id.clear();
    m_bytes = move(bytes);
    m_catalog = TRY(Gfx::FontCatalog::parse(m_bytes.bytes(), generation));
    m_face_index_by_id.ensure_capacity(m_faces.size());
    for (size_t face_index = 0; face_index < m_faces.size(); ++face_index) {
        auto& face = m_faces[face_index];
        face.family = face.typeface->family();
        face.weight = face.typeface->weight();
        face.width = face.typeface->width();
        face.slope = face.typeface->slope();
        auto family_view = face.family.bytes_as_string_view();
        face.is_emoji = family_view.contains("Emoji"sv);
        face.text_family_score = code_point_fallback_score({ family_view, 0, 0, 0 }, 0, 0, 0, false);
        face.emoji_family_score = code_point_fallback_score({ family_view, 0, 0, 0 }, 0, 0, 0, true);
        m_face_index_by_id.set(face.id, face_index, AK::HashSetExistingEntryBehavior::Keep);
    }
    return {};
}

Optional<u64> FontCatalogMatcher::match_style(StringView family, u16 weight, u16 width, u8 slope) const
{
    if (!m_catalog) return {};
    auto face = m_catalog->match_style(family, weight, width, slope);
    if (face.has_value()) return face->face_id;
    return {};
}

Vector<size_t> const& FontCatalogMatcher::faces_for_unicode_page(u32 page, u32 probe_code_point) const
{
    if (auto existing = m_page_face_indices.find(page); existing != m_page_face_indices.end())
        return existing->value;

    if (m_page_face_indices.size() >= MAX_PAGE_INDEX_ENTRIES)
        m_page_face_indices.clear_with_capacity();

    Vector<size_t> covering_faces;
    u32 const page_start = page << 8;
    for (size_t face_index = 0; face_index < m_faces.size(); ++face_index) {
        auto const& typeface = *m_faces[face_index].typeface;
        if (typeface.glyph_id_for_code_point(probe_code_point) != 0) {
            covering_faces.append(face_index);
            continue;
        }
        for (u32 offset = 0; offset < 256; ++offset) {
            u32 candidate_code_point = page_start + offset;
            if (candidate_code_point == probe_code_point)
                continue;
            if (typeface.glyph_id_for_code_point(candidate_code_point) != 0) {
                covering_faces.append(face_index);
                break;
            }
        }
    }
    m_page_face_indices.set(page, move(covering_faces));
    return m_page_face_indices.find(page)->value;
}

Optional<u64> FontCatalogMatcher::match_code_point(u32 code_point, u16 weight, u16 width, u8 slope, bool prefer_color_emoji) const
{
    if (!m_catalog || code_point > 0x10ffff || (code_point >= 0xd800 && code_point <= 0xdfff)) return {};
    auto cache_key = pack_code_point_key(code_point, weight, width, slope, prefer_color_emoji);
    if (auto cached = m_code_point_cache.find(cache_key); cached != m_code_point_cache.end())
        return cached->value;

    auto const& candidate_faces = faces_for_unicode_page(code_point >> 8, code_point);
    Optional<u64> best;
    Optional<StringView> best_family;
    unsigned best_score = NumericLimits<unsigned>::max();
    auto abs_distance = [](int first, int second) {
        return static_cast<unsigned>(first > second ? first - second : second - first);
    };
    for (size_t face_index : candidate_faces) {
        auto const& face = m_faces[face_index];
        auto family = face.family.bytes_as_string_view();
        unsigned family_score = prefer_color_emoji ? face.emoji_family_score : face.text_family_score;
        unsigned score = family_score
            + abs_distance(face.weight, weight)
            + 100u * abs_distance(face.width, width)
            + 1000u * (face.slope != slope);
        if (!is_better_fallback(score, family, best_score, best_family))
            continue;
        if (!face.typeface->glyph_id_for_code_point(code_point))
            continue;
        best = face.id;
        best_family = family;
        best_score = score;
    }
    if (m_code_point_cache.size() >= MAX_CODE_POINT_CACHE_ENTRIES)
        m_code_point_cache.clear_with_capacity();
    m_code_point_cache.set(cache_key, best);
    return best;
}

Optional<FlyString> FontCatalogMatcher::resolve_generic(StringView family, u16 weight, u8 slope) const
{
    for (auto candidate : generic_family_candidates(family)) {
        if (auto id = match_style(candidate, weight, Gfx::FontWidth::Normal, slope); id.has_value()) {
            if (auto face_index = m_face_index_by_id.get(*id); face_index.has_value())
                return m_faces[*face_index].family;
        }
    }
    return {};
}
}
