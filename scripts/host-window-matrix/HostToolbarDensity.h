#pragma once
#include <QScreen>
namespace Ladybird::OHOS {
inline qreal logical_pixels_per_vp(QScreen*, qreal) { return 1; }
}
