#pragma once

#include <QFontMetrics>
#include <QtMath>

namespace Ladybird::OHOS {

struct ToolbarMetrics {
    bool compact;
    bool separate_address;
    int target;

    static ToolbarMetrics for_window(int available, qreal logical_per_vp, QFontMetrics const& font)
    {
        auto target = qMax(qCeil(48 * logical_per_vp), font.height() + qCeil(12 * logical_per_vp));
        bool compact = available < 600 * logical_per_vp;
        bool separate = compact && (available < 320 * logical_per_vp || available < 3 * target + font.horizontalAdvance(QStringLiteral("example.com")) + qCeil(32 * logical_per_vp));
        return { compact, separate, target };
    }
};

}
