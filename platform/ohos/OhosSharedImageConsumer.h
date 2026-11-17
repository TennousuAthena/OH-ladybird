// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/RefPtr.h>
#include <cstdint>
#include <memory>
class QPainter;
class QPaintEvent;
class QSize;
class QWidget;
namespace Gfx { class Bitmap; }
namespace Ladybird::OHOS {
class OhosSharedImageConsumer final {
public:
    OhosSharedImageConsumer();
    ~OhosSharedImageConsumer();
    void accept(uint64_t context, int32_t bitmap);
    bool paint(QPainter&, QWidget&, QPaintEvent const&, QSize const& surface, QSize const& painted);
    bool enabled() const;
    RefPtr<Gfx::Bitmap> capture_visible_bitmap(QWidget&) const;
private:
    struct Impl;
    std::unique_ptr<Impl> m_impl;
};
}
