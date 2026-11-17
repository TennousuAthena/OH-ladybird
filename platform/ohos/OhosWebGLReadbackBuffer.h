// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/Vector.h>
#include <LibGfx/Bitmap.h>
#include <cstring>

namespace OHLadybird {

// The caller owns GL framebuffer/pack state. This OHOS adapter owns only CPU
// storage and row orientation; a disabled optimization follows the old path.
class OhosWebGLReadbackBuffer {
public:
    template<typename ReadPixels>
    NonnullRefPtr<Gfx::Bitmap> read(Gfx::IntSize size, bool batched, ReadPixels&& read_pixels)
    {
        RefPtr<Gfx::Bitmap> bitmap;
        if (batched) {
            if (!m_bitmap || m_bitmap->size() != size) {
                m_bitmap = MUST(Gfx::Bitmap::create(Gfx::BitmapFormat::RGBA8888, Gfx::AlphaType::Premultiplied, size));
                m_row.resize(m_bitmap->pitch());
            }
            bitmap = m_bitmap;
            VERIFY(bitmap->pitch() == static_cast<size_t>(size.width()) * 4);
            read_pixels(0, size.height(), bitmap->scanline_u8(0));
            for (int top_y = 0; top_y < size.height() / 2; ++top_y) {
                auto* top = bitmap->scanline_u8(top_y);
                auto* bottom = bitmap->scanline_u8(size.height() - top_y - 1);
                memcpy(m_row.data(), top, bitmap->pitch());
                memcpy(top, bottom, bitmap->pitch());
                memcpy(bottom, m_row.data(), bitmap->pitch());
            }
        } else {
            bitmap = MUST(Gfx::Bitmap::create(Gfx::BitmapFormat::RGBA8888, Gfx::AlphaType::Premultiplied, size));
            for (int source_y = 0; source_y < size.height(); ++source_y)
                read_pixels(source_y, 1, bitmap->scanline_u8(size.height() - source_y - 1));
        }
        return bitmap.release_nonnull();
    }

private:
    RefPtr<Gfx::Bitmap> m_bitmap;
    Vector<u8> m_row;
};

}
