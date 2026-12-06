// SPDX-License-Identifier: BSD-2-Clause
#include "OhosSharedImageFrame.h"
#include "OhosSkiaBackendContext.h"
#include "OhosSharedWindow.h"
#include "ServicePolicy.h"
#if __has_include(<Compositor/PaintingSurface.h>)
#    include <Compositor/PaintingSurface.h>
#else
#    include <LibGfx/PaintingSurface.h>
#endif

namespace Ladybird::OHOS {
static thread_local SharedImageFrame* s_frame { nullptr };
SharedImageFrame::SharedImageFrame(uint64_t context, int32_t bitmap, int32_t painted_width, int32_t painted_height, Gfx::PaintingSurface& surface)
    : context(context), bitmap(bitmap), painted_width(painted_width), painted_height(painted_height), surface(&surface), m_previous(s_frame)
{
    s_frame = this;
}
SharedImageFrame::~SharedImageFrame() { s_frame = m_previous; }
SharedImageFrame const* current_shared_image_frame() { return s_frame; }
bool try_present_shared_image(Gfx::PaintingSurface& surface)
{
    if (!s_frame || s_frame->surface != &surface) return false;
    // Direct page surfaces register once per context under slot 0.
    auto window = find_shared_window(s_frame->context, 0);
    bool shared = LadybirdGpuImageSharingActive() && window && !window->retired.load()
        && surface.skia_backend_context()
        && Gfx::present_ohos_skia_shared_window(surface, window, s_frame->painted_width, s_frame->painted_height);
    s_frame->presented_directly = shared;
    return shared;
}
}
