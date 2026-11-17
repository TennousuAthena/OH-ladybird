#include "SystemFontProvider.h"
#include <AK/HashTable.h>
#include <AK/NumericLimits.h>
#include <LibGfx/Font/Font.h>
#include <LibGfx/Font/PathFontProvider.h>

namespace OHOS {

ErrorOr<NonnullOwnPtr<SystemFontProvider>> SystemFontProvider::create()
{
    auto provider = adopt_own(*new SystemFontProvider);
    auto builder = TRY(Gfx::FontCatalogBuilder::create(catalog_generation));
    HashTable<String> loaded_paths;
    Optional<Error> load_error;
    Gfx::PathFontProvider::for_each_typeface_in_uri("file:///system/fonts"sv, loaded_paths,
        [&](String const&, u32 index, Gfx::FontFileFormat format, NonnullRefPtr<Gfx::Typeface> face) {
            if (load_error.has_value())
                return;
            u64 id = provider->m_faces.size() + 1;
            auto result = builder->add_face({ face->family().bytes_as_string_view(), id, index,
                face->weight(), face->width(), face->slope(), format });
            if (result.is_error()) {
                load_error = result.release_error();
                return;
            }
            face->set_system_font_identifier({ catalog_generation, id });
            auto names = face->local_font_names();
            if (!names.is_error()) {
                for (auto& name : names.release_value())
                    provider->m_local_names.set(move(name), face);
            }
            provider->m_faces.append(move(face));
        });
    if (load_error.has_value())
        return load_error.release_value();
    if (provider->m_faces.is_empty())
        return Error::from_string_literal("No readable OHOS system font faces");
    provider->m_catalog_buffer = TRY(builder->serialize());
    provider->m_catalog = TRY(Gfx::FontCatalog::parse(provider->m_catalog_buffer, catalog_generation));
    return provider;
}

RefPtr<Gfx::Typeface> SystemFontProvider::get_typeface_by_id(u64 generation, u64 id)
{
    if (generation != catalog_generation || !id || id > m_faces.size())
        return nullptr;
    return m_faces[id - 1];
}

RefPtr<Gfx::Typeface> SystemFontProvider::get_typeface_by_local_name(String const& name)
{
    return m_local_names.get(name).value_or(nullptr);
}

RefPtr<Gfx::Font> SystemFontProvider::get_font(FlyString const& family, float point_size,
    unsigned weight, unsigned width, unsigned slope, Optional<Gfx::FontVariationSettings> const& variations,
    Optional<Gfx::ShapeFeatures> const& features)
{
    auto match = m_catalog->match_style(family.bytes_as_string_view(), weight, width, slope);
    if (!match.has_value())
        return nullptr;
    auto face = get_typeface_by_id(catalog_generation, match->face_id);
    if (!face)
        return nullptr;
    auto resolved_variations = variations.value_or_lazy_evaluated([&] {
        Gfx::FontVariationSettings defaults;
        defaults.set_weight(weight);
        defaults.set_optical_sizing(point_size / 0.75f);
        constexpr float widths[] { 0, 50, 62.5, 75, 87.5, 100, 112.5, 125, 150, 200 };
        if (width < array_size(widths))
            defaults.set_width(widths[width]);
        return defaults;
    });
    auto resolved_features = features.value_or_lazy_evaluated([] {
        return Gfx::ShapeFeatures { { { 'c', 'l', 'i', 'g' }, 1 },
            { { 'k', 'e', 'r', 'n' }, 1 }, { { 'l', 'i', 'g', 'a' }, 1 } };
    });
    return face->font(point_size, resolved_variations, resolved_features);
}

void SystemFontProvider::for_each_typeface_with_family_name(FlyString const& family,
    Function<void(Gfx::Typeface const&)> callback)
{
    auto count = m_catalog->family_face_count(family.bytes_as_string_view());
    for (size_t index = 0; index < count; ++index) {
        auto entry = m_catalog->family_face_at(family.bytes_as_string_view(), index);
        if (entry.has_value())
            callback(*m_faces[entry->face_id - 1]);
    }
}

Optional<FlyString> SystemFontProvider::resolve_generic_family(StringView family, u16 weight, u8 slope)
{
    Vector<StringView> candidates;
    if (family == "monospace"sv)
        candidates = { "Noto Sans Mono"sv, "DejaVu Sans Mono"sv };
    else if (family == "serif"sv)
        candidates = { "Noto Serif"sv, "Noto Serif CJK SC"sv };
    else if (family == "cursive"sv)
        candidates = { "KaiTi"sv, "Noto Serif"sv };
    else
        candidates = { "HarmonyOS Sans"sv, "Noto Sans"sv, "Roboto"sv };
    for (auto name : candidates) {
        if (auto match = m_catalog->match_style(name, weight, Gfx::FontWidth::Normal, slope); match.has_value())
            return m_faces[match->face_id - 1]->family();
    }
    return {};
}

RefPtr<Gfx::Font> SystemFontProvider::get_font_for_code_point(u32 code_point, float point_size,
    u16 weight, u16 width, u8 slope, bool prefer_color_emoji)
{
    RefPtr<Gfx::Typeface> best;
    unsigned best_score = NumericLimits<unsigned>::max();
    for (auto const& face : m_faces) {
        if (!face->glyph_id_for_code_point(code_point))
            continue;
        auto family = face->family().bytes_as_string_view();
        auto emoji = family.contains("Emoji"sv);
        unsigned family_score = 3000;
        if (prefer_color_emoji && emoji)
            family_score = 0;
        else if (family == "HarmonyOS Sans SC"sv || family == "HarmonyOS Sans"sv)
            family_score = 1000;
        else if (family == "Noto Sans CJK SC"sv || family == "Noto Sans"sv)
            family_score = 2000;
        if (!prefer_color_emoji && emoji)
            family_score = 5000;
        auto score = family_score + abs(static_cast<int>(face->weight()) - weight)
            + 100 * abs(static_cast<int>(face->width()) - width)
            + 1000 * (face->slope() != slope);
        if (score < best_score || (score == best_score && best
                && family < best->family().bytes_as_string_view())) {
            best_score = score;
            best = face;
        }
    }
    if (!best)
        return nullptr;
    auto matched = get_font(best->family(), point_size, weight, width, slope);
    if (matched && matched->glyph_id_for_code_point(code_point))
        return matched;
    // Faces in one family can have different coverage. Keep the face whose
    // actual cmap was checked if the style matcher chose another subset.
    return best->font(point_size);
}

}
