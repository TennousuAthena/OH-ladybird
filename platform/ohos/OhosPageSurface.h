// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#include <cstdint>
#include <memory>

class QPainter;
class QWidget;

namespace Ladybird::OHOS {

// Hosts a child ArkUI XComponent behind BrowserWindow's Qt surface (zIndex = 0,
// hit-test NONE) so the Compositor presents web frames directly to RenderService
// via eglSwapBuffers with zero Qt repaints or CPU readbacks during scrolling.
class OhosPageSurface final {
public:
    OhosPageSurface();
    ~OhosPageSurface();

    void attach(QWidget& widget);
    void set_context_id(QWidget& widget, uint64_t context_id);
    void set_suppressed(QWidget& widget, bool suppressed);

    // Called when a frame arrives from Compositor. Returns true if the page is
    // already hole-punched and presented directly (caller can skip Qt update()).
    bool note_presented_frame(QWidget& widget, uint64_t context_id, bool presented_directly);

    // Called at the start of WebContentView::paintEvent in logical widget coordinates.
    // Clears a transparent hole when direct presentation is active.
    bool paint_hole(QPainter& painter, QWidget& widget) const;

    bool is_presenting_directly() const;
    bool enabled() const;

private:
    struct Impl;
    std::unique_ptr<Impl> m_impl;
};

}
