// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#include <AK/ByteBuffer.h>
#include <AK/HashMap.h>
#include <AK/Vector.h>
#include <LibGfx/Font/FontCatalog.h>
#include <LibGfx/Font/FontDatabase.h>

namespace OHOS {

// Immutable after creation. Faces come from real system files; Skia's empty
// custom font manager is not used to discover or substitute system fonts.
class SystemFontProvider final : public Gfx::SystemFontProvider {
public:
    AK_ALLOC_WITH_KMALLOC;
    static ErrorOr<NonnullOwnPtr<SystemFontProvider>> create();
    virtual ~SystemFontProvider() override = default;

    size_t face_count() const { return m_faces.size(); }
    virtual RefPtr<Gfx::Font> get_font(FlyString const&, float, unsigned, unsigned, unsigned,
        Optional<Gfx::FontVariationSettings> const& = {}, Optional<Gfx::ShapeFeatures> const& = {}) override;
    virtual void for_each_typeface_with_family_name(FlyString const&, Function<void(Gfx::Typeface const&)>) override;
    virtual RefPtr<Gfx::Typeface> get_typeface_by_id(u64, u64) override;
    virtual RefPtr<Gfx::Typeface> get_typeface_by_local_name(String const&) override;
    virtual RefPtr<Gfx::Font> get_font_for_code_point(u32, float, u16, u16, u8, bool) override;
    virtual Optional<FlyString> resolve_generic_family(StringView, u16, u8) override;

private:
    SystemFontProvider() = default;
    Vector<NonnullRefPtr<Gfx::Typeface>> m_faces;
    // Rust's parsed catalog borrows these bytes; declaration order ensures
    // the catalog is destroyed before its backing allocation.
    ByteBuffer m_catalog_buffer;
    OwnPtr<Gfx::FontCatalog> m_catalog;
    HashMap<String, RefPtr<Gfx::Typeface>, AK::ASCIICaseInsensitiveStringTraits> m_local_names;
    static constexpr u64 catalog_generation = 1;
};

}
