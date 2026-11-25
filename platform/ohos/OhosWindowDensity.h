#pragma once

#include <QScreen>
#include <QtGui/qpa/qplatformscreen.h>
#include <QtGui/qpa/qplatformscreen_p.h>
#include <cmath>
#include <hilog/log.h>
#include <limits>
#include <window_manager/oh_display_manager.h>

namespace Ladybird::OHOS {

inline qreal logical_pixels_per_vp(QScreen* screen, qreal device_pixel_ratio)
{
    auto fallback = [device_pixel_ratio](char const* reason, double id = -1, int status = 0, double density = 0) -> qreal {
        OH_LOG_Print(LOG_APP, LOG_WARN, 0, "LBDensity", "reason=%{public}s displayId=%{public}.17g densityPixels=%{public}.9g dpr=%{public}.17g logicalPixelsPerVp=1 status=%{public}d", reason, id, density, device_pixel_ratio, status);
        return 1;
    };
    if (!screen)
        return fallback("missing-screen");
    if (!std::isfinite(device_pixel_ratio) || device_pixel_ratio <= 0)
        return fallback("invalid-dpr");
    auto* platform_screen = screen->handle();
    auto* native = dynamic_cast<QNativeInterface::Private::QOhosScreen*>(platform_screen);
    if (!native)
        return fallback(platform_screen ? "missing-ohos-interface" : "missing-platform-screen");
    auto id = native->displayId();
    if (!(id >= 0 && id <= std::numeric_limits<uint32_t>::max()) || id != static_cast<uint32_t>(id))
        return fallback("invalid-display-id", id);
    NativeDisplayManager_DisplayInfo* display = nullptr;
    auto status = OH_NativeDisplayManager_CreateDisplayById(static_cast<uint32_t>(id), &display);
    if (status != DISPLAY_MANAGER_OK || !display)
        return fallback("display-info-unavailable", id, status);
    auto density = display->densityPixels;
    OH_NativeDisplayManager_DestroyDisplay(display);
    if (!std::isfinite(density) || density <= 0)
        return fallback("invalid-density", id, status, density);
    auto ratio = density / device_pixel_ratio;
    if (!std::isfinite(ratio) || ratio <= 0)
        return fallback("invalid-ratio", id, status, density);
    OH_LOG_Print(LOG_APP, LOG_INFO, 0, "LBDensity", "reason=ok displayId=%{public}.17g densityPixels=%{public}.9g dpr=%{public}.17g logicalPixelsPerVp=%{public}.17g", id, density, device_pixel_ratio, ratio);
    return ratio;
}

}
