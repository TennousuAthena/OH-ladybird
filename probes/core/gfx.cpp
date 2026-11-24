#include <AK/ByteBuffer.h>
#include <AK/MemoryStream.h>
#include <AK/Utf16String.h>
#include <brotli/decode.h>
#include <brotli/encode.h>
#include <zlib.h>
#include <LibCompress/Zlib.h>
#include <LibCore/MappedFile.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/Font/Font.h>
#include <Compositor/FontSkia.h>
#include <LibGfx/ImageFormats/PNGWriter.h>
#include <core/SkSurface.h>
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

static sk_sp<SkSurface> wrap_surface(Gfx::Bitmap& bitmap)
{
    auto info = SkImageInfo::Make(bitmap.width(), bitmap.height(), kBGRA_8888_SkColorType, kPremul_SkAlphaType);
    return SkSurfaces::WrapPixels(info, bitmap.scanline_u8(0), bitmap.pitch());
}

static void fill_rect(SkCanvas& canvas, SkRect bounds, SkColor color)
{
    SkPaint paint;
    paint.setColor(color);
    canvas.drawRect(bounds, paint);
}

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
    checkpoint("zlib and Brotli UTF-8 round trips");
    auto text = "Ladybird OHOS 中文压缩数据 0123456789"sv.bytes();
    auto compressed = TRY(ByteBuffer::create_uninitialized(compressBound(text.size())));
    uLongf length = compressed.size();
    if (compress(compressed.data(), &length, text.data(), text.size()) != Z_OK)
        return 1;
    auto zlib_decoded = TRY(Compress::ZlibDecompressor::decompress_all(compressed.bytes().trim(length)));
    auto brotli = TRY(ByteBuffer::create_uninitialized(BrotliEncoderMaxCompressedSize(text.size())));
    auto encoded_size = brotli.size();
    auto brotli_decoded = TRY(ByteBuffer::create_uninitialized(text.size()));
    auto decoded_size = brotli_decoded.size();
    if (!BrotliEncoderCompress(5, BROTLI_DEFAULT_WINDOW, BROTLI_MODE_TEXT, text.size(), text.data(), &encoded_size, brotli.data())
        || BrotliDecoderDecompress(encoded_size, brotli.data(), &decoded_size, brotli_decoded.data()) != BROTLI_DECODER_RESULT_SUCCESS
        || decoded_size != text.size() || brotli_decoded.bytes() != text || zlib_decoded.bytes() != text)
        return 1;

    checkpoint("Actual Skia CPU surface / BGRA / alpha blending");
    auto bitmap = TRY(Gfx::Bitmap::create_shareable(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Premultiplied, { 64, 48 }));
    auto surface = wrap_surface(*bitmap);
    if (!surface)
        return 2;
    auto& canvas = *surface->getCanvas();
    canvas.clear(SK_ColorWHITE);
    fill_rect(canvas, SkRect::MakeXYWH(0, 0, 16, 16), SK_ColorRED);
    fill_rect(canvas, SkRect::MakeXYWH(16, 0, 16, 16), Gfx::Color(Gfx::Color::Green).value());
    fill_rect(canvas, SkRect::MakeXYWH(32, 0, 16, 16), SK_ColorBLUE);
    fill_rect(canvas, SkRect::MakeXYWH(0, 24, 16, 16), SkColorSetARGB(128, 255, 0, 0));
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
    auto typeface = TRY(Gfx::Typeface::try_load_from_mapped_file(move(mapped)));
    if (!typeface->glyph_id_for_code_point(U'中') || !typeface->glyph_id_for_code_point(U'文'))
        return 8;
    auto font = typeface->font(24, {});
    auto utf16 = Utf16String::from_utf8("中文绘图 Ladybird"sv);
    if (Gfx::measure_text_width(utf16.utf16_view(), *font) <= 0)
        return 9;
    SkPaint ink;
    ink.setColor(SK_ColorBLACK);
    auto skfont = Compositor::skia_font(*font, 1);
    if (!skfont.has_value())
        return 10;
    constexpr char chinese[] = "中文";
    canvas.drawSimpleText(chinese, sizeof(chinese) - 1, SkTextEncoding::kUTF8, 0, 44, *skfont, ink);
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
    auto surface = wrap_surface(*wrapper.value());
    if (!surface)
        return 2;
    auto& canvas = *surface->getCanvas();
    canvas.clear(SK_ColorWHITE);
    SkColor colors[] { SK_ColorRED, Gfx::Color(Gfx::Color::Green).value(), SK_ColorBLUE, SkColorSetRGB(255, 180, 0) };
    auto band_width = static_cast<float>(width) / 4;
    for (unsigned int i = 0; i < 4; ++i)
        fill_rect(canvas, SkRect::MakeXYWH(i * band_width, 0, band_width, height / 3.0f), colors[i]);
    fill_rect(canvas, SkRect::MakeXYWH(16 + frame % (width > 64 ? width - 64 : 1), height > 48 ? height - 48 : 0, 32, 32), SkColorSetRGB(0, 107, 118));
    if (s_chinese_font) {
        SkPaint ink;
        ink.setColor(SK_ColorBLACK);
        auto skfont = Compositor::skia_font(*s_chinese_font, 1);
        if (!skfont.has_value())
            return 3;
        constexpr char label[] = "LibGfx + Skia 实际 CPU 绘图";
        canvas.drawSimpleText(label, sizeof(label) - 1, SkTextEncoding::kUTF8,
            16, height / 3.0f + 140, *skfont, ink);
    }
    return 0;
}
