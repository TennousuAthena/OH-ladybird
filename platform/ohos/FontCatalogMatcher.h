// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/ByteBuffer.h>
#include <AK/FlyString.h>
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
    void add_face(u64 id, NonnullRefPtr<Gfx::Typeface> face) { m_faces.append({ id, move(face) }); }
    ErrorOr<void> finish(ByteBuffer bytes, u64 generation);
    Optional<u64> match_style(StringView, u16 weight, u16 width, u8 slope) const;
    Optional<u64> match_code_point(u32, u16 weight, u16 width, u8 slope, bool prefer_color_emoji) const;
    Optional<FlyString> resolve_generic(StringView, u16 weight, u8 slope) const;
private:
    struct Face { u64 id; NonnullRefPtr<Gfx::Typeface> typeface; };
    Vector<Face> m_faces;
    // Rust's parsed catalog borrows these bytes; destroy the catalog first.
    ByteBuffer m_bytes;
    OwnPtr<Gfx::FontCatalog> m_catalog;
};
}
