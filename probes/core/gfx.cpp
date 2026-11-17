#include <AK/ByteBuffer.h>
#include <AK/MemoryStream.h>
#include <AK/Utf16String.h>
#include <LibCompress/Brotli.h>
#include <LibCompress/Zlib.h>
#include <LibCore/MappedFile.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/Font/Font.h>
#include <LibGfx/Font/TypefaceSkia.h>
#include <LibGfx/ImageFormats/PNGWriter.h>
#include <LibGfx/PainterSkia.h>
#include <LibGfx/ShareableBitmap.h>
#include <LibGfx/TextLayout.h>
#include <LibIPC/Decoder.h>
#include <LibIPC/Encoder.h>
#include <LibIPC/Message.h>
#include <codec/SkCodec.h>
#include <core/SkCanvas.h>
#include <core/SkData.h>
#include <core/SkFont.h>
#include <core/SkPaint.h>
#include <stdio.h>
#include <string.h>

static char s_details[512] = "Not run";
static RefPtr<Gfx::Font> s_chinese_font;

extern "C" unsigned int ohos_gfx_probe();
extern "C" char const* ohos_gfx_probe_details();
extern "C" unsigned int ohos_gfx_render(void*, size_t, unsigned int, unsigned int, size_t, unsigned int);
extern "C" char const* ohos_gfx_probe_details() { return s_details; }

static void checkpoint(char const* message)
{
    snprintf(s_details, sizeof(s_details), "%s", message);
    fprintf(stderr, "OHLadybird.GfxProbe %s\n", message);
}

static ErrorOr<unsigned int> run_checks()
{
    checkpoint("Actual LibCompress zlib/Brotli UTF-8 round trips");
    auto text = "Ladybird OHOS 中文压缩数据 0123456789"sv.bytes();
    auto zlib = TRY(Compress::ZlibCompressor::compress_all(text));
    auto zlib_decoded = TRY(Compress::ZlibDecompressor::decompress_all(zlib.bytes()));
    auto brotli = TRY(Compress::BrotliCompressor::compress_all(text));
    auto brotli_decoded = TRY(Compress::BrotliDecompressor::decompress_all(brotli.bytes()));
    if (zlib_decoded.bytes() != text || brotli_decoded.bytes() != text)
        return 1;

    checkpoint("Actual Skia CPU surface / BGRA / alpha blending");
    auto bitmap = TRY(Gfx::Bitmap::create_shareable(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Premultiplied, { 64, 48 }));
    auto surface = Gfx::PaintingSurface::wrap_bitmap(*bitmap);
    Gfx::PainterSkia painter(surface);
    painter.clear_rect({ 0, 0, 64, 48 }, Gfx::Color::White);
    painter.fill_rect({ 0, 0, 16, 16 }, Gfx::Color::Red);
    painter.fill_rect({ 16, 0, 16, 16 }, Gfx::Color::Green);
    painter.fill_rect({ 32, 0, 16, 16 }, Gfx::Color::Blue);
    painter.fill_rect({ 0, 24, 16, 16 }, { 255, 0, 0, 128 });
    surface->flush();
    if (bitmap->get_pixel(8, 8) != Gfx::Color::Red
        || bitmap->get_pixel(24, 8) != Gfx::Color::Green
        || bitmap->get_pixel(40, 8) != Gfx::Color::Blue)
        return 2;
    auto blend = bitmap->get_pixel(8, 32);
    if (blend.red() != 255 || blend.green() < 126 || blend.green() > 128
        || blend.blue() != blend.green() || blend.alpha() != 255)
        return 3;

    checkpoint("LibGfx PNG writer / Skia PNG decoder / exact opaque pixels");
    auto png = TRY(Gfx::PNGWriter::encode(*bitmap));
    auto codec = SkCodec::MakeFromData(SkData::MakeWithCopy(png.data(), png.size()));
    if (!codec || codec->dimensions().width() != 64 || codec->dimensions().height() != 48)
        return 4;
    auto decoded = TRY(Gfx::Bitmap::create(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Premultiplied, { 64, 48 }));
    auto info = SkImageInfo::Make(64, 48, kBGRA_8888_SkColorType, kPremul_SkAlphaType);
    if (codec->getPixels(info, decoded->scanline_u8(0), decoded->pitch()) != SkCodec::kSuccess
        || memcmp(decoded->scanline_u8(0), bitmap->scanline_u8(0), bitmap->data_size()) != 0)
        return 5;

    checkpoint("ShareableBitmap real FD serialization / shared mutation (same process)");
    IPC::MessageBuffer message;
    IPC::Encoder encoder(message);
    TRY(encoder.encode(bitmap->to_shareable_bitmap()));
    FixedMemoryStream stream(message.data());
    Queue<IPC::Attachment> attachments;
    for (auto& attachment : message.take_attachments())
        attachments.enqueue(move(attachment));
    IPC::Decoder decoder(stream, attachments);
    auto shared = TRY(decoder.decode<Gfx::ShareableBitmap>());
    if (!shared.is_valid() || shared.bitmap()->size() != bitmap->size()
        || shared.bitmap()->get_pixel(8, 8) != Gfx::Color::Red)
        return 6;
    shared.bitmap()->set_pixel(1, 1, Gfx::Color::Blue);
    if (bitmap->get_pixel(1, 1) != Gfx::Color::Blue)
        return 7;

    checkpoint("OHOS system font file / FreeType / Chinese glyphs / HarfBuzz shaping");
    auto mapped = TRY(Core::MappedFile::map("/system/fonts/HarmonyOS_Sans_SC.ttf"sv));
    auto backing = make_ref_counted<Gfx::Typeface::FontDataBacking>(move(mapped));
    auto bytes = backing->storage.get<NonnullOwnPtr<Core::MappedFile>>()->bytes();
    auto typeface = TRY(Gfx::TypefaceSkia::load_from_buffer(bytes, 0, backing));
    if (!typeface->glyph_id_for_code_point(U'中') || !typeface->glyph_id_for_code_point(U'文'))
        return 8;
    auto font = typeface->font(24, {});
    auto utf16 = Utf16String::from_utf8("中文绘图 Ladybird"sv);
    auto run = Gfx::shape_text({ 0, 0 }, 0, 0, utf16.utf16_view(), *font, Gfx::GlyphRun::TextType::Ltr);
    if (run->glyphs().size() < 4 || run->width() <= 0)
        return 9;
    for (auto const& glyph : run->glyphs()) {
        if (glyph.glyph_id == 0)
            return 10;
    }
    SkPaint ink;
    ink.setColor(SK_ColorBLACK);
    auto skfont = font->skia_font(1);
    constexpr char chinese[] = "中文";
    surface->canvas().drawSimpleText(chinese, sizeof(chinese) - 1, SkTextEncoding::kUTF8, 0, 44, skfont, ink);
    surface->flush();
    unsigned int ink_pixels = 0;
    for (int y = 24; y < 48; ++y) {
        for (int x = 0; x < 64; ++x) {
            auto pixel = bitmap->get_pixel(x, y);
            if (pixel.red() < 16 && pixel.green() < 16 && pixel.blue() < 16)
                ++ink_pixels;
        }
    }
    if (ink_pixels == 0)
        return 11;
    if (ohos_gfx_render(nullptr, 0, 1, 1, 4, 0) != 1
        || ohos_gfx_render(bitmap->scanline_u8(0), 1, 64, 48, bitmap->pitch(), 0) != 1
        || ohos_gfx_render(bitmap->scanline_u8(0), bitmap->data_size(), 64, 48, 4, 0) != 1)
        return 12;
    fprintf(stderr, "OHLadybird.GfxProbe Chinese glyph ink pixels=%u; invalid backing/stride rejected\n", ink_pixels);
    s_chinese_font = font;
    return 0;
}

extern "C" unsigned int ohos_gfx_probe()
{
    auto result = run_checks();
    if (result.is_error()) {
        auto const& error = result.error();
        snprintf(s_details, sizeof(s_details), "FAIL: %s (errno=%d)",
            error.is_errno() ? strerror(error.code()) : error.string_literal().characters_without_null_termination(),
            error.is_errno() ? error.code() : 0);
        fprintf(stderr, "OHLadybird.GfxProbe %s\n", s_details);
        return 99;
    }
    if (result.value() == 0)
        checkpoint("PASS: compression / Skia CPU / BGRA alpha / PNG / shared bitmap / Chinese FreeType+HarfBuzz");
    return result.value();
}

extern "C" unsigned int ohos_gfx_render(void* data, size_t bytes, unsigned int width,
    unsigned int height, size_t stride, unsigned int frame)
{
    if (!data || width == 0 || height == 0 || width > 4096 || height > 4096
        || stride < width * 4 || stride > 4096 * 4 || bytes < stride * height)
        return 1;
    auto wrapper = Gfx::Bitmap::create_wrapper(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Premultiplied, { static_cast<int>(width), static_cast<int>(height) }, stride, data);
    if (wrapper.is_error())
        return 2;
    auto surface = Gfx::PaintingSurface::wrap_bitmap(*wrapper.value());
    Gfx::PainterSkia painter(surface);
    painter.clear_rect({ 0, 0, static_cast<float>(width), static_cast<float>(height) }, Gfx::Color::White);
    Gfx::Color colors[] { Gfx::Color::Red, Gfx::Color::Green, Gfx::Color::Blue, { 255, 180, 0 } };
    auto band_width = static_cast<float>(width) / 4;
    for (unsigned int i = 0; i < 4; ++i)
        painter.fill_rect({ i * band_width, 0, band_width, height / 3.0f }, colors[i]);
    painter.fill_rect({ static_cast<float>(16 + frame % (width > 64 ? width - 64 : 1)),
        static_cast<float>(height > 48 ? height - 48 : 0), 32, 32 }, { 0, 107, 118 });
    if (s_chinese_font) {
        SkPaint ink;
        ink.setColor(SK_ColorBLACK);
        auto skfont = s_chinese_font->skia_font(1);
        constexpr char label[] = "LibGfx + Skia 实际 CPU 绘图";
        surface->canvas().drawSimpleText(label, sizeof(label) - 1, SkTextEncoding::kUTF8,
            16, height / 3.0f + 140, skfont, ink);
    }
    surface->flush();
    return 0;
}
