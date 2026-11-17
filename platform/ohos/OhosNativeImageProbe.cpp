// SPDX-License-Identifier: BSD-2-Clause
// Explicit, bounded platform diagnostic. No browser painting policy is changed.
#include <AbilityKit/native_child_process.h>
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <IPCKit/ipc_cskeleton.h>
#include <IPCKit/ipc_cremote_object.h>
#include <native_buffer/native_buffer.h>
#include <native_image/native_image.h>
#include <native_window/external_window.h>
#include <array>
#include <atomic>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <mutex>
#include <memory>
#include <poll.h>
#include <signal.h>
#include <sstream>
#include <string>
#include <thread>
#include <unistd.h>

namespace {
using Clock = std::chrono::steady_clock;
static std::string quote(std::string const& value)
{
    std::string result = "\"";
    for (unsigned char c : value) {
        if (c == '"' || c == '\\') result += '\\';
        result += c >= 32 && c < 127 ? static_cast<char>(c) : '?';
    }
    return result + '"';
}
struct Record {
    std::string data { "{" };
    void raw(char const* key, std::string const& value) { if (data.size() > 1) data += ','; data += quote(key) + ':' + value; }
    void number(char const* key, int64_t value) { raw(key, std::to_string(value)); }
    void boolean(char const* key, bool value) { raw(key, value ? "true" : "false"); }
    void string(char const* key, std::string const& value) { raw(key, quote(value)); }
    std::string json() const { return data + '}'; }
};
struct IpcApi {
    void* library { dlopen("libipc_capi.so", RTLD_NOW | RTLD_LOCAL) };
#define IPC(name) decltype(&OH_##name) name { library ? reinterpret_cast<decltype(&OH_##name)>(dlsym(library, "OH_" #name)) : nullptr }
    IPC(IPCParcel_Create); IPC(IPCParcel_Destroy);
    IPC(IPCParcel_WriteInt32); IPC(IPCParcel_ReadInt32);
    IPC(IPCParcel_WriteString); IPC(IPCParcel_ReadString);
    IPC(IPCRemoteStub_Create); IPC(IPCRemoteStub_Destroy);
    IPC(IPCRemoteProxy_SendRequest); IPC(IPCRemoteProxy_Destroy); IPC(IPCRemoteProxy_IsRemoteDead);
    IPC(IPCSkeleton_GetCallingPid); IPC(IPCSkeleton_GetCallingUid);
#undef IPC
    bool valid() const { return library && IPCParcel_Create && IPCParcel_Destroy && IPCParcel_WriteInt32
        && IPCParcel_ReadInt32 && IPCParcel_WriteString && IPCParcel_ReadString && IPCRemoteStub_Create
        && IPCRemoteStub_Destroy && IPCRemoteProxy_SendRequest && IPCRemoteProxy_Destroy && IPCRemoteProxy_IsRemoteDead
        && IPCSkeleton_GetCallingPid && IPCSkeleton_GetCallingUid; }
};
static IpcApi& ipc() { static IpcApi api; return api; }
struct Parcel {
    OHIPCParcel* value { ipc().IPCParcel_Create() };
    ~Parcel() { if (value) ipc().IPCParcel_Destroy(value); }
};
struct GraphicsApi {
    void* egl { dlopen("libEGL.so", RTLD_NOW | RTLD_LOCAL) };
    void* gl { dlopen("libGLESv3.so", RTLD_NOW | RTLD_LOCAL) };
    void* image { dlopen("libnative_image.so", RTLD_NOW | RTLD_LOCAL) };
    void* window { dlopen("libnative_window.so", RTLD_NOW | RTLD_LOCAL) };
    void* buffer { dlopen("libnative_buffer.so", RTLD_NOW | RTLD_LOCAL) };
#define PROC(handle, name) decltype(&::name) name { handle ? reinterpret_cast<decltype(&::name)>(dlsym(handle, #name)) : nullptr }
    PROC(egl, eglGetPlatformDisplay); PROC(egl, eglInitialize); PROC(egl, eglBindAPI);
    PROC(egl, eglChooseConfig); PROC(egl, eglCreateContext); PROC(egl, eglCreateWindowSurface);
    PROC(egl, eglCreatePbufferSurface); PROC(egl, eglMakeCurrent); PROC(egl, eglSwapBuffers);
    PROC(egl, eglDestroySurface); PROC(egl, eglDestroyContext); PROC(egl, eglGetError);
    PROC(gl, glViewport); PROC(gl, glClearColor); PROC(gl, glClear); PROC(gl, glGetError);
    PROC(gl, glGetString); PROC(gl, glGenTextures); PROC(gl, glBindTexture); PROC(gl, glTexParameteri);
    PROC(gl, glDeleteTextures); PROC(gl, glCreateShader); PROC(gl, glShaderSource); PROC(gl, glCompileShader);
    PROC(gl, glGetShaderiv); PROC(gl, glDeleteShader); PROC(gl, glCreateProgram); PROC(gl, glAttachShader);
    PROC(gl, glLinkProgram); PROC(gl, glGetProgramiv); PROC(gl, glDeleteProgram); PROC(gl, glUseProgram);
    PROC(gl, glGetAttribLocation); PROC(gl, glGetUniformLocation); PROC(gl, glUniformMatrix4fv);
    PROC(gl, glUniform1i); PROC(gl, glEnableVertexAttribArray); PROC(gl, glVertexAttribPointer);
    PROC(gl, glDrawArrays); PROC(gl, glReadPixels); PROC(gl, glActiveTexture);
    PROC(image, OH_ConsumerSurface_Create); PROC(image, OH_ConsumerSurface_SetDefaultUsage);
    PROC(image, OH_ConsumerSurface_SetDefaultSize); PROC(image, OH_NativeImage_Create);
    PROC(image, OH_NativeImage_AcquireNativeWindow); PROC(image, OH_NativeImage_Destroy);
    PROC(image, OH_NativeImage_SetOnFrameAvailableListener); PROC(image, OH_NativeImage_UnsetOnFrameAvailableListener);
    PROC(image, OH_NativeImage_UpdateSurfaceImage); PROC(image, OH_NativeImage_GetTransformMatrixV2);
    PROC(image, OH_NativeImage_AcquireNativeWindowBuffer); PROC(image, OH_NativeImage_ReleaseNativeWindowBuffer);
    PROC(window, OH_NativeWindow_WriteToParcel); PROC(window, OH_NativeWindow_ReadFromParcel);
    PROC(window, OH_NativeWindow_DestroyNativeWindow); PROC(window, OH_NativeWindow_NativeWindowHandleOpt);
    PROC(window, OH_NativeWindow_NativeObjectReference); PROC(window, OH_NativeWindow_NativeObjectUnreference);
    PROC(buffer, OH_NativeBuffer_FromNativeWindowBuffer); PROC(buffer, OH_NativeBuffer_Map);
    PROC(buffer, OH_NativeBuffer_Unmap); PROC(buffer, OH_NativeBuffer_GetConfig);
#undef PROC
    bool valid() const
    {
        return eglGetPlatformDisplay && eglInitialize && eglBindAPI && eglChooseConfig && eglCreateContext
            && eglCreateWindowSurface && eglCreatePbufferSurface && eglMakeCurrent && eglSwapBuffers
            && eglDestroySurface && eglDestroyContext && eglGetError && glViewport && glClearColor && glClear
            && glGetError && glGetString && glGenTextures && glBindTexture && glTexParameteri && glDeleteTextures
            && glCreateShader && glShaderSource && glCompileShader && glGetShaderiv && glDeleteShader && glCreateProgram
            && glAttachShader && glLinkProgram && glGetProgramiv && glDeleteProgram && glUseProgram && glGetAttribLocation
            && glGetUniformLocation && glUniformMatrix4fv && glUniform1i && glEnableVertexAttribArray && glVertexAttribPointer
            && glDrawArrays && glReadPixels && glActiveTexture && OH_ConsumerSurface_Create && OH_ConsumerSurface_SetDefaultUsage
            && OH_ConsumerSurface_SetDefaultSize && OH_NativeImage_Create && OH_NativeImage_AcquireNativeWindow
            && OH_NativeImage_Destroy && OH_NativeImage_SetOnFrameAvailableListener && OH_NativeImage_UnsetOnFrameAvailableListener
            && OH_NativeImage_UpdateSurfaceImage && OH_NativeImage_GetTransformMatrixV2 && OH_NativeImage_AcquireNativeWindowBuffer
            && OH_NativeImage_ReleaseNativeWindowBuffer && OH_NativeWindow_WriteToParcel && OH_NativeWindow_ReadFromParcel
            && OH_NativeWindow_DestroyNativeWindow && OH_NativeWindow_NativeWindowHandleOpt
            && OH_NativeWindow_NativeObjectReference && OH_NativeWindow_NativeObjectUnreference
            && OH_NativeBuffer_FromNativeWindowBuffer && OH_NativeBuffer_Map && OH_NativeBuffer_Unmap && OH_NativeBuffer_GetConfig;
    }
};
static GraphicsApi& graphics() { static GraphicsApi api; return api; }
struct EglContext {
    GraphicsApi& api { graphics() };
    EGLDisplay display { EGL_NO_DISPLAY };
    EGLContext context { EGL_NO_CONTEXT };
    EGLSurface surface { EGL_NO_SURFACE };
    std::string step;
    bool initialize(OHNativeWindow* window, int width, int height)
    {
        step = "display";
        display = api.eglGetPlatformDisplay(EGL_PLATFORM_OHOS_KHR, EGL_DEFAULT_DISPLAY, nullptr);
        if (display == EGL_NO_DISPLAY || !api.eglInitialize(display, nullptr, nullptr) || !api.eglBindAPI(EGL_OPENGL_ES_API)) return false;
        step = "config";
        EGLConfig config {};
        EGLint count = 0;
        EGLint attributes[] { EGL_SURFACE_TYPE, window ? EGL_WINDOW_BIT : EGL_PBUFFER_BIT,
            EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8,
            EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE };
        if (!api.eglChooseConfig(display, attributes, &config, 1, &count) || count != 1) return false;
        step = "context";
        EGLint context_attributes[] { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE };
        context = api.eglCreateContext(display, config, EGL_NO_CONTEXT, context_attributes);
        if (context == EGL_NO_CONTEXT) return false;
        step = "surface";
        EGLint surface_attributes[] { EGL_WIDTH, width, EGL_HEIGHT, height, EGL_NONE };
        surface = window ? api.eglCreateWindowSurface(display, config, reinterpret_cast<EGLNativeWindowType>(window), nullptr)
                         : api.eglCreatePbufferSurface(display, config, surface_attributes);
        if (surface == EGL_NO_SURFACE) return false;
        step = "makeCurrent";
        return api.eglMakeCurrent(display, surface, surface, context) == EGL_TRUE;
    }
    bool close()
    {
        if (display == EGL_NO_DISPLAY) return true;
        bool ok = true;
        if (context != EGL_NO_CONTEXT) {
            ok = api.eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT) == EGL_TRUE;
            ok = api.eglDestroyContext(display, context) == EGL_TRUE && ok;
            context = EGL_NO_CONTEXT;
        }
        if (surface != EGL_NO_SURFACE) { ok = api.eglDestroySurface(display, surface) == EGL_TRUE && ok; surface = EGL_NO_SURFACE; }
        // Qt may use this native display elsewhere in the application. Never terminate it.
        display = EGL_NO_DISPLAY;
        return ok;
    }
    ~EglContext() { close(); }
};
static std::array<unsigned char, 4> color(int frame) { return { static_cast<unsigned char>(17 + frame * 19), 83, 149, static_cast<unsigned char>(frame == 4 ? 128 : 255) }; }
static bool pixels_match(unsigned char const* pixel, int frame)
{
    auto expected = color(frame);
    for (size_t component = 0; component < 4; ++component)
        if (std::abs(static_cast<int>(pixel[component]) - static_cast<int>(expected[component])) > 1) return false;
    return true;
}
static std::string pixel_json(unsigned char const* pixel)
{
    return '[' + std::to_string(pixel[0]) + ',' + std::to_string(pixel[1]) + ',' + std::to_string(pixel[2]) + ',' + std::to_string(pixel[3]) + ']';
}
static std::atomic<bool> child_shutdown { false };
static std::atomic<bool> child_main_entered { false };
static std::mutex child_requests;
static pid_t child_owner_pid = -1;
static uid_t child_owner_uid = static_cast<uid_t>(-1);
static std::unique_ptr<EglContext> child_context;
static OHNativeWindow* child_window = nullptr;
static int child_width = 0, child_height = 0, child_next_frame = 0;
static bool close_child_producer()
{
    bool ok = !child_context || child_context->close();
    child_context.reset();
    if (child_window) graphics().OH_NativeWindow_DestroyNativeWindow(child_window);
    child_window = nullptr;
    child_next_frame = child_width = child_height = 0;
    return ok;
}
static int child_request(uint32_t code, OHIPCParcel const* data, OHIPCParcel* reply, void*)
{
    std::lock_guard lock(child_requests);
    auto& i = ipc();
    int32_t owner_pid = -1, owner_uid = -1;
    auto* descriptor = i.IPCParcel_ReadString(data);
    if (!descriptor || std::strcmp(descriptor, "moe.kiwi.ladybird.NativeImageProbe.v1")
        || i.IPCParcel_ReadInt32(data, &owner_pid) || i.IPCParcel_ReadInt32(data, &owner_uid)
        || owner_pid <= 0 || owner_uid < 0 || i.IPCSkeleton_GetCallingPid() != owner_pid
        || i.IPCSkeleton_GetCallingUid() != owner_uid || code < 1 || code > 4) return 1909001;
    if (child_owner_pid == -1 && code == 1) { child_owner_pid = owner_pid; child_owner_uid = static_cast<uid_t>(owner_uid); }
    if (child_owner_pid != owner_pid || child_owner_uid != static_cast<uid_t>(owner_uid)) return 1909002;
    Record result;
    result.number("pid", getpid()); result.number("uid", getuid());
    result.number("callingPid", owner_pid); result.number("callingUid", owner_uid);
    result.boolean("mainProcEntered", child_main_entered.load());
    bool ok = code != 2;
    if (code == 2) {
        int32_t frame = -1, width = 0, height = 0;
        auto& g = graphics();
        bool arguments = !i.IPCParcel_ReadInt32(data, &frame) && !i.IPCParcel_ReadInt32(data, &width)
            && !i.IPCParcel_ReadInt32(data, &height) && frame >= 0 && frame < 6
            && width >= 32 && width <= 128 && height >= 32 && height <= 64
            && frame == child_next_frame && (frame == 0 ? child_window == nullptr : child_window != nullptr);
        int received = arguments && g.valid() ? (frame == 0
            ? g.OH_NativeWindow_ReadFromParcel(const_cast<OHIPCParcel*>(data), &child_window) : 0) : -1;
        result.number("windowReadCode", received);
        if (received == 0 && child_window) {
            bool initialized = true;
            if (!child_context || child_width != width || child_height != height) {
                // Reconfigure only after the previous reply's image has been
                // consumed. Keep each producer alive until the explicit release.
                if (child_context) initialized = child_context->close();
                auto geometry = g.OH_NativeWindow_NativeWindowHandleOpt(child_window, SET_BUFFER_GEOMETRY, width, height);
                auto format = g.OH_NativeWindow_NativeWindowHandleOpt(child_window, SET_FORMAT, NATIVEBUFFER_PIXEL_FMT_RGBA_8888);
                result.number("geometryCode", geometry); result.number("formatCode", format);
                child_context = std::make_unique<EglContext>();
                initialized = initialized && !geometry && !format && child_context->initialize(child_window, width, height);
                child_width = width; child_height = height;
            } else {
                initialized = g.eglMakeCurrent(child_context->display, child_context->surface,
                    child_context->surface, child_context->context) == EGL_TRUE;
            }
            if (initialized) {
                auto* renderer = g.glGetString(GL_RENDERER);
                result.string("renderer", renderer ? reinterpret_cast<char const*>(renderer) : "");
                auto c = color(frame);
                g.glViewport(0, 0, width, height);
                g.glClearColor(c[0] / 255.0f, c[1] / 255.0f, c[2] / 255.0f, c[3] / 255.0f);
                g.glClear(GL_COLOR_BUFFER_BIT);
                auto error = g.glGetError();
                auto swapped = g.eglSwapBuffers(child_context->display, child_context->surface);
                result.number("glError", error);
                result.boolean("swapped", swapped == EGL_TRUE);
                // IPC callbacks can move between threads. Release the thread
                // binding while retaining the EGL surface and queued buffers.
                auto detached = g.eglMakeCurrent(child_context->display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
                result.boolean("contextDetached", detached == EGL_TRUE);
                ok = error == GL_NO_ERROR && swapped == EGL_TRUE && detached == EGL_TRUE;
                if (ok) ++child_next_frame;
            } else {
                result.string("failedStep", child_context ? child_context->step : "context");
                result.number("eglError", g.eglGetError());
            }
        }
    }
    if (code == 3 || code == 4) {
        ok = close_child_producer();
        result.boolean("contextDestroyed", ok);
        result.boolean("importedWindowReleased", child_window == nullptr);
    }
    result.boolean("passed", ok);
    if (i.IPCParcel_WriteString(reply, result.json().c_str())) return 1909003;
    if (code == 4) {
        child_shutdown.store(true);
        // Do not rely on a particular Ability runtime invoking MainProc. The
        // reply is already serialized; end only this explicitly created probe.
        std::thread([] { std::this_thread::sleep_for(std::chrono::milliseconds(300)); _exit(0); }).detach();
    }
    return 0;
}
struct StartState {
    std::mutex mutex;
    std::condition_variable changed;
    bool called = false;
    bool accepting = true;
    int code = -1;
    OHIPCRemoteProxy* proxy = nullptr;
};
static StartState& start_state() { static auto* value = new StartState; return *value; }
static void on_started(int code, OHIPCRemoteProxy* proxy)
{
    auto& state = start_state();
    {
        std::lock_guard lock(state.mutex);
        if (!state.accepting || state.called) { if (proxy) ipc().IPCRemoteProxy_Destroy(proxy); return; }
        state.called = true; state.code = code; state.proxy = proxy;
    }
    state.changed.notify_all();
}
static std::string request(OHIPCRemoteProxy* proxy, unsigned code, OHNativeWindow* window = nullptr, int frame = 0, int width = 0, int height = 0)
{
    auto& i = ipc();
    Parcel data, reply;
    if (!data.value || !reply.value) return "{\"passed\":false,\"parcelError\":true}";
    bool valid = !i.IPCParcel_WriteString(data.value, "moe.kiwi.ladybird.NativeImageProbe.v1")
        && !i.IPCParcel_WriteInt32(data.value, getpid()) && !i.IPCParcel_WriteInt32(data.value, getuid());
    if (code == 2) valid = valid && !i.IPCParcel_WriteInt32(data.value, frame)
        && !i.IPCParcel_WriteInt32(data.value, width) && !i.IPCParcel_WriteInt32(data.value, height)
        && (frame != 0 || !graphics().OH_NativeWindow_WriteToParcel(window, data.value));
    auto result = valid ? i.IPCRemoteProxy_SendRequest(proxy, code, data.value, reply.value, nullptr) : -1;
    if (result) { Record error; error.boolean("passed", false); error.number("ipcCode", result); return error.json(); }
    auto* text = i.IPCParcel_ReadString(reply.value);
    if (!text || strnlen(text, 4097) > 4096) return "{\"passed\":false,\"replyError\":true}";
    return text;
}
struct FrameSignal {
    std::atomic<unsigned> count { 0 };
    static void available(void* opaque) { static_cast<FrameSignal*>(opaque)->count.fetch_add(1); }
};
static GLuint make_program()
{
    auto& g = graphics();
    char const* vertex = "attribute vec2 position; uniform mat4 transform; varying vec2 uv; void main(){ gl_Position=vec4(position,0.,1.); uv=(transform*vec4(position*.5+.5,0.,1.)).xy; }";
    char const* fragment = "#extension GL_OES_EGL_image_external : require\nprecision mediump float; uniform samplerExternalOES image; varying vec2 uv; void main(){gl_FragColor=texture2D(image,uv);}";
    GLuint shaders[2] {};
    bool ok = true;
    for (unsigned k = 0; k < 2; ++k) {
        shaders[k] = g.glCreateShader(k ? GL_FRAGMENT_SHADER : GL_VERTEX_SHADER);
        auto* source = k ? fragment : vertex;
        g.glShaderSource(shaders[k], 1, &source, nullptr); g.glCompileShader(shaders[k]);
        GLint compiled = 0; g.glGetShaderiv(shaders[k], GL_COMPILE_STATUS, &compiled); ok = ok && compiled;
    }
    GLuint program = 0;
    if (ok) {
        program = g.glCreateProgram();
        for (auto shader : shaders) g.glAttachShader(program, shader);
        g.glLinkProgram(program);
        GLint linked = 0; g.glGetProgramiv(program, GL_LINK_STATUS, &linked);
        if (!linked) { g.glDeleteProgram(program); program = 0; }
    }
    for (auto shader : shaders) g.glDeleteShader(shader);
    return program;
}
static std::string run_route(OHIPCRemoteProxy* proxy, bool texture_route)
{
    auto& g = graphics();
    Record result;
    result.string("route", texture_route ? "GPU external texture" : "CPU diagnostic mapping");
    EglContext context;
    GLuint texture = 0, program = 0;
    bool initialized = !texture_route || context.initialize(nullptr, 128, 64);
    if (texture_route && initialized) {
        g.glGenTextures(1, &texture); g.glBindTexture(GL_TEXTURE_EXTERNAL_OES, texture);
        g.glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        g.glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        g.glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        g.glTexParameteri(GL_TEXTURE_EXTERNAL_OES, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        program = make_program();
        initialized = texture && program && g.glGetError() == GL_NO_ERROR;
    }
    auto* image = initialized ? (texture_route ? g.OH_NativeImage_Create(texture, GL_TEXTURE_EXTERNAL_OES) : g.OH_ConsumerSurface_Create()) : nullptr;
    auto* window = image ? g.OH_NativeImage_AcquireNativeWindow(image) : nullptr;
    FrameSignal signal;
    bool configured = image && window && !g.OH_ConsumerSurface_SetDefaultUsage(image,
        NATIVEBUFFER_USAGE_HW_RENDER | NATIVEBUFFER_USAGE_HW_TEXTURE | (texture_route ? 0 : NATIVEBUFFER_USAGE_CPU_READ))
        && !g.OH_ConsumerSurface_SetDefaultSize(image, 64, 64)
        && !g.OH_NativeImage_SetOnFrameAvailableListener(image, { &signal, FrameSignal::available });
    std::string frames = "[";
    unsigned successful = 0;
    unsigned diagnostic_read_bytes = 0;
    for (int frame = 0; configured && frame < 6; ++frame) {
        int width = frame >= 3 ? 96 : 64, height = frame >= 3 ? 48 : 64;
        Record item;
        item.number("frame", frame); item.number("width", width); item.number("height", height);
        auto before = signal.count.load();
        auto started = Clock::now();
        auto producer = request(proxy, 2, window, frame, width, height);
        item.raw("producer", producer);
        bool produced = producer.find("\"passed\":true") != std::string::npos;
        auto deadline = Clock::now() + std::chrono::seconds(3);
        while (produced && signal.count.load() == before && Clock::now() < deadline) std::this_thread::sleep_for(std::chrono::milliseconds(5));
        bool arrived = signal.count.load() != before;
        item.boolean("frameCallback", arrived);
        bool consumed = false;
        unsigned char pixel[4] {};
        if (produced && arrived && texture_route) {
            auto update = g.OH_NativeImage_UpdateSurfaceImage(image);
            float matrix[16] {};
            auto transform = g.OH_NativeImage_GetTransformMatrixV2(image, matrix);
            item.number("updateCode", update); item.number("transformCode", transform);
            if (!update && !transform) {
                g.glViewport(0, 0, width, height); g.glUseProgram(program); g.glActiveTexture(GL_TEXTURE0);
                g.glBindTexture(GL_TEXTURE_EXTERNAL_OES, texture);
                auto position = g.glGetAttribLocation(program, "position");
                GLfloat positions[] { -1, -1, 1, -1, -1, 1, 1, 1 };
                g.glUniformMatrix4fv(g.glGetUniformLocation(program, "transform"), 1, GL_FALSE, matrix);
                g.glUniform1i(g.glGetUniformLocation(program, "image"), 0);
                g.glEnableVertexAttribArray(position); g.glVertexAttribPointer(position, 2, GL_FLOAT, GL_FALSE, 0, positions);
                g.glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
                bool matches = true;
                for (auto location : { std::array<int, 2>{width / 4, height / 4}, {width / 2, height / 2}, {width * 3 / 4, height * 3 / 4} }) {
                    g.glReadPixels(location[0], location[1], 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
                    diagnostic_read_bytes += 4; matches = matches && pixels_match(pixel, frame);
                }
                auto error = g.glGetError(); item.number("glError", error);
                consumed = matches && error == GL_NO_ERROR;
            }
        } else if (produced && arrived) {
            OHNativeWindowBuffer* window_buffer = nullptr;
            int fence = -1;
            auto acquired = g.OH_NativeImage_AcquireNativeWindowBuffer(image, &window_buffer, &fence);
            item.number("acquireCode", acquired);
            if (!acquired && window_buffer) {
                auto referenced = g.OH_NativeWindow_NativeObjectReference(window_buffer);
                bool synchronized = fence < 0;
                if (fence >= 0) {
                    pollfd pending { fence, POLLIN, 0 };
                    synchronized = poll(&pending, 1, 2000) > 0 && (pending.revents & POLLIN);
                    close(fence); fence = -1;
                }
                item.boolean("acquireFenceReady", synchronized);
                OH_NativeBuffer* native_buffer = nullptr;
                if (!referenced && synchronized && !g.OH_NativeBuffer_FromNativeWindowBuffer(window_buffer, &native_buffer) && native_buffer) {
                    OH_NativeBuffer_Config config {}; g.OH_NativeBuffer_GetConfig(native_buffer, &config);
                    item.number("bufferWidth", config.width); item.number("bufferHeight", config.height);
                    item.number("bufferStride", config.stride); item.number("bufferFormat", config.format);
                    void* memory = nullptr;
                    if (config.width == width && config.height == height && config.stride >= width * 4 && config.stride <= 4096
                        && config.format == NATIVEBUFFER_PIXEL_FMT_RGBA_8888 && !g.OH_NativeBuffer_Map(native_buffer, &memory) && memory) {
                        bool matches = true;
                        for (auto location : { std::array<int, 2>{width / 4, height / 4}, {width / 2, height / 2}, {width * 3 / 4, height * 3 / 4} }) {
                            std::memcpy(pixel, static_cast<unsigned char*>(memory) + location[1] * config.stride + location[0] * 4, 4);
                            diagnostic_read_bytes += 4; matches = matches && pixels_match(pixel, frame);
                        }
                        auto unmapped = g.OH_NativeBuffer_Unmap(native_buffer); item.number("unmapCode", unmapped);
                        consumed = matches && !unmapped;
                    }
                }
                auto released = g.OH_NativeImage_ReleaseNativeWindowBuffer(image, window_buffer, -1);
                item.number("releaseCode", released);
                consumed = consumed && !released;
                // A failed release keeps the acquire reference. Balance both
                // that reference and our explicit reference on every path.
                if (released) g.OH_NativeWindow_NativeObjectUnreference(window_buffer);
                if (!referenced) consumed = !g.OH_NativeWindow_NativeObjectUnreference(window_buffer) && consumed;
            }
        }
        item.raw("sampleRgba", pixel_json(pixel)); item.raw("expectedRgba", pixel_json(color(frame).data()));
        item.number("roundTripUs", std::chrono::duration_cast<std::chrono::microseconds>(Clock::now() - started).count());
        item.boolean("passed", consumed);
        if (frame) frames += ',';
        frames += item.json();
        if (!consumed) break;
        ++successful;
    }
    frames += ']';
    auto producer_cleanup = request(proxy, 3);
    result.raw("producerCleanup", producer_cleanup);
    bool cleaned = producer_cleanup.find("\"passed\":true") != std::string::npos;
    if (image) {
        if (configured) cleaned = !g.OH_NativeImage_UnsetOnFrameAvailableListener(image) && cleaned;
        // AcquireNativeWindow returns the image's owned producer. Destroying
        // the image releases it; destroying that borrowed window again is invalid.
        g.OH_NativeImage_Destroy(&image); cleaned = !image && cleaned;
    }
    if (program) g.glDeleteProgram(program);
    if (texture) g.glDeleteTextures(1, &texture);
    cleaned = context.close() && cleaned;
    result.boolean("configured", configured); result.raw("frames", frames);
    result.number("successfulFrames", successful); result.number("diagnosticPixelReadBytes", diagnostic_read_bytes);
    result.number("producerCpuPixelCopyBytes", 0);
    result.boolean("resourcesReleased", cleaned); result.boolean("passed", successful == 6 && cleaned);
    return result.json();
}
}

int ladybird_native_image_child_request(uint32_t code, OHIPCParcel const* data, OHIPCParcel* reply)
{
    return ipc().valid() ? child_request(code, data, reply, nullptr) : 1909003;
}
void ladybird_native_image_child_main_entered() { child_main_entered.store(true); }
void ladybird_native_image_child_main()
{
    auto deadline = Clock::now() + std::chrono::seconds(60);
    while (!child_shutdown.load() && Clock::now() < deadline) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    // Allow the final bounded IPC reply to leave before process teardown.
    std::this_thread::sleep_for(std::chrono::milliseconds(200));
    // Some IPC child runtimes retain their event loop after MainProc returns.
    // This diagnostic owns no browser state and has a strict lifetime bound.
    _exit(0);
}
extern "C" __attribute__((visibility("default"))) char* LadybirdRunNativeImageSharingProbe(unsigned independent_uid)
{
    Record result;
    result.number("schemaVersion", 1); result.number("pid", getpid()); result.number("uid", getuid());
    result.boolean("independentUidRequested", independent_uid == 1);
    result.string("scope", "Bounded GPU producer to NativeImage consumer across an IPC child; not the browser compositor/display path or a performance comparison");
    result.boolean("browserPaintingChanged", false);
    auto& state = start_state();
    if (independent_uid > 1 || !ipc().valid() || !graphics().valid() || OH_Ability_GetCurrentChildProcessArgs()) {
        result.boolean("passed", false); result.string("error", "API or parent context unavailable"); return strdup(result.json().c_str());
    }
    {
        std::lock_guard lock(state.mutex);
        if (state.called || !state.accepting) { result.boolean("passed", false); result.string("error", "one diagnostic child per run"); return strdup(result.json().c_str()); }
    }
    auto* config = OH_Ability_CreateChildProcessConfigs();
    int code = config ? OH_Ability_ChildProcessConfigs_SetProcessName(config, "ImageSharingProbe") : -1;
    if (!code) code = OH_Ability_ChildProcessConfigs_SetIsolationMode(config, independent_uid ? NCP_ISOLATION_MODE_ISOLATED : NCP_ISOLATION_MODE_NORMAL);
    if (!code) code = OH_Ability_ChildProcessConfigs_SetIsolationUid(config, independent_uid != 0);
    if (!code) code = OH_Ability_CreateNativeChildProcessWithConfigs("libohos_native_process.so", config, on_started);
    if (config) OH_Ability_DestroyChildProcessConfigs(config);
    result.number("createCode", code);
    OHIPCRemoteProxy* proxy = nullptr;
    {
        std::unique_lock lock(state.mutex);
        if (!code) state.changed.wait_for(lock, std::chrono::seconds(20), [&] { return state.called; });
        state.accepting = false;
        result.number("callbackCode", state.code);
        if (!code && state.called && !state.code) { proxy = state.proxy; state.proxy = nullptr; }
        else if (state.proxy) { ipc().IPCRemoteProxy_Destroy(state.proxy); state.proxy = nullptr; }
    }
    if (!proxy) { result.boolean("passed", false); result.string("error", "IPC child not ready"); return strdup(result.json().c_str()); }
    auto identity = request(proxy, 1);
    result.raw("childIdentity", identity);
    auto cpu = run_route(proxy, false);
    auto gpu = run_route(proxy, true);
    result.raw("bufferConsumer", cpu); result.raw("textureConsumer", gpu);
    auto shutdown = request(proxy, 4);
    result.raw("childShutdownReply", shutdown);
    pid_t child_pid = -1;
    auto pid_position = identity.find("\"pid\":");
    if (pid_position != std::string::npos) {
        char* end = nullptr;
        errno = 0;
        auto value = std::strtol(identity.c_str() + pid_position + 6, &end, 10);
        if (!errno && value > 0 && value <= INT32_MAX && end && (*end == ',' || *end == '}'))
            child_pid = static_cast<pid_t>(value);
    }
    // This PID comes only from the private proxy returned for our fixed probe
    // library. No caller-supplied or device-wide PID is inspected.
    bool child_gone = false;
    int exit_check_errno = 0;
    result.boolean("childRemoteDeadBeforeProxyRelease", ipc().IPCRemoteProxy_IsRemoteDead(proxy) != 0);
    // Release our IPC proxy before checking process removal. The system can
    // retain native child bookkeeping while the parent still owns its proxy.
    ipc().IPCRemoteProxy_Destroy(proxy);
    proxy = nullptr;
    result.boolean("childProxyReleased", true);
    auto exit_deadline = Clock::now() + std::chrono::seconds(5);
    while (child_pid > 0 && child_pid != getpid() && Clock::now() < exit_deadline) {
        errno = 0;
        auto exists = kill(child_pid, 0);
        exit_check_errno = exists < 0 ? errno : 0;
        if (exists < 0 && errno == ESRCH) { child_gone = true; break; }
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    result.number("childExitCheckPid", child_pid);
    result.number("childExitCheckErrno", exit_check_errno);
    result.boolean("childProcessGone", child_gone);
    result.boolean("passed", identity.find("\"passed\":true") != std::string::npos
        && cpu.find("\"successfulFrames\":6") != std::string::npos && gpu.find("\"successfulFrames\":6") != std::string::npos
        && cpu.find("\"resourcesReleased\":true") != std::string::npos && gpu.find("\"resourcesReleased\":true") != std::string::npos
        && shutdown.find("\"passed\":true") != std::string::npos && child_gone);
    return strdup(result.json().c_str());
}
