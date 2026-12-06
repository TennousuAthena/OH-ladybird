// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <cstdint>
namespace Gfx { class PaintingSurface; }
namespace Ladybird::OHOS {
// Lexically associates only the published surface flush with its context ID and
// painted viewport extent. Canvas and offscreen flushes keep their behavior.
class SharedImageFrame final {
public:
    SharedImageFrame(uint64_t context, int32_t bitmap, int32_t painted_width, int32_t painted_height, Gfx::PaintingSurface&);
    ~SharedImageFrame();
    uint64_t context;
    int32_t bitmap;
    int32_t painted_width;
    int32_t painted_height;
    Gfx::PaintingSurface* surface;
    bool presented_directly { false };
private:
    SharedImageFrame* m_previous;
};
SharedImageFrame const* current_shared_image_frame();
bool try_present_shared_image(Gfx::PaintingSurface&);
}
