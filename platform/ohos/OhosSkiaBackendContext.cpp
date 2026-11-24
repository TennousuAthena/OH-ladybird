// SPDX-License-Identifier: BSD-2-Clause
#include "OhosSkiaBackendContext.h"
#include "ServicePolicy.h"
#include "OhosSharedWindow.h"
#include "OhosSharedImageFrame.h"
#if __has_include(<Compositor/PaintingSurface.h>)
#    include <Compositor/PaintingSurface.h>
#else
#    include <LibGfx/PaintingSurface.h>
#endif
#include <LibCore/Timer.h>
#include <AK/ByteString.h>
#include <AK/NeverDestroyed.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <EGL/eglext_angle.h>
#include <core/SkCanvas.h>
#include <core/SkColorSpace.h>
#include <core/SkSurface.h>
#include <core/SkImage.h>
#include <gpu/ganesh/GrBackendSurface.h>
#include <gpu/ganesh/gl/GrGLBackendSurface.h>
#include <gpu/ganesh/GrDirectContext.h>
#include <gpu/ganesh/SkSurfaceGanesh.h>
#include <gpu/ganesh/gl/GrGLAssembleInterface.h>
#include <gpu/ganesh/gl/GrGLDirectContext.h>
#include <gpu/ganesh/gl/GrGLInterface.h>
#include <dlfcn.h>
#include <pthread.h>
#include <time.h>
#include <unistd.h>
#include <map>

namespace Gfx {
using namespace Ladybird::OHOS;

static uint64_t now_us()
{
    timespec value {};
    clock_gettime(CLOCK_MONOTONIC, &value);
    return static_cast<uint64_t>(value.tv_sec) * 1000000 + value.tv_nsec / 1000;
}

struct PaintingTiming {
    uint64_t start { 0 }, submits { 0 }, submit_us { 0 }, readbacks { 0 }, readback_us { 0 }, bytes { 0 };
    uint64_t gpu_surfaces { 0 }, cpu_surfaces { 0 }, switches { 0 }, failed_reads { 0 };
    unsigned reports { 0 };
};
static thread_local PaintingTiming s_timing;

static void report_timing_if_needed(uint64_t now)
{
    auto& t = s_timing;
    if (!t.start) t.start = now;
    if (now - t.start < 5000000 || t.reports >= 10) return;
    auto text = ByteString::formatted(
        "PERF SkiaGpu count={} elapsedUs={} submitTotalUs={} readbackCount={} readbackTotalUs={} bytes={} gpuSurfaces={} cpuSurfaces={} contextSwitches={} failedReads={}",
        t.submits, now - t.start, t.submit_us, t.readbacks, t.readback_us, t.bytes,
        t.gpu_surfaces, t.cpu_surfaces, t.switches, t.failed_reads);
    LadybirdReportPaintingDiagnostic(text.characters());
    auto reports = t.reports + 1;
    t = {};
    t.start = now;
    t.reports = reports;
}

void record_ohos_skia_surface(bool gpu)
{
    if (!LadybirdPaintingMetricsEnabled()) return;
    if (gpu) ++s_timing.gpu_surfaces;
    else ++s_timing.cpu_surfaces;
}

OhosSkiaReadbackTiming::OhosSkiaReadbackTiming(bool gpu, uint64_t bytes)
    : m_bytes(bytes)
{
    if (gpu && LadybirdPaintingMetricsEnabled() && s_timing.reports < 10) m_start = now_us();
}

OhosSkiaReadbackTiming::~OhosSkiaReadbackTiming()
{
    if (!m_start) return;
    auto now = now_us();
    ++s_timing.readbacks;
    s_timing.readback_us += now - m_start;
    s_timing.bytes += m_bytes;
    if (!m_success) ++s_timing.failed_reads;
    report_timing_if_needed(now);
}

// Use the same ANGLE-to-native-EGL driver family as WebGL. Bypassing ANGLE
// with a second system EGL context would invalidate its cached native binding.
// Resolve only the separately named packaged handles, avoiding Qt/system symbol
// interposition, and keep them for process lifetime (Skia stores the pointers).
struct NativeApi {
    void* egl { dlopen("libohangle-egl.so", RTLD_NOW | RTLD_LOCAL) };
    void* gles { dlopen("libohangle-gles.so", RTLD_NOW | RTLD_LOCAL) };
#define OHOS_EGL_PROC(name) decltype(&egl##name) name { egl ? reinterpret_cast<decltype(&egl##name)>(dlsym(egl, "egl" #name)) : nullptr }
    OHOS_EGL_PROC(GetPlatformDisplay);
    OHOS_EGL_PROC(Initialize);
    OHOS_EGL_PROC(BindAPI);
    OHOS_EGL_PROC(ChooseConfig);
    OHOS_EGL_PROC(CreatePbufferSurface);
    OHOS_EGL_PROC(CreateWindowSurface);
    OHOS_EGL_PROC(SwapBuffers);
    OHOS_EGL_PROC(CreateContext);
    OHOS_EGL_PROC(DestroyContext);
    OHOS_EGL_PROC(DestroySurface);
    OHOS_EGL_PROC(MakeCurrent);
    OHOS_EGL_PROC(GetCurrentContext);
    OHOS_EGL_PROC(GetCurrentDisplay);
    OHOS_EGL_PROC(GetCurrentSurface);
    OHOS_EGL_PROC(GetError);
    OHOS_EGL_PROC(GetProcAddress);
#undef OHOS_EGL_PROC
    bool valid() const
    {
        return egl && gles && GetPlatformDisplay && Initialize && BindAPI && ChooseConfig && CreatePbufferSurface
            && CreateContext && DestroyContext && DestroySurface && MakeCurrent && GetCurrentContext
            && GetCurrentDisplay && GetCurrentSurface && GetError && GetProcAddress;
    }
    static GrGLFuncPtr resolve(void* opaque, char const name[])
    {
        auto& api = *static_cast<NativeApi*>(opaque);
        if (auto pointer = dlsym(api.gles, name)) return reinterpret_cast<GrGLFuncPtr>(pointer);
        return reinterpret_cast<GrGLFuncPtr>(api.GetProcAddress(name));
    }
};

class OhosSkiaBackendContext final : public SkiaBackendContext {
public:
    OhosSkiaBackendContext(NativeApi& api, EGLDisplay display, EGLConfig config, EGLSurface surface, EGLContext egl_context, sk_sp<GrDirectContext> context)
        : m_api(api), m_display(display), m_config(config), m_surface(surface), m_egl_context(egl_context), m_context(move(context)), m_thread(pthread_self())
    { }

    ~OhosSkiaBackendContext() override
    {
        if (m_window_cleanup) { m_window_cleanup->stop(); m_window_cleanup = nullptr; }
        if (!make_current()) m_context->abandonContext();
        for (auto const& [_, entry] : m_windows)
            Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, entry.surface) == EGL_TRUE);
        m_windows.clear();
        m_context.reset();
        if (m_api.GetCurrentContext() == m_egl_context)
            m_api.MakeCurrent(m_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        auto context_destroyed = m_api.DestroyContext(m_display, m_egl_context) == EGL_TRUE;
        auto surface_destroyed = m_api.DestroySurface(m_display, m_surface) == EGL_TRUE;
        if (LadybirdPaintingMetricsEnabled()) {
            LadybirdReportPaintingDiagnostic(context_destroyed && surface_destroyed
                ? "SkiaGpu lifecycleDestroy=PASS" : "SkiaGpu lifecycleDestroy=FAIL");
        }
        // The default EGLDisplay is also used by Qt / ANGLE. Do not terminate it.
    }

    GrDirectContext* sk_context() const override
    {
        if (!make_current()) fail_runtime("EGL-make-current");
        if (LadybirdPageGpuFault() == 2 && now_us() - m_created_us >= 20000000) {
            m_context->abandonContext();
            fail_runtime("diagnostic-context-loss");
        }
        if (m_context->abandoned()) fail_runtime("Ganesh-context-lost");
        return m_context.get();
    }

    MetalContext& metal_context() override { VERIFY_NOT_REACHED(); }
    VulkanContext const& vulkan_context() override { VERIFY_NOT_REACHED(); }

    bool present_shared_window(PaintingSurface& source, std::shared_ptr<SharedNativeWindow> const& window)
    {
        // GPU initialization precedes the upstream event-loop setup. Start
        // cleanup only when an actual frame is handled by that existing loop.
        if (!m_window_cleanup) {
            m_window_cleanup = Core::Timer::create_repeating(AK::Duration::from_milliseconds(1000), [this] { retire_shared_windows(); });
            m_window_cleanup->start();
        }
        auto* context = sk_context();
        retire_shared_windows();
        if (!m_api.CreateWindowSurface || !m_api.SwapBuffers || !window || window->retired.load()
            || source.size().width() != window->width || source.size().height() != window->height) return false;
        auto found = m_windows.find(window.get());
        if (found == m_windows.end()) {
            // NativeWindow belongs to the authenticated UI's NativeImage queue.
            // All graphics operations remain on this existing ANGLE thread.
            static void* library = dlopen("libnative_window.so", RTLD_NOW | RTLD_LOCAL);
            static auto option = library ? reinterpret_cast<decltype(&OH_NativeWindow_NativeWindowHandleOpt)>(dlsym(library, "OH_NativeWindow_NativeWindowHandleOpt")) : nullptr;
            if (!option || option(window->window, SET_BUFFER_GEOMETRY, window->width, window->height)
                || option(window->window, SET_FORMAT, 12 /* NATIVEBUFFER_PIXEL_FMT_RGBA_8888 */)
                || option(window->window, SET_TIMEOUT, 1000)) return sharing_failure("native-window-configuration");
            auto surface = m_api.CreateWindowSurface(m_display, m_config, reinterpret_cast<EGLNativeWindowType>(window->window), nullptr);
            if (surface == EGL_NO_SURFACE) return sharing_failure("ANGLE-window-surface");
            found = m_windows.emplace(window.get(), WindowEntry { window, surface }).first;
            Ladybird::OHOS::shared_producer_surface_created();
        }
        auto image = source.sk_surface().makeImageSnapshot();
        if (!image) return sharing_failure("Skia-image-snapshot");
        auto target_surface = found->second.surface;
        if (!m_api.MakeCurrent(m_display, target_surface, target_surface, m_egl_context))
            return sharing_failure("ANGLE-window-make-current");
        context->resetContext();
        bool success = false;
        {
            GrGLFramebufferInfo framebuffer { 0, 0x8058 /* GL_RGBA8 */ };
            auto target = GrBackendRenderTargets::MakeGL(window->width, window->height, 0, 0, framebuffer);
            auto output = SkSurfaces::WrapBackendRenderTarget(context, target, kBottomLeft_GrSurfaceOrigin,
                kRGBA_8888_SkColorType, SkColorSpace::MakeSRGB(), nullptr);
            if (output) {
                output->getCanvas()->clear(SK_ColorTRANSPARENT);
                output->getCanvas()->drawImage(image, 0, 0);
                // eglSwapBuffers publishes a native queue fence; NativeImage
                // waits that fence before sampling, so no second CPU wait.
                context->flushAndSubmit(output.get(), GrSyncCpu::kNo);
                success = m_api.SwapBuffers(m_display, target_surface) == EGL_TRUE;
            }
        }
        image.reset();
        if (!make_current()) fail_runtime("shared-window-restore-context");
        context->resetContext();
        if (!success) return window->retired.load() ? false : sharing_failure("Skia-window-submit");
        if (LadybirdPaintingMetricsEnabled() && ++m_shared_frames <= 5) {
            auto detail = ByteString::formatted("SkiaGpu imageSharing=produced frame={} width={} height={} bitmapReadbackBytes=0", m_shared_frames, window->width, window->height);
            LadybirdReportPaintingDiagnostic(detail.characters());
        }
        return true;
    }

#if !__has_include(<Compositor/SkiaBackendContext.h>)
protected:
    void flush_and_submit_impl(SkSurface* surface) override
    {
        auto* context = sk_context();
        if (!context) return;
        bool measure = LadybirdPaintingMetricsEnabled() && s_timing.reports < 10;
        auto start = measure ? now_us() : 0;
        context->flush(surface);
        auto* frame = current_shared_image_frame();
        auto window = frame && &frame->surface->sk_surface() == surface && LadybirdGpuImageSharingActive()
            ? find_shared_window(frame->context, frame->bitmap) : nullptr;
        // Unregistered/offscreen surfaces and the off baseline keep their
        // original synchronous submit. A failed shared publication still
        // performs the original readPixels, which waits for its own pixels.
        context->submit(window && !window->retired.load() ? GrSyncCpu::kNo : GrSyncCpu::kYes);
        if (context->abandoned()) fail_runtime("Ganesh-submit-context-lost");
        if (measure) {
            ++s_timing.submits;
            s_timing.submit_us += now_us() - start;
            report_timing_if_needed(now_us());
        }
    }

    void flush_and_submit_async_impl(SkSurface* surface, Function<void()>&& callback) override
    {
        // This first adapter deliberately completes before publishing the CPU
        // bitmap. Async fences / image sharing have their own future switch.
        flush_and_submit_impl(surface);
        callback();
    }
#endif

private:
    void retire_shared_windows()
    {
        auto previous_display = m_api.GetCurrentDisplay();
        auto previous_context = m_api.GetCurrentContext();
        auto previous_draw = m_api.GetCurrentSurface(EGL_DRAW);
        auto previous_read = m_api.GetCurrentSurface(EGL_READ);
        bool bound = false;
        for (auto it = m_windows.begin(); it != m_windows.end();) {
            if (!it->second.window->retired.load()) { ++it; continue; }
            if (!bound) { if (!make_current()) fail_runtime("shared-window-retirement-context"); bound = true; }
            Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, it->second.surface) == EGL_TRUE);
            it = m_windows.erase(it);
        }
        if (bound && (previous_context != m_egl_context || previous_draw != m_surface || previous_read != m_surface)) {
            auto restore_display = previous_display == EGL_NO_DISPLAY ? m_display : previous_display;
            if (!m_api.MakeCurrent(restore_display, previous_draw, previous_read, previous_context))
                fail_runtime("shared-window-retirement-restore-context");
        }
    }
    bool sharing_failure(char const* reason)
    {
        // A failed publication falls back to the existing fresh bitmap flush.
        // The UI queries per-buffer metadata before choosing its display path.
        LadybirdDisableGpuImageSharing();
        auto detail = ByteString::formatted("SkiaGpu imageSharing=fallback reason={} savedSettingUnchanged=true", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
        return false;
    }
    [[noreturn]] void fail_runtime(char const* reason) const
    {
        auto detail = ByteString::formatted("SkiaGpu fallback=cpu reason={} reconnect=required", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
        // Live Ganesh surfaces cannot be transferred to a fresh context. Stop
        // only this helper; upstream reconnects WebContent and replays its view
        // state. The OHOS bridge launches its replacement with CPU painting.
        // Avoid destruction or any further commands through the lost context.
        _exit(70);
    }
    bool make_current() const
    {
        if (!pthread_equal(m_thread, pthread_self())) return false;
        if (m_api.GetCurrentContext() == m_egl_context && m_api.GetCurrentDisplay() == m_display
            && m_api.GetCurrentSurface(EGL_DRAW) == m_surface) return true;
        auto success = m_api.MakeCurrent(m_display, m_surface, m_surface, m_egl_context) == EGL_TRUE;
        if (success && LadybirdPaintingMetricsEnabled()) ++s_timing.switches;
        return success;
    }
    NativeApi& m_api;
    EGLDisplay m_display;
    EGLConfig m_config;
    EGLSurface m_surface;
    EGLContext m_egl_context;
    sk_sp<GrDirectContext> m_context;
    pthread_t m_thread;
    uint64_t m_created_us { now_us() };
    struct WindowEntry { std::shared_ptr<SharedNativeWindow> window; EGLSurface surface; };
    std::map<SharedNativeWindow*, WindowEntry> m_windows;
    uint64_t m_shared_frames { 0 };
    RefPtr<Core::Timer> m_window_cleanup;
};

bool present_ohos_skia_shared_window(PaintingSurface& surface, std::shared_ptr<SharedNativeWindow> const& window)
{
    auto context = surface.skia_backend_context();
    auto* ohos = context ? dynamic_cast<OhosSkiaBackendContext*>(context.ptr()) : nullptr;
    return ohos && ohos->present_shared_window(surface, window);
}

RefPtr<SkiaBackendContext> create_ohos_skia_backend()
{
    if (!LadybirdPageGpuPaintingActive()) return {};
    static NeverDestroyed<NativeApi> storage;
    auto& api = *storage;
    auto failed = [](char const* reason) -> RefPtr<SkiaBackendContext> {
        LadybirdReportPaintingDiagnostic(reason);
        return {};
    };
    if (LadybirdPageGpuFault() == 1)
        return failed("SkiaGpu fallback=cpu reason=diagnostic-initialization-failure");
    if (!api.valid()) return failed("SkiaGpu fallback=cpu reason=ANGLE-EGL-GLES-load");
    EGLAttrib display_attributes[] { EGL_PLATFORM_ANGLE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_TYPE_OPENGLES_ANGLE,
        EGL_PLATFORM_ANGLE_DEVICE_TYPE_ANGLE, EGL_PLATFORM_ANGLE_DEVICE_TYPE_EGL_ANGLE, EGL_NONE };
    auto display = api.GetPlatformDisplay(EGL_PLATFORM_ANGLE_ANGLE, reinterpret_cast<void*>(EGL_DEFAULT_DISPLAY), display_attributes);
    EGLint major = 0, minor = 0;
    if (display == EGL_NO_DISPLAY || !api.Initialize(display, &major, &minor) || !api.BindAPI(EGL_OPENGL_ES_API))
        return failed("SkiaGpu fallback=cpu reason=EGL-initialize");
    EGLConfig config {};
    EGLSurface surface = EGL_NO_SURFACE;
    EGLContext egl_context = EGL_NO_CONTEXT;
    int client_version = 3;
    for (; client_version >= 2; --client_version) {
        EGLint attributes[] { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT | (LadybirdGpuImageSharingActive() ? EGL_WINDOW_BIT : 0), EGL_RENDERABLE_TYPE, client_version == 3 ? 0x0040 /* EGL_OPENGL_ES3_BIT */ : EGL_OPENGL_ES2_BIT,
            EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE };
        EGLint count = 0;
        if (!api.ChooseConfig(display, attributes, &config, 1, &count) || count != 1) continue;
        EGLint pbuffer[] { EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE };
        surface = api.CreatePbufferSurface(display, config, pbuffer);
        if (surface == EGL_NO_SURFACE) continue;
        EGLint context_attributes[] { EGL_CONTEXT_CLIENT_VERSION, client_version, EGL_NONE };
        egl_context = api.CreateContext(display, config, EGL_NO_CONTEXT, context_attributes);
        if (egl_context != EGL_NO_CONTEXT) break;
        api.DestroySurface(display, surface);
        surface = EGL_NO_SURFACE;
    }
    if (egl_context == EGL_NO_CONTEXT) return failed("SkiaGpu fallback=cpu reason=EGL-context");
    auto release = [&] {
        api.MakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        api.DestroyContext(display, egl_context);
        api.DestroySurface(display, surface);
    };
    if (!api.MakeCurrent(display, surface, surface, egl_context)) {
        release();
        return failed("SkiaGpu fallback=cpu reason=EGL-make-current");
    }
    auto interface = GrGLMakeAssembledGLESInterface(&api, NativeApi::resolve);
    auto context = interface ? GrDirectContexts::MakeGL(interface) : nullptr;
    if (!context) {
        release();
        return failed("SkiaGpu fallback=cpu reason=Ganesh-context");
    }
    context->setResourceCacheLimit(256 * 1024 * 1024);

    // A genuine GPU render target, colour readback, and release check at context
    // creation. Keep the sample tiny and use no diagnostic file in production.
    bool self_check = false;
    {
        auto info = SkImageInfo::Make(16, 16, kBGRA_8888_SkColorType, kPremul_SkAlphaType, SkColorSpace::MakeSRGB());
        auto check = SkSurfaces::RenderTarget(context.get(), skgpu::Budgeted::kNo, info);
        if (check) {
            check->getCanvas()->clear(SkColorSetARGB(255, 17, 83, 149));
            context->flushAndSubmit(check.get(), GrSyncCpu::kYes);
            uint32_t pixels[256] {};
            self_check = check->readPixels(info, pixels, 16 * 4, 0, 0)
                && pixels[0] == 0xff115395 && pixels[255] == 0xff115395;
        }
    }
    if (!self_check) {
        context.reset();
        release();
        return failed("SkiaGpu fallback=cpu reason=GPU-pixel-self-check");
    }
    using GetString = unsigned char const* (*)(unsigned);
    auto get_string = reinterpret_cast<GetString>(NativeApi::resolve(&api, "glGetString"));
    auto renderer = get_string ? reinterpret_cast<char const*>(get_string(0x1f01 /* GL_RENDERER */)) : "unknown";
    auto text = ByteString::formatted("SkiaGpu backend=GLES loader=ANGLE-native-EGL clientVersion={} renderer={} pixelSelfCheck=PASS", client_version, renderer ? renderer : "unknown");
    LadybirdReportPaintingDiagnostic(text.characters());
    RefPtr<SkiaBackendContext> result = adopt_ref(*new OhosSkiaBackendContext(api, display, config, surface, egl_context, move(context)));
    static thread_local bool lifecycle_checked = false;
    if (LadybirdPaintingMetricsEnabled() && !lifecycle_checked) {
        lifecycle_checked = true;
        auto temporary = create_ohos_skia_backend();
        auto created = temporary != nullptr;
        temporary = nullptr;
        auto rebound = result->sk_context() != nullptr;
        LadybirdReportPaintingDiagnostic(created && rebound
            ? "SkiaGpu lifecycleCreateRenderRebind=PASS" : "SkiaGpu lifecycleCreateRenderRebind=FAIL");
    }
    return result;
}
}
