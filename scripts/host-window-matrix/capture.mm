#import <AppKit/AppKit.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#include <QApplication>
#include <QDir>
#include <QEventLoop>
#include <QFile>
#include <QFontInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QTimer>
#include <QToolButton>
#include <QWindow>

namespace {
struct Sample {
    int width, height, pointSize, inset;
};
constexpr Sample samples[] = { { 360, 780, 0, 0 }, { 600, 900, 0, 0 }, { 840, 1200, 0, 0 }, { 1280, 800, 0, 0 }, { 1920, 1080, 0, 0 },
    { 780, 360, 0, 0 }, { 360, 780, 24, 0 }, { 360, 780, 0, 28 }, { 319, 780, 0, 0 }, { 320, 780, 0, 0 }, { 599, 780, 0, 0 } };

QJsonArray rect(QRect value) { return { value.x(), value.y(), value.width(), value.height() }; }

void capture(QWidget* window, int index, QFont baseFont)
{
    if (index == std::size(samples)) {
        window->close();
        QCoreApplication::quit();
        return;
    }
    auto sample = samples[index];
    auto* toolbar = window->findChild<QWidget*>("LadybirdToolbarContainer");
    if (!toolbar)
        qFatal("WindowToolbar missing");
    auto font = baseFont;
    if (sample.pointSize)
        font.setPointSize(sample.pointSize);
    window->setFont(font);
    toolbar->setContentsMargins(sample.inset, 0, sample.inset, 0);
    window->resize(sample.width, sample.height);
    QTimer::singleShot(1500, window, [=] {
        auto safe = window->windowHandle()->safeAreaMargins();
        QJsonObject widgets;
        QJsonArray buttons;
        for (auto* child : window->findChildren<QWidget*>()) {
            QString name = child->objectName();
            QString type = child->metaObject()->className();
            bool button = qobject_cast<QToolButton*>(child) && toolbar->isAncestorOf(child);
            if (!button
                && !QStringList { "LadybirdToolbarContainer", "LadybirdNavigationToolbar", "LadybirdLocationEdit", "LadybirdTabStrip" }
                    .contains(name)
                && !type.endsWith("::WebContentView"))
                continue;
            QJsonObject data { { "class", type }, { "name", name }, { "visible", child->isVisible() },
                { "rect", rect(QRect(child->mapTo(window, QPoint()), child->size())) }, { "fontPx", QFontInfo(child->font()).pixelSize() },
                { "lineHeight", child->fontMetrics().height() } };
            if (button) {
                data.insert("label", child->accessibleName().isEmpty() ? child->toolTip() : child->accessibleName());
                buttons.append(data);
            } else if (!widgets.contains(name.isEmpty() ? type : name) || child->isVisible()) {
                widgets.insert(name.isEmpty() ? type : name, data);
            }
        }
        NSView* view = (__bridge NSView*)reinterpret_cast<void*>(window->winId());
        auto dir = QDir(qEnvironmentVariable("OH_MATRIX_OUTPUT"));
        auto stem = QString("%1-%2x%3").arg(index + 1).arg(sample.width).arg(sample.height);
        auto number = view.window.windowNumber;
        auto path = dir.filePath(stem + ".png").toNSString();
        QEventLoop loop;
        auto* wait = &loop;
        [SCShareableContent getCurrentProcessShareableContentWithCompletionHandler:^(SCShareableContent* content, NSError* error) {
            for (SCWindow* item in content.windows) {
                if (item.windowID != number)
                    continue;
                auto* filter = [[SCContentFilter alloc] initWithDesktopIndependentWindow:item];
                auto* config = [SCStreamConfiguration new];
                config.showsCursor = NO;
                config.ignoreShadowsSingleWindow = YES;
                config.width = lround(filter.contentRect.size.width * filter.pointPixelScale);
                config.height = lround(filter.contentRect.size.height * filter.pointPixelScale);
                [SCScreenshotManager captureImageWithFilter:filter
                                              configuration:config
                                          completionHandler:^(CGImageRef image, NSError* failure) {
                                              if (!image)
                                                  qFatal("Screenshot failed: %s", failure.localizedDescription.UTF8String);
                                              auto* bitmap = [[NSBitmapImageRep alloc] initWithCGImage:image];
                                              if (![[bitmap representationUsingType:NSBitmapImageFileTypePNG
                                                                         properties:@ {}] writeToFile:path atomically:YES])
                                                  qFatal("Cannot write PNG");
                                              QMetaObject::invokeMethod(wait, &QEventLoop::quit, Qt::QueuedConnection);
                                          }];
                return;
            }
            qFatal("Own NSWindow missing: %s", error.localizedDescription.UTF8String);
        }];
        QTimer::singleShot(15000, &loop, [] { qFatal("Timed out capturing own window"); });
        loop.exec();
        QJsonObject record { { "pid", QCoreApplication::applicationPid() }, { "windowNumber", static_cast<int>(number) },
            { "requested", QJsonArray { sample.width, sample.height } }, { "actual", rect(window->rect()) },
            { "dpr", window->devicePixelRatioF() }, { "title", window->windowTitle() },
            { "fontPt", QFontInfo(window->font()).pointSizeF() },
            { "systemSafeLTRB", QJsonArray { safe.left(), safe.top(), safe.right(), safe.bottom() } },
            { "controlledToolbarInsetPerSide", sample.inset }, { "toolbarContents", rect(toolbar->contentsRect()) }, { "widgets", widgets },
            { "buttons", buttons } };
        QFile output(dir.filePath(stem + ".json"));
        if (!output.open(QIODevice::WriteOnly) || output.write(QJsonDocument(record).toJson()) < 0)
            qFatal("Cannot write measurements");
        capture(window, index + 1, baseFont);
    });
}
}

void start_host_window_matrix()
{
    QTimer::singleShot(3500, qApp, [] {
        for (auto* window : QApplication::topLevelWidgets()) {
            if (window->isVisible() && window->inherits("Ladybird::BrowserWindow")) {
                capture(window, 0, window->font());
                return;
            }
        }
        qFatal("Visible BrowserWindow missing");
    });
}
