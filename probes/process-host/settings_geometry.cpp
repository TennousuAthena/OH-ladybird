#include <QApplication>
#include <QDebug>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QTimer>
#include <dlfcn.h>

static QJsonObject s_report;
static bool s_native_compositor_ipc = false;
static QString s_performance_mode;
static bool s_frame_timeline = false;
static unsigned s_page_gpu_fault = 0;
static void save_report() { }
#include "PerformanceOptions.h"
#include "ExperimentalFeatures.h"
#include "../../platform/ohos/OhosToolbarMetrics.h"

static bool check_dialog(QDialog& dialog, QSize available)
{
    if (dialog.width() > available.width() || dialog.height() > available.height()) {
        qWarning() << dialog.windowTitle() << dialog.size() << available;
        return false;
    }
    for (auto* button : dialog.findChildren<QPushButton*>()) {
        if (button->isVisible() && !dialog.rect().contains(QRect(button->mapTo(&dialog, QPoint()), button->size())))
            return false;
    }
    return true;
}

int main(int argc, char** argv)
{
    QApplication application(argc, argv);
    auto output = qEnvironmentVariable("OH_LADYBIRD_GEOMETRY_SCREENSHOTS");
    if (!output.isEmpty() && !QDir().mkpath(output))
        return 4;
    auto metrics = QApplication::fontMetrics();
    using Ladybird::OHOS::ToolbarMetrics;
    if (!ToolbarMetrics::for_window(319, 1, metrics).separate_address
        || !ToolbarMetrics::for_window(599, 1, metrics).compact
        || ToolbarMetrics::for_window(600, 1, metrics).compact
        || ToolbarMetrics::for_window(1200, 2, metrics).compact
        || ToolbarMetrics::for_window(720, 2, metrics).target < 96)
        return 5;
    for (const auto size : { QSize(360, 780), QSize(600, 900), QSize(840, 1200), QSize(1280, 800), QSize(1920, 1080), QSize(780, 360) }) {
        QWidget window;
        window.resize(size);
        window.show();
        show_performance_options(&window);
        application.processEvents();
        auto* dialog = window.findChild<QDialog*>();
        if (!dialog || !check_dialog(*dialog, size))
            return 1;
        // Only the user-facing experimental features appear; fixed release tuning stays hidden.
        if (dialog->findChild<QCheckBox*>("OHOSPerformanceOption_partialRepaint")
            || dialog->findChild<QCheckBox*>("OHOSPerformanceOption_gpuImageSharing"))
            return 7;
        // GPU acceleration is on by default and turns off without a confirmation; the remaining confirmations are
        // WebGL and JIT.
        auto* gpu = dialog->findChild<QCheckBox*>("OHOSPerformanceOption_pageGpuPainting");
        if (!gpu || !gpu->isChecked())
            return 8;
        for (auto const* control : { "OHOSExperimentalWebGL", "OHOSPerformanceOption_javascriptJit" }) {
            auto save = [&](QDialog& widget, QString suffix) {
                auto file = QStringLiteral("%1x%2-%3-%4.png").arg(size.width()).arg(size.height()).arg(QString::fromUtf8(control), suffix);
                return output.isEmpty() || widget.grab().save(QDir(output).filePath(file));
            };
            if (!save(*dialog, QStringLiteral("settings")))
                return 6;
            auto* checkbox = dialog->findChild<QCheckBox*>(control);
            if (!checkbox || checkbox->isChecked())
                return 2;
            bool confirmed_geometry = false;
            QTimer::singleShot(0, dialog, [&] {
                if (auto* consent = qobject_cast<QDialog*>(QApplication::activeModalWidget())) {
                    confirmed_geometry = check_dialog(*consent, size) && save(*consent, QStringLiteral("consent"));
                    consent->reject();
                }
            });
            checkbox->click();
            if (!confirmed_geometry || checkbox->isChecked())
                return 3;
        }
    }
}
