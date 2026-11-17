// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QBackingStore>
#include <QImage>
#include <QPointer>
#include <QTabBar>
#include <qpa/qplatformbackingstore.h>

static bool s_performance_window_check = false;

static void begin_performance_window_check()
{
    if (!s_performance_window_check) return;
    begin_browser_smoke();
    QTimer::singleShot(16000, [] {
        auto* raw_window = smoke_browser_window();
        if (!raw_window) return;
        QPointer<QWidget> window(raw_window);
        auto original_size = window->size();
        auto* raw_bar = window->findChild<QTabBar*>();
        QPointer<QTabBar> bar(raw_bar);
        auto original_tab = bar ? bar->currentIndex() : -1;
        auto cases = std::make_shared<QJsonObject>();
        auto captures = std::make_shared<QJsonArray>();
        (*cases)["initialInputAndIme"] = window->windowTitle() == QStringLiteral("OH-Ladybird INPUT PASS - Ladybird");
        auto before_full = qt_paint_metric_totals()["fullUpdateRequests"].toDouble();
        auto capture = [window, captures](char const* name) {
            if (!window) return false;
            auto* store = window->backingStore();
            auto* device = store ? store->paintDevice() : nullptr;
            if (!device) return false;
            QImage captured;
            if (device->devType() == QInternal::Image) captured = *static_cast<QImage const*>(device);
            else if (store->handle()) captured = store->handle()->toImage();
            if (captured.isNull()) return false;
            captured.setDevicePixelRatio(device->devicePixelRatioF());
            auto const* image = &captured;
            auto path = QStringLiteral("/data/storage/el2/base/files/browser-window-check-") + QString::fromUtf8(name) + QStringLiteral(".png");
            QSaveFile file(path);
            bool saved = file.open(QIODevice::WriteOnly);
            if (saved) {
                file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                saved = image->save(&file, "PNG") && file.commit();
            }
            captures->append(QJsonObject { {"name", name}, {"saved", saved}, {"pid", static_cast<int>(getpid())},
                {"width", window->width()}, {"height", window->height()}, {"pixelWidth", image->width()},
                {"pixelHeight", image->height()}, {"dpr", image->devicePixelRatio()}, {"title", window->windowTitle()} });
            return saved;
        };
        (*cases)["initialBackingImage"] = capture("initial");
        window->resize(900, 640);
        QTimer::singleShot(2000, [window, capture, cases, before_full] {
            if (!window) return;
            (*cases)["growSize"] = window->size() == QSize(900, 640);
            (*cases)["resizeRequestedFullRefresh"] = qt_paint_metric_totals()["fullUpdateRequests"].toDouble() > before_full;
            (*cases)["grownBackingImage"] = capture("grown");
            window->resize(640, 500);
        });
        QTimer::singleShot(4000, [window, capture, cases] {
            if (!window) return;
            (*cases)["shrinkSize"] = window->size() == QSize(640, 500);
            (*cases)["shrunkBackingImage"] = capture("shrunk");
            window->showMaximized();
        });
        QTimer::singleShot(6500, [window, capture, cases] {
            if (!window) return;
            (*cases)["maximizedState"] = window->isMaximized();
            (*cases)["maximizedBackingImage"] = capture("maximized");
            window->showNormal();
        });
        QTimer::singleShot(8500, [window, capture, cases, bar, original_tab] {
            if (!window) return;
            (*cases)["restoredState"] = !window->isMaximized() && !window->isMinimized();
            (*cases)["restoredBackingImage"] = capture("restored");
            (*cases)["tabSwitchAvailable"] = bar && bar->count() >= 2 && original_tab >= 0;
            if (bar && bar->count() >= 2) bar->setCurrentIndex((original_tab + 1) % bar->count());
        });
        QTimer::singleShot(10500, [window, capture, cases, bar, original_tab] {
            if (!window) return;
            (*cases)["otherTabShown"] = bar && bar->currentIndex() != original_tab && !window->windowTitle().contains(QStringLiteral("INPUT PASS"));
            (*cases)["otherTabBackingImage"] = capture("other-tab");
            if (bar) bar->setCurrentIndex(original_tab);
        });
        QTimer::singleShot(12500, [window, capture, cases] {
            if (!window) return;
            (*cases)["inputTabRestored"] = window->windowTitle() == QStringLiteral("OH-Ladybird INPUT PASS - Ladybird");
            (*cases)["inputTabBackingImage"] = capture("input-tab");
            window->showMinimized();
        });
        QTimer::singleShot(14000, [window, cases] {
            if (!window) return;
            (*cases)["minimizedState"] = window->isMinimized();
            window->showNormal();
        });
        QTimer::singleShot(16500, [window, capture, cases, captures, original_size] {
            if (!window) return;
            (*cases)["minimizeRestoreState"] = !window->isMinimized() && window->isVisible();
            (*cases)["minimizeRestoreBackingImage"] = capture("minimize-restored");
            window->resize(original_size);
            bool passed = cases->size() == 19;
            for (auto it = cases->begin(); it != cases->end(); ++it) passed = passed && it.value().toBool();
            s_report["performanceWindowCheck"] = QJsonObject { {"passed", passed}, {"checks", *cases}, {"captures", *captures},
                {"partialRepaintEnabled", s_active_performance_options["partialRepaint"]},
                {"scope", "Actual Qt resize, maximize/restore, tab switch, minimize/restore and keyboard/IME fixture; backing-store raster or GL framebuffer saved; physical DPI changes require separate validation"} };
            save_report();
        });
    });
}
