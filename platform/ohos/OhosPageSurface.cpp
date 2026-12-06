// SPDX-License-Identifier: BSD-2-Clause
#include "OhosPageSurface.h"
#include "ChildProcessManager.h"
#include "NativeCompositorIpc.h"
#include "ServicePolicy.h"
#include <hilog/log.h>
#include <native_window/external_window.h>
#include <QCoreApplication>
#include <QDynamicPropertyChangeEvent>
#include <QEvent>
#include <QPainter>
#include <QPointer>
#include <QRect>
#include <QVariantMap>
#include <QWidget>
#include <QWindow>
#include <algorithm>
#include <vector>

namespace Ladybird::OHOS {

namespace {
constexpr unsigned kLogDomain = 0xD004200;
constexpr char kLogTag[] = "LadybirdPageSurface";
}

struct OhosPageSurface::Impl final : public QObject {
    bool requested { QCoreApplication::instance()
        && QCoreApplication::instance()->property("ohosGpuImageSharingEnabled").toBool() };
    bool suppressed { false };
    bool hole_punched { false };
    uint64_t context_id { 0 };

    QPointer<QWidget> widget;
    QPointer<QWidget> top_level;
    std::vector<QPointer<QObject>> filtered_ancestors;

    std::unique_ptr<QWindow> child_window;
    QPointer<QWindow> parent_window;
    QRect last_geometry;

    OHNativeWindow* native_window { nullptr };
    OHNativeWindow* failed_window { nullptr };
    int32_t registered_pid { -1 };
    uint64_t registered_context { 0 };
    OHNativeWindow* registered_window { nullptr };
    std::shared_ptr<NativeCompositorIpc> registered_ipc;

    uint64_t direct_frames { 0 };
    uint64_t cpu_frames { 0 };

    ~Impl() override
    {
        unregister_current();
        remove_filters();
        if (child_window) {
            child_window->removeEventFilter(this);
            child_window->setVisible(false);
            child_window.reset();
        }
    }

    void remove_filters()
    {
        for (auto const& obj : filtered_ancestors) {
            if (obj) obj->removeEventFilter(this);
        }
        filtered_ancestors.clear();
    }

    void install_filters()
    {
        remove_filters();
        top_level = widget ? widget->window() : nullptr;
        for (QWidget* w = widget; w; w = w->parentWidget()) {
            w->installEventFilter(this);
            filtered_ancestors.emplace_back(w);
            if (w == top_level) break;
        }
    }

    void publish_metrics()
    {
        if (auto* app = QCoreApplication::instance()) {
            app->setProperty("ohosGpuImageSharingMetrics", QVariantMap {
                { "gpuFrames", QVariant::fromValue<qulonglong>(direct_frames) },
                { "cpuFrames", QVariant::fromValue<qulonglong>(cpu_frames) },
                { "compositorPid", registered_pid },
                { "directSurface", hole_punched },
            });
        }
    }

    void unregister_current()
    {
        if (registered_ipc && registered_context)
            registered_ipc->remove_window(registered_context, 0);
        registered_ipc.reset();
        registered_pid = -1;
        registered_context = 0;
        registered_window = nullptr;
    }

    void destroy_child_window()
    {
        unregister_current();
        native_window = nullptr;
        failed_window = nullptr;
        parent_window = nullptr;
        last_geometry = {};
        if (child_window) {
            child_window->removeEventFilter(this);
            child_window->setVisible(false);
            child_window.reset();
        }
        if (hole_punched) {
            hole_punched = false;
            if (widget) widget->update();
        }
    }

    void read_native_window_property()
    {
        if (!child_window) return;
        auto* nw = reinterpret_cast<OHNativeWindow*>(
            static_cast<quintptr>(child_window->property("ohosDirectNativeWindow").toULongLong()));
        if (nw == native_window) return;
        if (!nw) {
            unregister_current();
            native_window = nullptr;
            failed_window = nullptr;
            if (hole_punched) {
                hole_punched = false;
                if (widget) widget->update();
            }
            return;
        }
        native_window = nw;
        failed_window = nullptr;
        sync_registration();
    }

    void ensure_child_window()
    {
        if (!requested || suppressed || !widget) return;
        top_level = widget->window();
        QWindow* top_handle = top_level ? top_level->windowHandle() : nullptr;
        if (!top_handle) return;

        if (child_window && parent_window != top_handle)
            destroy_child_window();

        if (!child_window) {
            parent_window = top_handle;
            child_window = std::make_unique<QWindow>(top_handle);
            child_window->setFlags(Qt::FramelessWindowHint | Qt::WindowDoesNotAcceptFocus);
            child_window->setSurfaceType(QSurface::RasterSurface);
            child_window->setProperty("ohosDirectPageSurface", true);
            child_window->installEventFilter(this);
            QRect rect(widget->mapTo(top_level, QPoint(0, 0)), widget->size());
            if (!rect.isEmpty()) {
                child_window->setGeometry(rect);
                last_geometry = rect;
            }
            child_window->create();
            read_native_window_property();
        }
    }

    void sync_registration()
    {
        if (!requested || suppressed || !LadybirdGpuImageSharingActive() || !native_window || !context_id)
            return;
        if (failed_window == native_window)
            return;

        auto [pid, ipc] = ChildProcessManager::the().compositor_ipc();
        if (!ipc || pid <= 0)
            return;

        if (pid == registered_pid && context_id == registered_context && native_window == registered_window)
            return;

        if (registered_ipc && registered_pid == pid && registered_context && registered_context != context_id)
            registered_ipc->remove_window(registered_context, 0);

        qreal const dpr = widget ? widget->devicePixelRatioF() : 1.0;
        int32_t const w = std::max<int32_t>(1, qRound(last_geometry.width() * dpr));
        int32_t const h = std::max<int32_t>(1, qRound(last_geometry.height() * dpr));

        if (ipc->register_window(context_id, 0, w, h, native_window)) {
            registered_pid = pid;
            registered_ipc = ipc;
            registered_context = context_id;
            registered_window = native_window;
            OH_LOG_Print(LOG_APP, LOG_INFO, kLogDomain, kLogTag,
                "DirectSurface registered context=%{public}llu pid=%{public}d size=%{public}dx%{public}d",
                static_cast<unsigned long long>(context_id), pid, w, h);
            publish_metrics();
        } else {
            failed_window = native_window;
            OH_LOG_Print(LOG_APP, LOG_WARN, kLogDomain, kLogTag,
                "DirectSurface register_window failed context=%{public}llu pid=%{public}d",
                static_cast<unsigned long long>(context_id), pid);
        }
    }

    void sync_geometry_and_visibility()
    {
        if (!requested || !widget) return;
        top_level = widget->window();
        bool const active = !suppressed && LadybirdGpuImageSharingActive();
        bool const should_show = active && widget->isVisible() && !widget->size().isEmpty()
            && top_level && top_level->isVisible();

        if (should_show) {
            ensure_child_window();
            if (child_window) {
                QRect const rect(widget->mapTo(top_level, QPoint(0, 0)), widget->size());
                if (rect != last_geometry && !rect.isEmpty()) {
                    child_window->setGeometry(rect);
                    last_geometry = rect;
                }
                if (!child_window->isVisible())
                    child_window->setVisible(true);
                read_native_window_property();
                sync_registration();
            }
            return;
        }

        if (child_window && child_window->isVisible())
            child_window->setVisible(false);

        if (!active) {
            unregister_current();
            if (hole_punched) {
                hole_punched = false;
                widget->update();
            }
        }
    }

    bool eventFilter(QObject* watched, QEvent* event) override
    {
        if (child_window && watched == child_window.get()) {
            if (event->type() == QEvent::DynamicPropertyChange) {
                auto* prop = static_cast<QDynamicPropertyChangeEvent*>(event);
                if (prop->propertyName() == "ohosDirectNativeWindow")
                    read_native_window_property();
            }
            return false;
        }
        switch (event->type()) {
        case QEvent::ParentChange:
        case QEvent::WinIdChange:
            install_filters();
            sync_geometry_and_visibility();
            break;
        case QEvent::Move:
        case QEvent::Resize:
        case QEvent::Show:
        case QEvent::Hide:
        case QEvent::ShowToParent:
        case QEvent::HideToParent:
            sync_geometry_and_visibility();
            break;
        default:
            break;
        }
        return false;
    }
};

OhosPageSurface::OhosPageSurface() : m_impl(std::make_unique<Impl>()) { }
OhosPageSurface::~OhosPageSurface() = default;

void OhosPageSurface::attach(QWidget& widget)
{
    if (!m_impl->requested) return;
    if (m_impl->widget == &widget) return;
    m_impl->widget = &widget;
    m_impl->install_filters();
    m_impl->sync_geometry_and_visibility();
}

void OhosPageSurface::set_context_id(QWidget& widget, uint64_t context_id)
{
    if (!m_impl->requested || !context_id) return;
    attach(widget);
    if (m_impl->context_id != context_id) {
        m_impl->context_id = context_id;
        m_impl->sync_registration();
    }
}

void OhosPageSurface::set_suppressed(QWidget& widget, bool suppressed)
{
    if (!m_impl->requested) return;
    attach(widget);
    if (m_impl->suppressed == suppressed) return;
    m_impl->suppressed = suppressed;
    m_impl->sync_geometry_and_visibility();
}

bool OhosPageSurface::note_presented_frame(QWidget& widget, uint64_t context_id, bool presented_directly)
{
    if (!m_impl->requested) return false;
    attach(widget);
    if (context_id)
        m_impl->context_id = context_id;

    // Detect Compositor restart / newly arrived window handle.
    m_impl->sync_registration();

    if (presented_directly && !m_impl->suppressed && m_impl->native_window && m_impl->child_window) {
        ++m_impl->direct_frames;
        if (widget.isVisible() && !m_impl->child_window->isVisible())
            m_impl->sync_geometry_and_visibility();
        if (!m_impl->hole_punched) {
            m_impl->hole_punched = true;
            m_impl->publish_metrics();
            // Trigger ONE Qt paintEvent to clear the transparent hole.
            return false;
        }
        // Already hole-punched: skip Qt update() completely (0 paintEvents during scroll!).
        if (m_impl->direct_frames <= 3 || (m_impl->direct_frames % 120) == 0)
            m_impl->publish_metrics();
        return true;
    }

    ++m_impl->cpu_frames;
    if (m_impl->hole_punched) {
        m_impl->hole_punched = false;
        m_impl->sync_geometry_and_visibility();
        m_impl->publish_metrics();
    }
    return false;
}

bool OhosPageSurface::paint_hole(QPainter& painter, QWidget& widget) const
{
    if (!is_presenting_directly()) return false;
    painter.save();
    painter.setCompositionMode(QPainter::CompositionMode_Clear);
    painter.fillRect(widget.rect(), Qt::transparent);
    painter.restore();
    return true;
}

bool OhosPageSurface::is_presenting_directly() const
{
    return m_impl->requested && !m_impl->suppressed && m_impl->hole_punched
        && m_impl->native_window && m_impl->child_window;
}

bool OhosPageSurface::enabled() const
{
    return m_impl->requested;
}

}
