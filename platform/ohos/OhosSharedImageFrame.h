// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <cstdint>
namespace Gfx { class PaintingSurface; }
namespace Ladybird::OHOS {
// Lexically associates only the existing published surface flush with its
// existing context/bitmap IDs. Canvas and offscreen flushes keep their behavior.
class SharedImageFrame final {
public:
    SharedImageFrame(uint64_t context, int32_t bitmap, Gfx::PaintingSurface&);
    ~SharedImageFrame();
    uint64_t context;
    int32_t bitmap;
    Gfx::PaintingSurface* surface;
private:
    SharedImageFrame* m_previous;
};
SharedImageFrame const* current_shared_image_frame();
bool try_present_shared_image(Gfx::PaintingSurface&);
}
