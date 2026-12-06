// GPU acceleration is on by default in GPU-capable packages: no file or a value saved while it was opt-in keeps it on,
// a choice made from the 实验性功能 page sticks, turning it on needs no consent dialog, and image sharing follows it.
#include <QApplication>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QTemporaryDir>
#include <QTimer>
#include <cassert>
#include <dlfcn.h>

static QJsonObject s_report;
static bool s_native_compositor_ipc = false;
static QString s_performance_mode;
static bool s_frame_timeline = false;
static unsigned s_page_gpu_fault = 0;
static void save_report() { }
#include "PerformanceOptions.h"
#include "ExperimentalFeatures.h"

static QByteArray contents()
{
    QFile file(QString::fromUtf8(performance_options_path));
    assert(file.open(QIODevice::ReadOnly));
    return file.readAll();
}

static void write_settings(QByteArray bytes)
{
    QFile file(QString::fromUtf8(performance_options_path));
    assert(file.open(QIODevice::WriteOnly) && file.write(bytes) == bytes.size());
}

static bool gpu_active()
{
    configure_performance_options();
    auto painting = s_active_performance_options["pageGpuPainting"].toBool();
    assert(s_active_performance_options["gpuImageSharing"].toBool() == painting);
    return painting;
}

int main(int argc, char** argv)
{
    QApplication app(argc, argv);
    QTemporaryDir directory;
    assert(directory.isValid() && QDir::setCurrent(directory.path()));

    assert(!QFile::exists(performance_options_path) && gpu_active());
    write_settings(R"({"schemaVersion":1,"options":{"pageGpuPainting":false,"gpuImageSharing":false},"pageGpuConsentVersion":0})");
    assert(gpu_active());

    QWidget window;
    show_performance_options(&window);
    auto* checkbox = window.findChild<QCheckBox*>("OHOSPerformanceOption_pageGpuPainting");
    assert(checkbox && checkbox->isChecked());
    bool modal = false;
    auto watch = [&] {
        QTimer::singleShot(0, &window, [&] {
            if (auto* dialog = QApplication::activeModalWidget()) {
                modal = true;
                dialog->close();
            }
        });
    };

    watch();
    checkbox->click();
    auto saved = QJsonDocument::fromJson(contents()).object();
    assert(!modal && !checkbox->isChecked());
    assert(saved["pageGpuChoiceVersion"].toInt() == 2 && !saved.contains("pageGpuConsentVersion"));
    assert(!saved["options"].toObject()["pageGpuPainting"].toBool() && !gpu_active());

    watch();
    checkbox->click();
    app.processEvents();
    assert(!modal && checkbox->isChecked() && gpu_active());

    auto bytes = contents();
    s_page_gpu_override = 0;
    assert(!gpu_active() && contents() == bytes);
    s_page_gpu_override = -1;
    assert(gpu_active());
    return 0;
}
