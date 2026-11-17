// SPDX-License-Identifier: BSD-2-Clause
#include "OhosSharedImageConsumer.h"
#include "ChildProcessManager.h"
#include "NativeCompositorIpc.h"
#include "ServicePolicy.h"
#include <LibGfx/Bitmap.h>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QImage>
#include <QOpenGLContext>
#include <QOpenGLFunctions>
#include <QOpenGLFramebufferObject>
#include <QPaintEngine>
#include <QPaintEvent>
#include <QPainter>
#include <QPointer>
#include <QTimer>
#include <QVariantMap>
#include <QWidget>
#include <QWindow>
#include <native_image/native_image.h>
#include <atomic>
#include <dlfcn.h>
#include <map>
#include <cstring>

namespace Ladybird::OHOS {
namespace {
uint64_t live_consumers = 0, live_images = 0, created_images = 0, destroyed_images = 0;
void publish_lifecycle()
{
    if (auto* app = QCoreApplication::instance())
        app->setProperty("ohosSharedImageLifecycleMetrics", QVariantMap {
            {"liveConsumers", QVariant::fromValue<qulonglong>(live_consumers)},
            {"liveImages", QVariant::fromValue<qulonglong>(live_images)},
            {"createdImages", QVariant::fromValue<qulonglong>(created_images)},
            {"destroyedImages", QVariant::fromValue<qulonglong>(destroyed_images)} });
}
constexpr GLenum external_texture = 0x8d65;
struct ImageApi {
    void* library { dlopen("libnative_image.so", RTLD_NOW | RTLD_LOCAL) };
#define PROC(name) decltype(&::name) name { library ? reinterpret_cast<decltype(&::name)>(dlsym(library, #name)) : nullptr }
    PROC(OH_NativeImage_Create);
    PROC(OH_NativeImage_AcquireNativeWindow);
    PROC(OH_NativeImage_SetOnFrameAvailableListener);
    PROC(OH_NativeImage_UnsetOnFrameAvailableListener);
    PROC(OH_NativeImage_UpdateSurfaceImage);
    PROC(OH_NativeImage_GetTransformMatrixV2);
    PROC(OH_NativeImage_Destroy);
#undef PROC
    bool valid() const {
        return OH_NativeImage_Create && OH_NativeImage_AcquireNativeWindow && OH_NativeImage_SetOnFrameAvailableListener
            && OH_NativeImage_UnsetOnFrameAvailableListener && OH_NativeImage_UpdateSurfaceImage
            && OH_NativeImage_GetTransformMatrixV2 && OH_NativeImage_Destroy;
    }
};
ImageApi& image_api() { static ImageApi value; return value; }
using Key = std::pair<uint64_t, int32_t>;
struct Image {
    OH_NativeImage* native { nullptr };
    GLuint texture { 0 };
    QSize size;
    uint64_t serial { 0 }, last_used { 0 };
    std::atomic<uint64_t> available { 0 };
    float transform[16] {};
    bool valid { false };
};
GLuint make_shader(QOpenGLFunctions* gl, GLenum type, char const* source)
{
    auto shader = gl->glCreateShader(type);
    gl->glShaderSource(shader, 1, &source, nullptr);
    gl->glCompileShader(shader);
    GLint compiled = 0;
    gl->glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) { gl->glDeleteShader(shader); return 0; }
    return shader;
}
}
struct OhosSharedImageConsumer::Impl {
    bool requested { QCoreApplication::instance()->property("ohosGpuImageSharingEnabled").toBool() };
    bool lifecycle_metrics { QCoreApplication::instance()->property("ohosSharedLifecycleCheck").toBool() };
    uint64_t context { 0 }, accepted { 0 };
    int32_t bitmap { -1 }, pid { -1 };
    std::shared_ptr<NativeCompositorIpc> ipc;
    std::map<Key, std::unique_ptr<Image>> images;
    QPointer<QOpenGLContext> gl_context;
    QPointer<QWindow> gl_window;
    QPointer<QWidget> owner_widget;
    QMetaObject::Connection context_cleanup;
    GLuint program { 0 }, vertex_buffer { 0 };
    uint64_t gpu_frames { 0 }, cpu_frames { 0 }, waits { 0 }, errors { 0 }, readback_bytes { 0 };
    unsigned consecutive_waits { 0 };
    bool recovering { false };

    void report()
    {
        QVariantMap metrics {
            {"gpuFrames", QVariant::fromValue<qulonglong>(gpu_frames)},
            {"cpuFrames", QVariant::fromValue<qulonglong>(cpu_frames)},
            {"waits", QVariant::fromValue<qulonglong>(waits)},
            {"errors", QVariant::fromValue<qulonglong>(errors)},
            {"diagnosticReadbackBytes", QVariant::fromValue<qulonglong>(readback_bytes)},
            {"retainedImages", static_cast<int>(images.size())}, {"compositorPid", pid} };
        QCoreApplication::instance()->setProperty("ohosGpuImageSharingMetrics", metrics);
        if (owner_widget) owner_widget->setProperty("ohosGpuImageSharingMetrics", metrics);
    }
    void retire(Key key, Image& image, QOpenGLFunctions* gl)
    {
        if (ipc) ipc->remove_window(key.first, key.second);
        if (image.native) {
            image_api().OH_NativeImage_UnsetOnFrameAvailableListener(image.native);
            // AcquireNativeWindow is borrowed and released by NativeImage.
            image_api().OH_NativeImage_Destroy(&image.native);
            --live_images; ++destroyed_images; publish_lifecycle();
        }
        if (gl && image.texture) gl->glDeleteTextures(1, &image.texture);
    }
    void clear()
    {
        auto* previous = QOpenGLContext::currentContext();
        auto* previous_surface = previous ? previous->surface() : nullptr;
        bool current = gl_context && (previous == gl_context || (gl_window && gl_context->makeCurrent(gl_window)));
        auto* gl = current ? gl_context->functions() : nullptr;
        for (auto& [key, image] : images) retire(key, *image, gl);
        images.clear();
        if (gl && program) gl->glDeleteProgram(program);
        if (gl && vertex_buffer) gl->glDeleteBuffers(1, &vertex_buffer);
        program = vertex_buffer = 0;
        if (current && previous != gl_context) {
            if (previous && previous_surface) previous->makeCurrent(previous_surface);
            else gl_context->doneCurrent();
        }
    }
    void fallback(char const* reason, QWidget& widget)
    {
        ++errors;
        recovering = true;
        QCoreApplication::instance()->setProperty("ohosGpuImageSharingRecoveryPid", pid);
        QCoreApplication::instance()->setProperty("ohosGpuImageSharingFallbackReason", QString::fromUtf8(reason));
        LadybirdDisableGpuImageSharing();
        if (ipc) ipc->disable_sharing();
        // Some CPU bitmaps were intentionally not filled. Reconnect through
        // the existing CPU recovery path to obtain fresh pixels for every view.
        auto owned_pid = pid;
        QTimer::singleShot(0, &widget, [owned_pid] {
            if (ChildProcessManager::the().owns(owned_pid)) ChildProcessManager::the().terminate(owned_pid);
        });
        report();
    }
    bool setup_context(QOpenGLContext* current, QWidget& widget)
    {
        if (gl_context && gl_context != current) clear();
        if (gl_context == current && program) return true;
        QObject::disconnect(context_cleanup);
        gl_context = current;
        gl_window = widget.window()->windowHandle();
        context_cleanup = QObject::connect(current, &QOpenGLContext::aboutToBeDestroyed, current, [this] { clear(); });
        auto* gl = current->functions();
        static constexpr char vertex[] = "attribute vec2 position; attribute vec2 uv; uniform mat4 transform; varying highp vec2 texcoord; void main(){ gl_Position=vec4(position,0.,1.); texcoord=(transform*vec4(uv,0.,1.)).xy; }";
        static constexpr char fragment[] = "#extension GL_OES_EGL_image_external : require\nprecision highp float; uniform samplerExternalOES image; varying highp vec2 texcoord; void main(){ gl_FragColor=texture2D(image,texcoord); }";
        auto vs = make_shader(gl, GL_VERTEX_SHADER, vertex), fs = make_shader(gl, GL_FRAGMENT_SHADER, fragment);
        if (!vs || !fs) { if (vs) gl->glDeleteShader(vs); if (fs) gl->glDeleteShader(fs); return false; }
        program = gl->glCreateProgram();
        gl->glAttachShader(program, vs); gl->glAttachShader(program, fs);
        gl->glBindAttribLocation(program, 0, "position"); gl->glBindAttribLocation(program, 1, "uv");
        gl->glLinkProgram(program); gl->glDeleteShader(vs); gl->glDeleteShader(fs);
        GLint linked = 0; gl->glGetProgramiv(program, GL_LINK_STATUS, &linked);
        if (!linked) { gl->glDeleteProgram(program); program = 0; return false; }
        gl->glGenBuffers(1, &vertex_buffer);
        return vertex_buffer != 0;
    }
    Image* ensure_image(QOpenGLFunctions* gl, QSize const& size)
    {
        Key key { context, bitmap };
        if (auto found = images.find(key); found != images.end()) return found->second.get();
        // Keep at most the current pair and one previous resize pair per view.
        while (images.size() >= 4) {
            auto oldest = images.begin();
            for (auto it = images.begin(); it != images.end(); ++it)
                if (it->second->last_used < oldest->second->last_used) oldest = it;
            retire(oldest->first, *oldest->second, gl); images.erase(oldest);
        }
        if (!image_api().valid()) return nullptr;
        auto image = std::make_unique<Image>(); image->size = size; image->last_used = accepted;
        gl->glGenTextures(1, &image->texture);
        gl->glBindTexture(external_texture, image->texture);
        gl->glTexParameteri(external_texture, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        gl->glTexParameteri(external_texture, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        gl->glTexParameteri(external_texture, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        gl->glTexParameteri(external_texture, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        image->native = image_api().OH_NativeImage_Create(image->texture, external_texture);
        if (!image->native) { gl->glDeleteTextures(1, &image->texture); return nullptr; }
        ++live_images; ++created_images; publish_lifecycle();
        auto* borrowed_window = image_api().OH_NativeImage_AcquireNativeWindow(image->native);
        OH_OnFrameAvailableListener listener { image.get(), [](void* data) { static_cast<Image*>(data)->available.fetch_add(1); } };
        if (!borrowed_window || image_api().OH_NativeImage_SetOnFrameAvailableListener(image->native, listener)
            || !ipc->register_window(context, bitmap, size.width(), size.height(), borrowed_window)) {
            image_api().OH_NativeImage_UnsetOnFrameAvailableListener(image->native);
            image_api().OH_NativeImage_Destroy(&image->native);
            --live_images; ++destroyed_images; publish_lifecycle();
            gl->glDeleteTextures(1, &image->texture); return nullptr;
        }
        auto* result = image.get(); images.emplace(key, std::move(image)); return result;
    }
    bool draw(QOpenGLFunctions* gl, Image& image, QRectF const& target, QSize const& painted,
        QTransform const& transform, QRegion const& clips)
    {
        GLint viewport[4] {}; gl->glGetIntegerv(GL_VIEWPORT, viewport);
        if (viewport[2] <= 0 || viewport[3] <= 0) return false;
        auto top_left = transform.map(target.topLeft()), bottom_right = transform.map(target.bottomRight());
        // Match the existing raster bitmap's integer device-pixel placement.
        // Fractional widget offsets must not resample already-rasterized text.
        top_left = QPointF(qRound(top_left.x()), qRound(top_left.y()));
        bottom_right = QPointF(qRound(bottom_right.x()), qRound(bottom_right.y()));
        auto x = [&](double px) { return static_cast<float>(2 * (px - viewport[0]) / viewport[2] - 1); };
        auto y = [&](double py) { return static_cast<float>(1 - 2 * (py - viewport[1]) / viewport[3]); };
        auto u = static_cast<float>(painted.width()) / image.size.width();
        auto v = static_cast<float>(painted.height()) / image.size.height();
        GLfloat vertices[] { x(top_left.x()), y(top_left.y()), 0, 1,
            x(top_left.x()), y(bottom_right.y()), 0, 1-v,
            x(bottom_right.x()), y(top_left.y()), u, 1,
            x(bottom_right.x()), y(bottom_right.y()), u, 1-v };
        gl->glUseProgram(program); gl->glActiveTexture(GL_TEXTURE0);
        gl->glBindTexture(external_texture, image.texture);
        gl->glUniform1i(gl->glGetUniformLocation(program, "image"), 0);
        gl->glUniformMatrix4fv(gl->glGetUniformLocation(program, "transform"), 1, GL_FALSE, image.transform);
        gl->glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer);
        gl->glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STREAM_DRAW);
        gl->glEnableVertexAttribArray(0); gl->glEnableVertexAttribArray(1);
        gl->glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 4*sizeof(GLfloat), nullptr);
        gl->glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 4*sizeof(GLfloat), reinterpret_cast<void*>(2*sizeof(GLfloat)));
        gl->glDisable(GL_DEPTH_TEST); gl->glDisable(GL_STENCIL_TEST);
        gl->glEnable(GL_BLEND); gl->glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        gl->glEnable(GL_SCISSOR_TEST);
        for (auto const& clip : clips) {
            auto box = clip.intersected(QRect(viewport[0], viewport[1], viewport[2], viewport[3]));
            gl->glScissor(box.x(), viewport[1]+viewport[3]-box.bottom()-1, box.width(), box.height());
            if (!box.isEmpty()) gl->glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        }
        gl->glDisableVertexAttribArray(0); gl->glDisableVertexAttribArray(1);
        gl->glBindBuffer(GL_ARRAY_BUFFER, 0); gl->glUseProgram(0);
        gl->glDisable(GL_SCISSOR_TEST);
        return true;
    }
};
OhosSharedImageConsumer::OhosSharedImageConsumer() : m_impl(std::make_unique<Impl>())
{
    if (m_impl->requested) { ++live_consumers; publish_lifecycle(); }
}
OhosSharedImageConsumer::~OhosSharedImageConsumer()
{
    QObject::disconnect(m_impl->context_cleanup); m_impl->clear();
    if (m_impl->requested) { --live_consumers; publish_lifecycle(); }
}
RefPtr<Gfx::Bitmap> OhosSharedImageConsumer::capture_visible_bitmap(QWidget& widget) const
{
    if (!LadybirdGpuImageSharingActive()) return nullptr;
    // The Qt view knows the viewport and its NativeImage. Reading only this
    // requested widget preserves visible-screenshot dimensions and scrolling.
    auto before = m_impl->readback_bytes;
    auto image = widget.grab().toImage().convertToFormat(QImage::Format_ARGB32);
    SharedWindowStatus status;
    bool fresh_cpu = m_impl->ipc && m_impl->ipc->query_window(m_impl->context,m_impl->bitmap,status) && !status.shared;
    // An unacquired shared image must report not-ready instead of saving
    // the intentionally stale CPU bitmap or an empty widget background.
    if (image.isNull() || (m_impl->readback_bytes == before && !fresh_cpu)) return nullptr;
    auto bitmap = Gfx::Bitmap::create(Gfx::BitmapFormat::BGRA8888, { image.width(), image.height() });
    if (bitmap.is_error()) return nullptr;
    auto pixels = bitmap.release_value();
    for (int y = 0; y < image.height(); ++y)
        std::memcpy(pixels->scanline(y), image.constScanLine(y), static_cast<size_t>(image.width()) * 4);
    return pixels;
}
void OhosSharedImageConsumer::accept(uint64_t context, int32_t bitmap)
{ m_impl->context = context; m_impl->bitmap = bitmap; ++m_impl->accepted; }
bool OhosSharedImageConsumer::enabled() const { return m_impl->requested; }
bool OhosSharedImageConsumer::paint(QPainter& painter, QWidget& widget, QPaintEvent const& event, QSize const& surface, QSize const& painted)
{
    auto& s = *m_impl;
    if (!s.requested || !s.context || s.bitmap < 0) return false;
    if (s.lifecycle_metrics && !s.owner_widget) s.owner_widget = &widget;
    auto [pid, ipc] = ChildProcessManager::the().compositor_ipc();
    if (pid != s.pid) { s.clear(); s.pid = pid; s.ipc = ipc; s.recovering = false; }
    if (!ipc || !LadybirdGpuImageSharingActive()) {
        if (s.recovering && ipc) return true;
        if (ipc && QCoreApplication::instance()->property("ohosGpuImageSharingRecoveryPid").toInt() == pid) return true;
        // After reconnect the new CPU helper has fresh CPU-visible buffers.
        ++s.cpu_frames; s.report(); return false;
    }
    auto* app = QCoreApplication::instance();
    auto window_failure = app->property("ohosGpuImageSharingWindowFallbackReason").toString();
    if (!window_failure.isEmpty()) { s.fallback("Qt-window-software-fallback",widget); return true; }
    // Explicit diagnostic only, after the fixture has saved its pre-failure
    // frame and input. Never persisted or enabled by the user preference.
    if (app->property("ohosGpuImageSharingFault").toInt() == 1
        && s.gpu_frames > 100 && app->property("ohosGpuImageSharingFaultReady").toBool()) {
        app->setProperty("ohosGpuImageSharingFault", 0);
        s.fallback("diagnostic-consumer-failure",widget); return true;
    }
    bool native_paint = painter.paintEngine()->type() == QPaintEngine::OpenGL2;
    auto* current = QOpenGLContext::currentContext();
    if (!native_paint) {
        // QWidget::grab / tab preview uses a raster paint device. Explicitly
        // read the displayed GPU texture only for this requested image.
        auto found = s.images.find({s.context,s.bitmap});
        if (found == s.images.end()) return false;
        SharedWindowStatus status;
        if (!ipc->query_window(s.context,s.bitmap,status)) return true;
        if (!status.shared) return false;
        if (!found->second->valid || !s.gl_context || !s.gl_window) return true;
        auto* previous = current; auto* previous_surface = previous ? previous->surface() : nullptr;
        if (!s.gl_context->makeCurrent(s.gl_window)) return true;
        auto* gl = s.gl_context->functions();
        if (status.serial != found->second->serial) {
            if (image_api().OH_NativeImage_UpdateSurfaceImage(found->second->native)
                || image_api().OH_NativeImage_GetTransformMatrixV2(found->second->native,found->second->transform)) {
                if (previous && previous_surface) previous->makeCurrent(previous_surface); else s.gl_context->doneCurrent();
                return true;
            }
            found->second->serial = status.serial;
        }
        GLint old_fbo = 0, viewport[4] {}; gl->glGetIntegerv(GL_FRAMEBUFFER_BINDING,&old_fbo); gl->glGetIntegerv(GL_VIEWPORT,viewport);
        QImage snapshot;
        {
            QOpenGLFramebufferObject fbo(painted);
            if (fbo.isValid() && fbo.bind()) {
                gl->glViewport(0,0,painted.width(),painted.height()); gl->glClearColor(0,0,0,0); gl->glClear(GL_COLOR_BUFFER_BIT);
                if (s.draw(gl,*found->second,QRectF(QPointF(0,0),painted),painted,QTransform(),QRegion(QRect(QPoint(0,0),painted)))) snapshot=fbo.toImage();
            }
        }
        gl->glBindFramebuffer(GL_FRAMEBUFFER,old_fbo); gl->glViewport(viewport[0],viewport[1],viewport[2],viewport[3]);
        if (previous && previous_surface) previous->makeCurrent(previous_surface); else s.gl_context->doneCurrent();
        if (!snapshot.isNull()) { painter.drawImage(QPoint(0,0),snapshot); s.readback_bytes+=static_cast<uint64_t>(snapshot.width())*snapshot.height()*4; }
        s.report(); return true;
    }
    if (!current || !s.setup_context(current,widget)) { s.fallback("Qt-native-image-shader",widget); return true; }
    auto transform = painter.deviceTransform();
    QRegion clips = painter.paintEngine()->systemClip();
    if (clips.isEmpty()) {
        for (auto const& rect : event.region()) clips += transform.mapRect(QRectF(rect.x()*widget.devicePixelRatioF(),rect.y()*widget.devicePixelRatioF(),rect.width()*widget.devicePixelRatioF(),rect.height()*widget.devicePixelRatioF())).toAlignedRect();
    }
    painter.beginNativePainting();
    auto* gl = current->functions();
    auto* image = s.ensure_image(gl,surface);
    if (!image) { painter.endNativePainting(); s.fallback("NativeImage-registration",widget); return true; }
    image->last_used=s.accepted;
    // A Qt paint may coalesce several present notifications. Drain the other
    // registered queues as well, so an unseen alternating buffer cannot stall
    // the producer merely because its frame was superseded before painting.
    for (auto& [_, other] : s.images) {
        if (other.get() == image || !other->available.exchange(0)) continue;
        SharedWindowStatus other_status;
        if (!ipc->query_window(_.first,_.second,other_status)) continue;
        if (!image_api().OH_NativeImage_UpdateSurfaceImage(other->native)) {
            image_api().OH_NativeImage_GetTransformMatrixV2(other->native,other->transform);
            other->valid=true;
            other->serial=other_status.serial;
        }
    }
    SharedWindowStatus status;
    if (!ipc->query_window(s.context,s.bitmap,status)) { painter.endNativePainting(); s.fallback("NativeImage-query",widget); return true; }
    if (!status.active) { painter.endNativePainting(); s.fallback("NativeImage-producer-disabled",widget); return true; }
    if (!status.shared) { painter.endNativePainting(); ++s.cpu_frames; s.report(); return false; }
    if (status.width!=surface.width() || status.height!=surface.height()) { painter.endNativePainting(); s.fallback("NativeImage-size",widget); return true; }
    if (status.serial!=image->serial) {
        if (!image_api().OH_NativeImage_UpdateSurfaceImage(image->native)
            && !image_api().OH_NativeImage_GetTransformMatrixV2(image->native,image->transform)) {
            image->valid=true; image->serial=status.serial; s.consecutive_waits=0;
        } else {
            ++s.waits; ++s.consecutive_waits;
            QTimer::singleShot(10,&widget,[guard=QPointer<QWidget>(&widget)] { if (guard) guard->update(); });
        }
    }
    if (image->valid && s.draw(gl,*image,QRectF(QPointF(0,0),painted),painted,transform,clips)) ++s.gpu_frames;
    painter.endNativePainting();
    if (s.consecutive_waits>100) s.fallback("NativeImage-acquire",widget);
    s.report(); return true;
}
}
