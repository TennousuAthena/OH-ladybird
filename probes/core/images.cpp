#include <AK/MemoryStream.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/ImageFormats/BMPWriter.h>
#include <LibGfx/ImageFormats/ImageDecoder.h>
#include <LibGfx/ImageFormats/JPEGWriter.h>
#include <LibGfx/ImageFormats/PNGWriter.h>
#include <LibGfx/ImageFormats/WebPWriter.h>
#include <stdio.h>
#include <string.h>
#include "image-probe-fixtures.h"

static char s_details[512] = "Not run";
extern "C" unsigned int ohos_image_probe();
extern "C" char const* ohos_image_probe_details();
extern "C" char const* ohos_image_probe_details() { return s_details; }

static void checkpoint(char const* text)
{
    snprintf(s_details, sizeof(s_details), "%s", text);
    fprintf(stderr, "OHLadybird.ImageProbe %s\n", text);
}

static ErrorOr<NonnullRefPtr<Gfx::Bitmap>> decode_frame(ReadonlyBytes bytes, Gfx::IntSize expected)
{
    auto decoder = TRY(Gfx::ImageDecoder::try_create_for_raw_bytes(bytes));
    if (!decoder || decoder->size() != expected || decoder->frame_count() == 0)
        return Error::from_string_literal("Image dimensions/frame metadata mismatch");
    auto frame = TRY(decoder->frame(0));
    if (frame.image->size() != expected)
        return Error::from_string_literal("Decoded frame dimensions mismatch");
    return frame.image;
}

static ErrorOr<unsigned int> run_checks()
{
    auto bitmap = TRY(Gfx::Bitmap::create(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Unpremultiplied, { 8, 8 }));
    for (int y = 0; y < 8; ++y)
        for (int x = 0; x < 8; ++x)
            bitmap->set_pixel(x, y, { 255, 0, 0, 255 });
    auto matches_pixels = [&](Gfx::Bitmap const& decoded) {
        for (int y = 0; y < 8; ++y)
            for (int x = 0; x < 8; ++x)
                if (bitmap->get_pixel(x, y) != decoded.get_pixel(x, y))
                    return false;
        return true;
    };
    checkpoint("Full LibImageDecoders: actual PNG/BMP lossless round trips");
    auto png = TRY(Gfx::PNGWriter::encode(*bitmap));
    auto png_bitmap = TRY(decode_frame(png.bytes(), bitmap->size()));
    auto bmp = TRY(Gfx::BMPWriter::encode(*bitmap));
    auto bmp_bitmap = TRY(decode_frame(bmp.bytes(), bitmap->size()));
    if (!matches_pixels(*png_bitmap) || !matches_pixels(*bmp_bitmap))
        return 1;

    checkpoint("Actual JPEG and WebP writers/decoders");
    AllocatingMemoryStream jpeg_stream;
    TRY(Gfx::JPEGWriter::encode(jpeg_stream, *bitmap));
    auto jpeg = TRY(jpeg_stream.read_until_eof());
    auto jpeg_bitmap = TRY(decode_frame(jpeg.bytes(), bitmap->size()));
    auto jpeg_red = jpeg_bitmap->get_pixel(4, 4);
    if (jpeg_red.red() < 245 || jpeg_red.green() > 10 || jpeg_red.blue() > 10)
        return 2;
    AllocatingMemoryStream webp_stream;
    TRY(Gfx::WebPWriter::encode(webp_stream, *bitmap));
    auto webp = TRY(webp_stream.read_until_eof());
    auto webp_bitmap = TRY(decode_frame(webp.bytes(), bitmap->size()));
    if (!matches_pixels(*webp_bitmap))
        return 3;
    auto alpha = TRY(decode_frame(fixture_webp_alpha, { 1, 1 }));
    if (alpha->alpha_type() != Gfx::AlphaType::Unpremultiplied
        || alpha->get_pixel(0, 0) != Gfx::Color(255, 255, 255, 128))
        return 4;

    checkpoint("GIF/Wuffs and APNG frame pixels/duration");
    (void)TRY(decode_frame(fixture_gif, { 1, 1 }));
    auto apng = TRY(Gfx::ImageDecoder::try_create_for_raw_bytes(fixture_apng));
    if (!apng || apng->size() != Gfx::IntSize(128, 64) || apng->frame_count() != 1)
        return 5;
    auto apng_frame = TRY(apng->frame(0));
    if (apng_frame.duration != 1000
        || apng_frame.image->get_pixel(64, 32) != Gfx::Color(117, 252, 76))
        return 6;

    checkpoint("Actual AVIF/dav1d and Rust JPEG XL decode");
    auto avif = TRY(decode_frame(fixture_avif, { 1, 1 }));
    auto white = avif->get_pixel(0, 0);
    if (white.red() < 250 || white.green() < 250 || white.blue() < 250 || white.alpha() != 255)
        return 7;
    (void)TRY(decode_frame(fixture_jxl, { 128, 128 }));

    checkpoint("Malformed image input rejection");
    auto invalid = Gfx::ImageDecoder::try_create_for_raw_bytes("not-an-image"sv.bytes());
    if (!invalid.is_error() && invalid.value())
        return 8;
    return 0;
}

extern "C" unsigned int ohos_image_probe()
{
    auto result = run_checks();
    if (result.is_error()) {
        auto const& error = result.error();
        snprintf(s_details, sizeof(s_details), "FAIL: %s (errno=%d)",
            error.is_errno() ? strerror(error.code()) : error.string_literal().characters_without_null_termination(),
            error.is_errno() ? error.code() : 0);
        fprintf(stderr, "OHLadybird.ImageProbe %s\n", s_details);
        return 99;
    }
    if (result.value() == 0)
        checkpoint("PASS: PNG/BMP/JPEG/WebP/GIF/APNG/AVIF/JPEG XL and malformed image rejection");
    return result.value();
}
