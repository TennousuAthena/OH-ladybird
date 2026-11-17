// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include "OhosFrontendFrameTimeline.h"

#include <AK/ScopeGuard.h>
#include <LibGfx/Rect.h>
#include <QCoreApplication>
#include <QElapsedTimer>
#include <QPaintEvent>
#include <QVariantMap>
#include <QWidget>
#include <cmath>

namespace OHLadybird {

// Only the OHOS Qt bitmap frontend uses this adapter. The engine's damage
// calculation and all other platforms keep their original paths.
class OhosRepaintAdapter {
public:
    OhosRepaintAdapter()
        : m_enabled(QCoreApplication::instance()->property("ohosPartialRepaintEnabled").toBool())
        , m_collect_metrics(QCoreApplication::instance()->property("ohosPaintMetricsEnabled").toBool())
    {
    }

    void accept_damage(Gfx::IntRect const& damage, uint64_t context, int bitmap)
    {
        m_timeline.accept(context, bitmap);
        m_pending_damage.unite(damage);
        if (m_collect_metrics)
            ++m_accepted_frames;
    }

    void request_full_repaint()
    {
        m_force_full = true;
        if (m_collect_metrics)
            ++m_full_requests;
    }

    void schedule_frame(QWidget& widget, double device_pixel_ratio)
    {
        if (!m_enabled || m_force_full || device_pixel_ratio <= 0) {
            request_full_repaint();
            widget.update();
            return;
        }
        if (m_pending_damage.is_empty())
            return;
        // Round outwards so fractional DPI cannot leave one-pixel seams.
        auto left = static_cast<int>(std::floor(m_pending_damage.x() / device_pixel_ratio));
        auto top = static_cast<int>(std::floor(m_pending_damage.y() / device_pixel_ratio));
        auto right = static_cast<int>(std::ceil(m_pending_damage.right() / device_pixel_ratio));
        auto bottom = static_cast<int>(std::ceil(m_pending_damage.bottom() / device_pixel_ratio));
        auto region = QRect(left, top, right - left, bottom - top).intersected(widget.rect());
        if (region.isEmpty())
            return;
        if (m_collect_metrics)
            ++m_partial_requests;
        widget.update(region);
    }

    auto observe_paint(QWidget const& widget, QPaintEvent const& event)
    {
        auto timeline_token = m_timeline.begin_paint();
        QElapsedTimer timer;
        quint64 region_pixels = 0;
        quint64 full_pixels = 0;
        if (m_collect_metrics) {
            timer.start();
            for (auto const& rect : event.region().intersected(widget.rect()))
                region_pixels += static_cast<quint64>(rect.width()) * rect.height();
            full_pixels = static_cast<quint64>(widget.width()) * widget.height();
        }
        // Declared before QPainter by the frontend hook, so elapsed time also
        // includes its destruction. It measures CPU painting, not presentation.
        return ScopeGuard([this, &widget, timeline_token, timer, region_pixels, full_pixels] {
            m_timeline.end_paint(widget, timeline_token);
            m_force_full = false;
            m_pending_damage = {};
            if (!m_collect_metrics)
                return;
            ++m_paint_events;
            m_region_pixels += region_pixels;
            m_full_pixels += full_pixels;
            m_paint_cpu_ns += static_cast<quint64>(timer.nsecsElapsed());
        });
    }

    QVariantMap metrics() const
    {
        return {
            { "enabled", m_collect_metrics },
            { "partialRepaintEnabled", m_enabled },
            { "acceptedFrames", QVariant::fromValue(m_accepted_frames) },
            { "fullUpdateRequests", QVariant::fromValue(m_full_requests) },
            { "partialUpdateRequests", QVariant::fromValue(m_partial_requests) },
            { "paintEvents", QVariant::fromValue(m_paint_events) },
            { "paintRegionLogicalPixels", QVariant::fromValue(m_region_pixels) },
            { "paintFullLogicalPixels", QVariant::fromValue(m_full_pixels) },
            { "paintCpuTotalNs", QVariant::fromValue(m_paint_cpu_ns) },
        };
    }

private:
    OhosFrontendFrameTimeline m_timeline;
    bool m_enabled { false };
    bool m_collect_metrics { false };
    bool m_force_full { true };
    Gfx::IntRect m_pending_damage;
    quint64 m_accepted_frames { 0 };
    quint64 m_full_requests { 0 };
    quint64 m_partial_requests { 0 };
    quint64 m_paint_events { 0 };
    quint64 m_region_pixels { 0 };
    quint64 m_full_pixels { 0 };
    quint64 m_paint_cpu_ns { 0 };
};

}
