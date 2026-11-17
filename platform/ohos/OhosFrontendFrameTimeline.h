// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QCoreApplication>
#include <QVariantMap>
#include <QWidget>
#include <QWindow>
#include <cstdint>
#include <dlfcn.h>

namespace OHLadybird {
class OhosFrontendFrameTimeline {
public:
    OhosFrontendFrameTimeline()
    {
        if (!QCoreApplication::instance()->property("ohosFrameTimelineEnabled").toBool()) return;
        static void* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL);
        if (!library) return;
        m_token_for = reinterpret_cast<Token>(dlsym(library, "LadybirdFrameTimelineToken"));
        m_now = reinterpret_cast<Now>(dlsym(library, "LadybirdFrameTimelineNow"));
        m_event = reinterpret_cast<Event>(dlsym(library, "LadybirdFrameTimelineEvent"));
        m_enabled = m_token_for && m_now && m_event;
    }
    void accept(uint64_t context, int bitmap)
    {
        if (!m_enabled) return;
        if (m_pending_token) m_event(m_pending_token, 10, m_now(), 0, 0);
        m_context = context;
        m_content_token = m_pending_token = m_token_for(context, bitmap);
    }
    uint64_t begin_paint()
    {
        if (!m_enabled) return 0;
        if (m_content_token) m_event(m_content_token, 2, m_now(), 0, 0);
        return m_content_token;
    }
    void end_paint(QWidget const& widget, uint64_t token)
    {
        if (!m_enabled) return;
        if (token) m_event(token, 3, m_now(), 0, 0);
        if (auto* window = widget.window()->windowHandle()) {
            window->setProperty("ohosFrameTimelineCallback", QVariant::fromValue<qulonglong>(reinterpret_cast<quintptr>(m_event)));
            auto tokens = window->property("ohosFrameTimelinePaintedTokens").toMap();
            // Zero means the view painted a newer, unsampled frame. The QPA
            // must then supersede any older sampled content for this context.
            tokens[QString::number(m_context)] = QVariant::fromValue<qulonglong>(token);
            window->setProperty("ohosFrameTimelinePaintedTokens", tokens);
        }
        if (m_pending_token == token) m_pending_token = 0;
    }
private:
    using Token = uint64_t (*)(uint64_t, int);
    using Now = uint64_t (*)();
    using Event = void (*)(uint64_t, int, uint64_t, uint64_t, int);
    Token m_token_for { nullptr };
    Now m_now { nullptr };
    Event m_event { nullptr };
    bool m_enabled { false };
    uint64_t m_pending_token { 0 }, m_content_token { 0 }, m_context { 0 };
};
}
