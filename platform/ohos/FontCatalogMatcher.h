// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/ByteBuffer.h>
#include <AK/FlyString.h>
#include <AK/HashMap.h>
#include <AK/OwnPtr.h>
#include <AK/Vector.h>
#include <LibGfx/Font/FontCatalog.h>
#include <LibGfx/Font/Typeface.h>

namespace Ladybird::OHOS {
// Used by the UI font broker only. Renderers still receive real catalog/font
// descriptors through the upstream font protocol.
class FontCatalogMatcher {
public:
    AK_ALLOC_WITH_KMALLOC;
    void add_face(u64 id, NonnullRefPtr<Gfx::Typeface> face) { m_faces.append({ .id = id, .typeface = move(face) }); }
    ErrorOr<void> finish(ByteBuffer bytes, u64 generation);
    Optional<u64> match_style(StringView, u16 weight, u16 width, u8 slope) const;
    Optional<u64> match_code_point(u32, u16 weight, u16 width, u8 slope, bool prefer_color_emoji) const;
    Optional<FlyString> resolve_generic(StringView, u16 weight, u8 slope) const;
private:
    struct Face {
        u64 id;
        NonnullRefPtr<Gfx::Typeface> typeface;
        FlyString family {};
        u16 weight { 0 };
        u16 width { 0 };
        u8 slope { 0 };
        bool is_emoji { false };
        unsigned text_family_score { 3000 };
        unsigned emoji_family_score { 3000 };
    };
    Vector<size_t> const& faces_for_unicode_page(u32 page, u32 probe_code_point) const;

    static constexpr size_t MAX_CODE_POINT_CACHE_ENTRIES = 8192;
    static constexpr size_t MAX_PAGE_INDEX_ENTRIES = 512;

    Vector<Face> m_faces;
    HashMap<u64, size_t> m_face_index_by_id;
    mutable HashMap<u64, Optional<u64>> m_code_point_cache;
    mutable HashMap<u32, Vector<size_t>> m_page_face_indices;
    // Rust's parsed catalog borrows these bytes; destroy the catalog first.
    ByteBuffer m_bytes;
    OwnPtr<Gfx::FontCatalog> m_catalog;
};
}
