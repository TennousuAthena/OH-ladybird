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
#include <GLES3/gl3.h>
#include <native_buffer/native_buffer.h>
#include <core/SkCanvas.h>
#include <core/SkColorSpace.h>
#include <core/SkPaint.h>
#include <core/SkSurface.h>
#include <gpu/ganesh/GrBackendSurface.h>
#include <gpu/ganesh/gl/GrGLBackendSurface.h>
#include <gpu/ganesh/GrDirectContext.h>
#include <gpu/ganesh/SkSurfaceGanesh.h>
#include <gpu/ganesh/gl/GrGLAssembleInterface.h>
#include <gpu/ganesh/gl/GrGLDirectContext.h>
#include <gpu/ganesh/gl/GrGLInterface.h>
#include <algorithm>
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
#define OHOS_EGL_PROC(name) decltype(&::egl##name) name { egl ? reinterpret_cast<decltype(&::egl##name)>(dlsym(egl, "egl" #name)) : nullptr }
    OHOS_EGL_PROC(GetPlatformDisplay);
    OHOS_EGL_PROC(Initialize);
    OHOS_EGL_PROC(BindAPI);
    OHOS_EGL_PROC(ChooseConfig);
    OHOS_EGL_PROC(CreatePbufferSurface);
    OHOS_EGL_PROC(CreateWindowSurface);
    OHOS_EGL_PROC(SwapBuffers);
    OHOS_EGL_PROC(SwapInterval);
    OHOS_EGL_PROC(QuerySurface);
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
#define OHOS_GL_PROC(name) decltype(&::gl##name) gl_##name { resolve_gl<decltype(&::gl##name)>("gl" #name) }
    template<typename Fn>
    Fn resolve_gl(char const* name) const
    {
        if (gles) {
            if (auto* p = dlsym(gles, name))
                return reinterpret_cast<Fn>(p);
        }
        return GetProcAddress ? reinterpret_cast<Fn>(GetProcAddress(name)) : nullptr;
    }
    OHOS_GL_PROC(CreateShader);
    OHOS_GL_PROC(ShaderSource);
    OHOS_GL_PROC(CompileShader);
    OHOS_GL_PROC(GetShaderiv);
    OHOS_GL_PROC(DeleteShader);
    OHOS_GL_PROC(CreateProgram);
    OHOS_GL_PROC(AttachShader);
    OHOS_GL_PROC(BindAttribLocation);
    OHOS_GL_PROC(LinkProgram);
    OHOS_GL_PROC(GetProgramiv);
    OHOS_GL_PROC(DeleteProgram);
    OHOS_GL_PROC(GetUniformLocation);
    OHOS_GL_PROC(UseProgram);
    OHOS_GL_PROC(GenBuffers);
    OHOS_GL_PROC(BindBuffer);
    OHOS_GL_PROC(BufferData);
    OHOS_GL_PROC(DeleteBuffers);
    OHOS_GL_PROC(EnableVertexAttribArray);
    OHOS_GL_PROC(VertexAttribPointer);
    OHOS_GL_PROC(ActiveTexture);
    OHOS_GL_PROC(BindTexture);
    OHOS_GL_PROC(GenTextures);
    OHOS_GL_PROC(TexImage2D);
    OHOS_GL_PROC(TexParameteri);
    OHOS_GL_PROC(DeleteTextures);
    OHOS_GL_PROC(Uniform1i);
    OHOS_GL_PROC(Uniform1f);
    OHOS_GL_PROC(Uniform2f);
    OHOS_GL_PROC(Viewport);
    OHOS_GL_PROC(Disable);
    OHOS_GL_PROC(DrawArrays);
    OHOS_GL_PROC(Flush);
    OHOS_GL_PROC(FenceSync);
    OHOS_GL_PROC(WaitSync);
    OHOS_GL_PROC(DeleteSync);
    OHOS_GL_PROC(GenSamplers);
    OHOS_GL_PROC(SamplerParameteri);
    OHOS_GL_PROC(BindSampler);
    OHOS_GL_PROC(DeleteSamplers);
    OHOS_GL_PROC(GenFramebuffers);
    OHOS_GL_PROC(BindFramebuffer);
    OHOS_GL_PROC(FramebufferTexture2D);
    OHOS_GL_PROC(CheckFramebufferStatus);
    OHOS_GL_PROC(DeleteFramebuffers);
    OHOS_GL_PROC(ReadPixels);
    OHOS_GL_PROC(GetString);
#undef OHOS_GL_PROC

    bool valid() const
    {
        return egl && gles && GetPlatformDisplay && Initialize && BindAPI && ChooseConfig && CreatePbufferSurface
            && CreateContext && DestroyContext && DestroySurface && MakeCurrent && GetCurrentContext
            && GetCurrentDisplay && GetCurrentSurface && GetError && GetProcAddress;
    }
    bool presenter_gl_valid() const
    {
        return CreateWindowSurface && SwapBuffers && gl_CreateShader && gl_ShaderSource && gl_CompileShader
            && gl_GetShaderiv && gl_DeleteShader && gl_CreateProgram && gl_AttachShader && gl_BindAttribLocation
            && gl_LinkProgram && gl_GetProgramiv && gl_DeleteProgram && gl_GetUniformLocation && gl_UseProgram
            && gl_GenBuffers && gl_BindBuffer && gl_BufferData && gl_DeleteBuffers && gl_EnableVertexAttribArray
            && gl_VertexAttribPointer && gl_ActiveTexture && gl_BindTexture && gl_GenTextures && gl_TexImage2D
            && gl_TexParameteri && gl_DeleteTextures && gl_Uniform1i && gl_Uniform1f && gl_Uniform2f
            && gl_Viewport && gl_Disable && gl_DrawArrays && gl_Flush && gl_GenFramebuffers && gl_BindFramebuffer
            && gl_FramebufferTexture2D && gl_CheckFramebufferStatus && gl_DeleteFramebuffers && gl_ReadPixels;
    }
    static GrGLFuncPtr resolve(void* opaque, char const name[])
    {
        auto& api = *static_cast<NativeApi*>(opaque);
        if (auto pointer = dlsym(api.gles, name)) return reinterpret_cast<GrGLFuncPtr>(pointer);
        return reinterpret_cast<GrGLFuncPtr>(api.GetProcAddress(name));
    }
};

struct NativeWindowOptApi {
    void* library { dlopen("libnative_window.so", RTLD_NOW | RTLD_LOCAL) };
    decltype(&::OH_NativeWindow_NativeWindowHandleOpt) handle_opt {
        library ? reinterpret_cast<decltype(&::OH_NativeWindow_NativeWindowHandleOpt)>(dlsym(library, "OH_NativeWindow_NativeWindowHandleOpt")) : nullptr
    };
};
static NativeWindowOptApi& native_window_opt_api()
{
    static NativeWindowOptApi api;
    return api;
}

static GLuint compile_shader(NativeApi const& api, GLenum type, char const* source)
{
    GLuint shader = api.gl_CreateShader(type);
    if (!shader) return 0;
    api.gl_ShaderSource(shader, 1, &source, nullptr);
    api.gl_CompileShader(shader);
    GLint compiled = 0;
    api.gl_GetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        api.gl_DeleteShader(shader);
        return 0;
    }
    return shader;
}

class OhosSkiaBackendContext final : public SkiaBackendContext {
public:
    struct PresenterConfig {
        EGLContext context { EGL_NO_CONTEXT };
        EGLSurface pbuffer { EGL_NO_SURFACE };
        GLuint program { 0 };
        GLuint vbo { 0 };
        GLuint sampler { 0 };
        GLint u_uv_scale { -1 };
        GLint u_flip_y { -1 };
        GLint u_swap_rb { -1 };
        float flip_y { 1.0f };
        float swap_rb { 0.0f };
        bool ready { false };
    };

    OhosSkiaBackendContext(NativeApi& api, EGLDisplay display, EGLConfig config, EGLSurface surface, EGLContext egl_context,
        sk_sp<GrDirectContext> context, PresenterConfig presenter)
        : m_api(api), m_display(display), m_config(config), m_surface(surface), m_egl_context(egl_context)
        , m_context(move(context)), m_presenter(presenter), m_thread(pthread_self())
    { }

    ~OhosSkiaBackendContext() override
    {
        if (m_window_cleanup) { m_window_cleanup->stop(); m_window_cleanup = nullptr; }
        if (!make_current()) m_context->abandonContext();
        for (auto const& [_, entry] : m_windows)
            Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, entry.surface) == EGL_TRUE);
        m_windows.clear();
        if (m_presenter.context != EGL_NO_CONTEXT) {
            if (m_presenter.pbuffer != EGL_NO_SURFACE
                && m_api.MakeCurrent(m_display, m_presenter.pbuffer, m_presenter.pbuffer, m_presenter.context) == EGL_TRUE) {
                if (m_presenter.sampler && m_api.gl_DeleteSamplers) m_api.gl_DeleteSamplers(1, &m_presenter.sampler);
                if (m_presenter.vbo) m_api.gl_DeleteBuffers(1, &m_presenter.vbo);
                if (m_presenter.program) m_api.gl_DeleteProgram(m_presenter.program);
            }
            if (m_api.GetCurrentContext() == m_presenter.context)
                m_api.MakeCurrent(m_display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
            m_api.DestroyContext(m_display, m_presenter.context);
            if (m_presenter.pbuffer != EGL_NO_SURFACE)
                m_api.DestroySurface(m_display, m_presenter.pbuffer);
        }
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

    bool present_shared_window(PaintingSurface& source, std::shared_ptr<SharedNativeWindow> const& window,
        int32_t painted_width, int32_t painted_height)
    {
        if (!m_window_cleanup) {
            m_window_cleanup = Core::Timer::create_repeating(AK::Duration::from_milliseconds(1000), [this] { retire_shared_windows(); });
            m_window_cleanup->start();
        }
        (void)sk_context();
        retire_shared_windows();
        if (!m_presenter.ready || !window || window->retired.load())
            return false;

        int32_t const tex_w = source.size().width();
        int32_t const tex_h = source.size().height();
        int32_t const draw_w = painted_width > 0 ? std::min(painted_width, tex_w) : tex_w;
        int32_t const draw_h = painted_height > 0 ? std::min(painted_height, tex_h) : tex_h;
        if (tex_w <= 0 || tex_h <= 0 || draw_w <= 0 || draw_h <= 0)
            return false;

        // Zero-copy handle to Skia's already-flushed GL texture (no makeImageSnapshot copy).
        auto backend_tex = SkSurfaces::GetBackendTexture(&source.sk_surface(), SkSurfaces::BackendHandleAccess::kFlushRead);
        GrGLTextureInfo gl_info {};
        if (!backend_tex.isValid() || !GrBackendTextures::GetGLTextureInfo(backend_tex, &gl_info)
            || gl_info.fID == 0 || gl_info.fTarget != GL_TEXTURE_2D)
            return false;

        // GPU-side ordering barrier from Skia's m_egl_context to m_presenter.context (0 CPU stall).
        GLsync fence = m_api.gl_FenceSync && m_api.gl_WaitSync && m_api.gl_DeleteSync
            ? m_api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
        m_api.gl_Flush();

        auto& opt_api = native_window_opt_api();
        if (!opt_api.handle_opt) {
            if (fence) m_api.gl_DeleteSync(fence);
            return sharing_failure("native-window-api");
        }

        auto found = m_windows.find(window.get());
        if (found == m_windows.end()) {
            if (!configure_native_window(opt_api.handle_opt, window->window, draw_w, draw_h, /*initial=*/true)) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("native-window-configuration");
            }
            auto surface = m_api.CreateWindowSurface(m_display, m_config, reinterpret_cast<EGLNativeWindowType>(window->window), nullptr);
            if (surface == EGL_NO_SURFACE) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("ANGLE-window-surface");
            }
            found = m_windows.emplace(window.get(), WindowEntry { window, surface, draw_w, draw_h, false }).first;
            Ladybird::OHOS::shared_producer_surface_created();
        } else if (found->second.width != draw_w || found->second.height != draw_h) {
            if (!configure_native_window(opt_api.handle_opt, window->window, draw_w, draw_h, /*initial=*/false)) {
                if (fence) m_api.gl_DeleteSync(fence);
                return sharing_failure("native-window-resize");
            }
            found->second.width = draw_w;
            found->second.height = draw_h;
        }

        auto& entry = found->second;
        // Switch ONLY to the dedicated shared presenter context — Skia's m_egl_context state
        // is completely untouched, eliminating BOTH context->resetContext() calls!
        if (!m_api.MakeCurrent(m_display, entry.surface, entry.surface, m_presenter.context)) {
            if (fence) m_api.gl_DeleteSync(fence);
            if (!make_current()) fail_runtime("shared-window-restore-context");
            return sharing_failure("ANGLE-window-make-current");
        }

        // If ANGLE cached the previous buffer geometry on resize, recreate the window surface once.
        if (m_api.QuerySurface) {
            EGLint cur_w = 0, cur_h = 0;
            if (m_api.QuerySurface(m_display, entry.surface, EGL_WIDTH, &cur_w) == EGL_TRUE
                && m_api.QuerySurface(m_display, entry.surface, EGL_HEIGHT, &cur_h) == EGL_TRUE
                && (cur_w != draw_w || cur_h != draw_h)) {
                m_api.MakeCurrent(m_display, m_presenter.pbuffer, m_presenter.pbuffer, m_presenter.context);
                Ladybird::OHOS::shared_producer_surface_destroyed(m_api.DestroySurface(m_display, entry.surface) == EGL_TRUE);
                entry.surface = m_api.CreateWindowSurface(m_display, m_config, reinterpret_cast<EGLNativeWindowType>(window->window), nullptr);
                entry.swap_interval_set = false;
                if (entry.surface == EGL_NO_SURFACE) {
                    m_windows.erase(found);
                    if (fence) m_api.gl_DeleteSync(fence);
                    if (!make_current()) fail_runtime("shared-window-restore-context");
                    return sharing_failure("ANGLE-window-surface-resize");
                }
                Ladybird::OHOS::shared_producer_surface_created();
                if (!m_api.MakeCurrent(m_display, entry.surface, entry.surface, m_presenter.context)) {
                    if (fence) m_api.gl_DeleteSync(fence);
                    if (!make_current()) fail_runtime("shared-window-restore-context");
                    return sharing_failure("ANGLE-window-make-current-resize");
                }
            }
        }

        if (!entry.swap_interval_set && m_api.SwapInterval) {
            // Never stall the Compositor main thread inside eglSwapBuffers; OhosNativeVSyncScheduler paces frames.
            m_api.SwapInterval(m_display, 0);
            entry.swap_interval_set = true;
        }

        if (fence) {
            m_api.gl_WaitSync(fence, 0, GL_TIMEOUT_IGNORED);
            m_api.gl_DeleteSync(fence);
        }

        m_api.gl_Viewport(0, 0, draw_w, draw_h);
        m_api.gl_BindTexture(GL_TEXTURE_2D, gl_info.fID);
        m_api.gl_Uniform2f(m_presenter.u_uv_scale,
            static_cast<float>(draw_w) / static_cast<float>(tex_w),
            static_cast<float>(draw_h) / static_cast<float>(tex_h));
        m_api.gl_DrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        bool success = m_api.SwapBuffers(m_display, entry.surface) == EGL_TRUE;
        m_api.gl_BindTexture(GL_TEXTURE_2D, 0);

        // GPU-side read-completion barrier so Skia's context cannot overwrite this backing texture
        // before the presenter blit finishes sampling it, even with immediate early frame handoff.
        GLsync read_fence = m_api.gl_FenceSync && m_api.gl_WaitSync && m_api.gl_DeleteSync
            ? m_api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
        if (read_fence) m_api.gl_Flush();

        if (!make_current()) {
            if (read_fence) m_api.gl_DeleteSync(read_fence);
            fail_runtime("shared-window-restore-context");
        }
        if (read_fence) {
            m_api.gl_WaitSync(read_fence, 0, GL_TIMEOUT_IGNORED);
            m_api.gl_DeleteSync(read_fence);
        }
        if (!success) return window->retired.load() ? false : sharing_failure("GLES-window-swap");
        if (++m_shared_frames <= 3) {
            auto detail = ByteString::formatted(
                "SkiaGpu directPresent=OK frame={} painted={}x{} surface={}x{} resetContext=0 readbackBytes=0",
                m_shared_frames, draw_w, draw_h, tex_w, tex_h);
            LadybirdReportPaintingDiagnostic(detail.characters());
        }
        return true;
    }

private:
    static bool configure_native_window(decltype(&::OH_NativeWindow_NativeWindowHandleOpt) handle_opt,
        OHNativeWindow* native_window, int32_t width, int32_t height, bool initial)
    {
        if (initial) {
            // Keep the surface GPU-only (clear CPU_READ/CPU_WRITE) so GPU & RenderService can use AFBC compression.
            uint64_t usage = 0;
            if (handle_opt(native_window, GET_USAGE, &usage) == 0) {
                usage &= ~(static_cast<uint64_t>(NATIVEBUFFER_USAGE_CPU_READ) | static_cast<uint64_t>(NATIVEBUFFER_USAGE_CPU_WRITE));
                usage |= static_cast<uint64_t>(NATIVEBUFFER_USAGE_HW_RENDER) | static_cast<uint64_t>(NATIVEBUFFER_USAGE_HW_TEXTURE);
                (void)handle_opt(native_window, SET_USAGE, usage);
            }
            if (handle_opt(native_window, SET_FORMAT, static_cast<int32_t>(NATIVEBUFFER_PIXEL_FMT_RGBA_8888)) != 0)
                return false;
            (void)handle_opt(native_window, SET_TIMEOUT, 1000);
        }
        return handle_opt(native_window, SET_BUFFER_GEOMETRY, width, height) == 0;
    }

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
        LadybirdDisableGpuImageSharing();
        auto detail = ByteString::formatted("SkiaGpu imageSharing=fallback reason={} savedSettingUnchanged=true", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
        return false;
    }
    [[noreturn]] void fail_runtime(char const* reason) const
    {
        auto detail = ByteString::formatted("SkiaGpu fallback=cpu reason={} reconnect=required", reason);
        LadybirdReportPaintingDiagnostic(detail.characters());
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
    PresenterConfig m_presenter;
    pthread_t m_thread;
    uint64_t m_created_us { now_us() };
    struct WindowEntry {
        std::shared_ptr<SharedNativeWindow> window;
        EGLSurface surface { EGL_NO_SURFACE };
        int32_t width { 0 };
        int32_t height { 0 };
        bool swap_interval_set { false };
    };
    std::map<SharedNativeWindow*, WindowEntry> m_windows;
    uint64_t m_shared_frames { 0 };
    RefPtr<Core::Timer> m_window_cleanup;
};

static OhosSkiaBackendContext::PresenterConfig init_direct_presenter(
    NativeApi const& api, EGLDisplay display, EGLConfig config, EGLSurface skia_surface,
    EGLContext skia_egl_context, GrDirectContext* sk_context, int client_version)
{
    OhosSkiaBackendContext::PresenterConfig out {};
    if (!LadybirdGpuImageSharingActive() || !api.presenter_gl_valid())
        return out;

    // 1. Render a 24x24 padded BGRA_8888 test pattern on Skia's context:
    //    top [0..16, 0..8) = (17, 83, 149, 255), bottom [0..16, 8..16) = (220, 40, 60, 255),
    //    padding rows/cols [16..24) = (0, 255, 0, 255).
    auto info = SkImageInfo::Make(24, 24, kBGRA_8888_SkColorType, kPremul_SkAlphaType, SkColorSpace::MakeSRGB());
    auto probe = SkSurfaces::RenderTarget(sk_context, skgpu::Budgeted::kNo, info);
    if (!probe) return out;
    probe->getCanvas()->clear(SkColorSetARGB(255, 0, 255, 0));
    SkPaint top_paint;
    top_paint.setColor(SkColorSetARGB(255, 17, 83, 149));
    probe->getCanvas()->drawRect(SkRect::MakeXYWH(0, 0, 16, 8), top_paint);
    SkPaint bottom_paint;
    bottom_paint.setColor(SkColorSetARGB(255, 220, 40, 60));
    probe->getCanvas()->drawRect(SkRect::MakeXYWH(0, 8, 16, 8), bottom_paint);

    auto backend_tex = SkSurfaces::GetBackendTexture(probe.get(), SkSurfaces::BackendHandleAccess::kFlushRead);
    GrGLTextureInfo gl_info {};
    if (!backend_tex.isValid() || !GrBackendTextures::GetGLTextureInfo(backend_tex, &gl_info)
        || gl_info.fID == 0 || gl_info.fTarget != GL_TEXTURE_2D)
        return out;

    GLsync fence = api.gl_FenceSync && api.gl_WaitSync && api.gl_DeleteSync
        ? api.gl_FenceSync(GL_SYNC_GPU_COMMANDS_COMPLETE, 0) : nullptr;
    api.gl_Flush();

    EGLint pbuffer_attrs[] { EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE };
    out.pbuffer = api.CreatePbufferSurface(display, config, pbuffer_attrs);
    EGLint ctx_attrs[] { EGL_CONTEXT_CLIENT_VERSION, client_version, EGL_NONE };
    out.context = out.pbuffer != EGL_NO_SURFACE
        ? api.CreateContext(display, config, skia_egl_context, ctx_attrs) : EGL_NO_CONTEXT;

    auto cleanup = [&] {
        if (fence) { api.gl_DeleteSync(fence); fence = nullptr; }
        if (out.context != EGL_NO_CONTEXT) {
            if (out.pbuffer != EGL_NO_SURFACE
                && api.MakeCurrent(display, out.pbuffer, out.pbuffer, out.context) == EGL_TRUE) {
                if (out.sampler && api.gl_DeleteSamplers) api.gl_DeleteSamplers(1, &out.sampler);
                if (out.vbo) api.gl_DeleteBuffers(1, &out.vbo);
                if (out.program) api.gl_DeleteProgram(out.program);
            }
            api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
            api.DestroyContext(display, out.context);
        } else {
            api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
        }
        if (out.pbuffer != EGL_NO_SURFACE) api.DestroySurface(display, out.pbuffer);
        out = {};
    };

    if (out.context == EGL_NO_CONTEXT || api.MakeCurrent(display, out.pbuffer, out.pbuffer, out.context) != EGL_TRUE) {
        cleanup();
        return out;
    }

    if (fence) {
        api.gl_WaitSync(fence, 0, GL_TIMEOUT_IGNORED);
        api.gl_DeleteSync(fence);
        fence = nullptr;
    }

    static constexpr char kVertexShader[] =
        "attribute vec2 a_pos;\n"
        "attribute vec2 a_uv;\n"
        "uniform vec2 u_uv_scale;\n"
        "uniform float u_flip_y;\n"
        "varying vec2 v_uv;\n"
        "void main() {\n"
        "    gl_Position = vec4(a_pos, 0.0, 1.0);\n"
        "    v_uv = vec2(a_uv.x * u_uv_scale.x, mix(a_uv.y * u_uv_scale.y, 1.0 - a_uv.y * u_uv_scale.y, u_flip_y));\n"
        "}\n";
    static constexpr char kFragmentShader[] =
        "precision mediump float;\n"
        "varying vec2 v_uv;\n"
        "uniform sampler2D u_tex;\n"
        "uniform float u_swap_rb;\n"
        "void main() {\n"
        "    vec4 c = texture2D(u_tex, v_uv);\n"
        "    gl_FragColor = mix(c, c.bgra, u_swap_rb);\n"
        "}\n";

    GLuint vs = compile_shader(api, GL_VERTEX_SHADER, kVertexShader);
    GLuint fs = compile_shader(api, GL_FRAGMENT_SHADER, kFragmentShader);
    if (!vs || !fs) {
        if (vs) api.gl_DeleteShader(vs);
        if (fs) api.gl_DeleteShader(fs);
        cleanup();
        return out;
    }
    out.program = api.gl_CreateProgram();
    api.gl_AttachShader(out.program, vs);
    api.gl_AttachShader(out.program, fs);
    api.gl_BindAttribLocation(out.program, 0, "a_pos");
    api.gl_BindAttribLocation(out.program, 1, "a_uv");
    api.gl_LinkProgram(out.program);
    api.gl_DeleteShader(vs);
    api.gl_DeleteShader(fs);
    GLint linked = 0;
    api.gl_GetProgramiv(out.program, GL_LINK_STATUS, &linked);
    if (!linked) {
        cleanup();
        return out;
    }

    out.u_uv_scale = api.gl_GetUniformLocation(out.program, "u_uv_scale");
    out.u_flip_y = api.gl_GetUniformLocation(out.program, "u_flip_y");
    out.u_swap_rb = api.gl_GetUniformLocation(out.program, "u_swap_rb");
    GLint u_tex = api.gl_GetUniformLocation(out.program, "u_tex");
    if (out.u_uv_scale < 0 || out.u_flip_y < 0 || out.u_swap_rb < 0 || u_tex < 0) {
        cleanup();
        return out;
    }

    static constexpr GLfloat kQuad[16] {
        -1.0f,  1.0f, 0.0f, 0.0f,
        -1.0f, -1.0f, 0.0f, 1.0f,
         1.0f,  1.0f, 1.0f, 0.0f,
         1.0f, -1.0f, 1.0f, 1.0f,
    };
    api.gl_GenBuffers(1, &out.vbo);
    api.gl_BindBuffer(GL_ARRAY_BUFFER, out.vbo);
    api.gl_BufferData(GL_ARRAY_BUFFER, sizeof(kQuad), kQuad, GL_STATIC_DRAW);

    // Permanent GL state on our dedicated presenter context.
    api.gl_UseProgram(out.program);
    api.gl_Uniform1i(u_tex, 0);
    api.gl_EnableVertexAttribArray(0);
    api.gl_EnableVertexAttribArray(1);
    api.gl_VertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), nullptr);
    api.gl_VertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 4 * sizeof(GLfloat), reinterpret_cast<void*>(2 * sizeof(GLfloat)));
    api.gl_Disable(GL_DEPTH_TEST);
    api.gl_Disable(GL_STENCIL_TEST);
    api.gl_Disable(GL_BLEND);
    api.gl_Disable(GL_SCISSOR_TEST);
    api.gl_Disable(GL_CULL_FACE);
    api.gl_ActiveTexture(GL_TEXTURE0);

    // Use a GLES3 sampler object so we NEVER mutate Skia's texture parameters.
    if (client_version >= 3 && api.gl_GenSamplers && api.gl_SamplerParameteri && api.gl_BindSampler) {
        api.gl_GenSamplers(1, &out.sampler);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        api.gl_SamplerParameteri(out.sampler, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        api.gl_BindSampler(0, out.sampler);
    }

    // 2. Verify orientation (flip_y), channel order (swap_rb), and 16/24 crop into a 16x16 FBO.
    GLuint fbo = 0, dst_tex = 0;
    api.gl_GenTextures(1, &dst_tex);
    api.gl_BindTexture(GL_TEXTURE_2D, dst_tex);
    api.gl_TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    api.gl_TexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    api.gl_TexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 16, 16, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    api.gl_GenFramebuffers(1, &fbo);
    api.gl_BindFramebuffer(GL_FRAMEBUFFER, fbo);
    api.gl_FramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, dst_tex, 0);

    bool matched = false;
    if (api.gl_CheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE) {
        api.gl_Viewport(0, 0, 16, 16);
        api.gl_BindTexture(GL_TEXTURE_2D, gl_info.fID);
        api.gl_Uniform2f(out.u_uv_scale, 16.0f / 24.0f, 16.0f / 24.0f);
        uint8_t pixels[16 * 16 * 4] {};
        auto px_eq = [&](int row, int col, uint8_t r, uint8_t g, uint8_t b, uint8_t a) {
            size_t off = static_cast<size_t>((row * 16 + col) * 4);
            return pixels[off] == r && pixels[off + 1] == g && pixels[off + 2] == b && pixels[off + 3] == a;
        };
        for (float flip : { 1.0f, 0.0f }) {
            for (float swap : { 0.0f, 1.0f }) {
                api.gl_Uniform1f(out.u_flip_y, flip);
                api.gl_Uniform1f(out.u_swap_rb, swap);
                api.gl_DrawArrays(GL_TRIANGLE_STRIP, 0, 4);
                api.gl_ReadPixels(0, 0, 16, 16, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
                // GL row 13 (ndc_y > 0 = screen top) must match Skia top half (17, 83, 149, 255).
                // GL row 2  (ndc_y < 0 = screen bottom) must match Skia bottom half (220, 40, 60, 255).
                if (px_eq(13, 8, 17, 83, 149, 255) && px_eq(2, 8, 220, 40, 60, 255)) {
                    out.flip_y = flip;
                    out.swap_rb = swap;
                    matched = true;
                    break;
                }
            }
            if (matched) break;
        }
        api.gl_BindTexture(GL_TEXTURE_2D, 0);
    }

    api.gl_BindFramebuffer(GL_FRAMEBUFFER, 0);
    api.gl_DeleteFramebuffers(1, &fbo);
    api.gl_DeleteTextures(1, &dst_tex);

    if (!matched) {
        LadybirdReportPaintingDiagnostic("SkiaGpu directPresenter=FAIL reason=orientation-or-channel-probe");
        cleanup();
        return out;
    }

    api.gl_Uniform1f(out.u_flip_y, out.flip_y);
    api.gl_Uniform1f(out.u_swap_rb, out.swap_rb);
    api.MakeCurrent(display, skia_surface, skia_surface, skia_egl_context);
    out.ready = true;
    auto detail = ByteString::formatted("SkiaGpu directPresenter=PASS flipY={} swapRB={} sampler={}",
        static_cast<int>(out.flip_y), static_cast<int>(out.swap_rb), out.sampler != 0 ? 1 : 0);
    LadybirdReportPaintingDiagnostic(detail.characters());
    return out;
}

bool present_ohos_skia_shared_window(PaintingSurface& surface, std::shared_ptr<SharedNativeWindow> const& window,
    int32_t painted_width, int32_t painted_height)
{
    auto context = surface.skia_backend_context();
    auto* ohos = context ? dynamic_cast<OhosSkiaBackendContext*>(context.ptr()) : nullptr;
    return ohos && ohos->present_shared_window(surface, window, painted_width, painted_height);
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
        EGLint attributes[] { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT | (LadybirdGpuImageSharingActive() ? EGL_WINDOW_BIT : 0),
            EGL_RENDERABLE_TYPE, client_version == 3 ? 0x0040 /* EGL_OPENGL_ES3_BIT */ : EGL_OPENGL_ES2_BIT,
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

    // A genuine GPU render target, colour readback, and release check at context creation.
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

    auto presenter = init_direct_presenter(api, display, config, surface, egl_context, context.get(), client_version);
    auto renderer = api.gl_GetString ? reinterpret_cast<char const*>(api.gl_GetString(GL_RENDERER)) : "unknown";
    auto text = ByteString::formatted(
        "SkiaGpu backend=GLES loader=ANGLE-native-EGL clientVersion={} renderer={} pixelSelfCheck=PASS directPresenter={}",
        client_version, renderer ? renderer : "unknown", presenter.ready ? "READY" : "OFF");
    LadybirdReportPaintingDiagnostic(text.characters());
    return adopt_ref(*new OhosSkiaBackendContext(api, display, config, surface, egl_context, move(context), presenter));
}
}
