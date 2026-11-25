#include <QtGui/QPaintEngine>
#include <QtGui/QPainter>
#include <array>
#include <cmath>
#include <cstdio>

enum class Version { Baseline, Candidate, MissingPrefill };
enum class Style { Solid, Translucent, Gradient };

static bool paint(QImage& image, QRect rect, QRegion const& damage, QBrush const& brush, Version version)
{
    QPainter painter(&image);
    painter.setClipRegion(damage);
    QRect interior = rect.adjusted(8, 8, -8, -8);
    bool bands = version == Version::Candidate && !interior.isEmpty() && image.devicePixelRatio() >= 1
        && painter.paintEngine()->type() == QPaintEngine::Raster && painter.worldTransform().isIdentity()
        && painter.opacity() == 1 && painter.compositionMode() == QPainter::CompositionMode_SourceOver
        && brush.style() == Qt::SolidPattern && brush.color().alpha() == 255;
    if (bands) {
        for (auto const& band : QRegion(rect).subtracted(interior))
            painter.fillRect(band, brush);
    } else if (version != Version::MissingPrefill) {
        painter.fillRect(rect, brush);
    }
    painter.setRenderHint(QPainter::Antialiasing);
    painter.setPen(QPen(QColor(22, 57, 93), 1));
    painter.setBrush(brush);
    painter.drawRoundedRect(QRectF(rect).adjusted(0.5, 0.5, -0.5, -0.5), 5.5, 5.5);
    return bands;
}

int main()
{
    int cases = 0, optimized = 0, controlDifferences = 0;
    std::array<long, 3> checked {}, differences {};
    long outside = 0, outsideChanged = 0;
    for (auto size : { QSize(73, 51), QSize(17, 17), QSize(16, 15) }) {
        QRect rect(QPoint(0, 0), size);
        QLinearGradient gradient(rect.topLeft(), rect.bottomRight());
        gradient.setColorAt(0, QColor(10, 140, 180, 127));
        gradient.setColorAt(1, QColor(230, 20, 91));
        for (double dpr : { 1., 1.25, 1.5, 1.9, 2. }) {
            QImage seed(qCeil(size.width() * dpr), qCeil(size.height() * dpr), QImage::Format_ARGB32_Premultiplied);
            seed.setDevicePixelRatio(dpr);
            for (int y = 0; y < seed.height(); ++y)
                for (int x = 0; x < seed.width(); ++x)
                    seed.setPixelColor(x, y, QColor(x % 256, y % 256, 171, (31 * x + y) % 256));
            for (auto style : { Style::Solid, Style::Translucent, Style::Gradient }) {
                QBrush brush = style == Style::Gradient ? QBrush(gradient) : QBrush(QColor(194, 76, 39, style == Style::Solid ? 255 : 128));
                for (auto damage : { QRegion(rect), QRegion(rect.adjusted(8, 8, -8, -8)),
                         QRegion(QRect(0, 0, 13, 11)) | QRect(rect.right() - 12, rect.bottom() - 10, 13, 11),
                         QRegion(QRect(6, 0, 5, size.height())) }) {
                    if (damage.isEmpty())
                        continue;
                    QImage previous = seed, candidate = seed, mask = seed;
                    mask.fill(Qt::transparent);
                    {
                        QPainter painter(&mask);
                        painter.setClipRegion(damage);
                        painter.fillRect(mask.rect(), Qt::white);
                    }
                    paint(previous, rect, damage, brush, Version::Baseline);
                    bool bands = paint(candidate, rect, damage, brush, Version::Candidate);
                    if (bands != (style == Style::Solid && !rect.adjusted(8, 8, -8, -8).isEmpty()))
                        return 2;
                    ++cases;
                    optimized += bands;
                    if (bands && damage == QRegion(rect)) {
                        QImage broken = seed;
                        paint(broken, rect, damage, brush, Version::MissingPrefill);
                        if (broken != previous)
                            ++controlDifferences;
                        else
                            return 3;
                    }
                    for (int y = 0; y < seed.height(); ++y) {
                        for (int x = 0; x < seed.width(); ++x) {
                            double dx = std::min(x + 0.5, size.width() * dpr - x - 0.5) / dpr;
                            double dy = std::min(y + 0.5, size.height() * dpr - y - 0.5) / dpr;
                            bool changed = previous.pixel(x, y) != candidate.pixel(x, y);
                            if (!mask.pixel(x, y)) {
                                ++outside;
                                outsideChanged += changed || previous.pixel(x, y) != seed.pixel(x, y);
                            } else {
                                int region = dx < 8 && dy < 8 ? 0 : dx < 8 || dy < 8 ? 1 : 2;
                                ++checked[region];
                                differences[region] += changed;
                            }
                        }
                    }
                }
            }
        }
    }
    std::printf("Qt=%s cases=%d bands=%d fallback=%d negativeControlsDetected=%d\n", qVersion(), cases, optimized, cases - optimized, controlDifferences);
    for (int region = 0; region < 3; ++region)
        std::printf("%s checked=%ld differences=%ld\n", std::array { "corners", "bands", "interior" }[region], checked[region], differences[region]);
    std::printf("outsideDamage checked=%ld violations=%ld\n", outside, outsideChanged);
    return outsideChanged || differences[0] || differences[1] || differences[2];
}
