#include <QApplication>
#include <QDebug>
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
    for (const auto size : { QSize(360, 780), QSize(600, 900), QSize(840, 1200), QSize(1280, 800), QSize(1920, 1080), QSize(780, 360) }) {
        for (bool performance : { false, true }) {
            QWidget window;
            window.resize(size);
            window.show();
            (performance ? show_performance_options : show_experimental_features)(&window);
            application.processEvents();
            auto* dialog = window.findChild<QDialog*>();
            if (!dialog || !check_dialog(*dialog, size))
                return 1;
            auto* checkbox = dialog->findChild<QCheckBox*>(performance ? "OHOSPerformanceOption_pageGpuPainting" : "OHOSExperimentalWebGL");
            if (!checkbox || checkbox->isChecked())
                return 2;
            bool confirmed_geometry = false;
            QTimer::singleShot(0, dialog, [&] {
                if (auto* consent = qobject_cast<QDialog*>(QApplication::activeModalWidget())) {
                    confirmed_geometry = check_dialog(*consent, size);
                    consent->reject();
                }
            });
            checkbox->click();
            if (!confirmed_geometry || checkbox->isChecked())
                return 3;
        }
    }
}
