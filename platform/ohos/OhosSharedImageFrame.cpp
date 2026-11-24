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
SharedImageFrame::SharedImageFrame(uint64_t context, int32_t bitmap, Gfx::PaintingSurface& surface)
    : context(context), bitmap(bitmap), surface(&surface), m_previous(s_frame)
{
    s_frame = this;
}
SharedImageFrame::~SharedImageFrame() { s_frame = m_previous; }
SharedImageFrame const* current_shared_image_frame() { return s_frame; }
bool try_present_shared_image(Gfx::PaintingSurface& surface)
{
    if (!s_frame || s_frame->surface != &surface) return false;
    auto window = find_shared_window(s_frame->context, s_frame->bitmap);
    bool shared = LadybirdGpuImageSharingActive() && window && !window->retired.load()
        && surface.skia_backend_context() && Gfx::present_ohos_skia_shared_window(surface, window);
    finish_shared_window_frame(window, shared);
    return shared;
}
}
