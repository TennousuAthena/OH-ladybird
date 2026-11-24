#pragma once

#include <QScreen>
#include <QtGui/qpa/qplatformscreen_p.h>
#include <window_manager/oh_display_manager.h>
#include <limits>

namespace Ladybird::OHOS {

inline qreal logical_pixels_per_vp(QScreen* screen, qreal device_pixel_ratio)
{
    if (!screen || device_pixel_ratio <= 0)
        return 1;
    auto* native = screen->nativeInterface<QNativeInterface::Private::QOhosScreen>();
    if (!native)
        return 1;
    auto id = native->displayId();
    if (!(id >= 0 && id <= std::numeric_limits<uint32_t>::max()))
        return 1;
    NativeDisplayManager_DisplayInfo* display = nullptr;
    if (OH_NativeDisplayManager_CreateDisplayById(static_cast<uint32_t>(id), &display) != DISPLAY_MANAGER_OK || !display)
        return 1;
    auto density = display->densityPixels;
    OH_NativeDisplayManager_DestroyDisplay(display);
    return density > 0 ? density / device_pixel_ratio : 1;
}

}
