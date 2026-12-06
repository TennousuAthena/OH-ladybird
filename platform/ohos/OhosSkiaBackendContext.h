// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#if __has_include(<Compositor/SkiaBackendContext.h>)
#    include <Compositor/SkiaBackendContext.h>
#else
#    include <LibGfx/SkiaBackendContext.h>
#endif
#include <AK/RefPtr.h>
#include <cstdint>
#include <memory>
namespace Ladybird::OHOS { struct SharedNativeWindow; }

namespace Gfx {
RefPtr<SkiaBackendContext> create_ohos_skia_backend();
class PaintingSurface;
bool present_ohos_skia_shared_window(PaintingSurface&, std::shared_ptr<Ladybird::OHOS::SharedNativeWindow> const&,
    int32_t painted_width, int32_t painted_height);

// WebGL and Skia have separate ANGLE GL contexts in the Compositor.
// Restore the surface's context at the existing PaintingSurface entry points.
inline void bind_ohos_skia_surface(RefPtr<SkiaBackendContext> const& context)
{
    if (context) (void)context->sk_context();
}

void record_ohos_skia_surface(bool gpu);
class OhosSkiaReadbackTiming {
public:
    OhosSkiaReadbackTiming(bool gpu, uint64_t bytes);
    ~OhosSkiaReadbackTiming();
    void set_result(bool success) { m_success = success; }
private:
    uint64_t m_start { 0 };
    uint64_t m_bytes { 0 };
    bool m_success { true };
};
}
