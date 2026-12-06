#include <QApplication>
#include <QDir>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>
#include <QTemporaryDir>
#include <QTimer>
#include <cassert>
#include <cstring>
#include <dlfcn.h>
#include "JsJitDiagnostic.h"
#include "ServicePolicy.h"

static QJsonObject s_report;
static bool s_native_compositor_ipc = false;
static QString s_performance_mode;
static bool s_frame_timeline = false;
static unsigned s_page_gpu_fault = 0;
static void save_report() { }
#include "PerformanceOptions.h"
#include "ExperimentalFeatures.h"

static QByteArray contents(char const* name)
{
    QFile file(QString::fromUtf8(name));
    assert(file.open(QIODevice::ReadOnly));
    return file.readAll();
}

static void write_fixture(char const* name, QByteArray bytes)
{
    QFile file(QString::fromUtf8(name));
    assert(file.open(QIODevice::WriteOnly));
    assert(file.write(bytes) == bytes.size());
}

// Dead legacy experimental tuning keys are never exposed in the UI and are ignored even if present in saved JSON.
static void check_legacy_tuning_ignored()
{
    QWidget window;
    show_performance_options(&window);
    for (auto const* hidden : { "OHOSPerformanceOption_highRefreshWindow", "OHOSPerformanceOption_earlyVsync",
             "OHOSPerformanceOption_partialRepaint", "OHOSPerformanceOption_frameScheduling",
             "OHOSPerformanceOption_webGcTwoThreads", "OHOSPerformanceOption_gpuImageSharing",
             "OHOSPerformanceOption_batchedWebGLReadback" })
        assert(!window.findChild<QCheckBox*>(hidden));
    write_fixture(performance_options_path, R"({"schemaVersion":1,"options":{"highRefreshWindow":true,"earlyVsync":true,)"
        R"("partialRepaint":true,"frameScheduling":true,"webGcTwoThreads":true,"gpuImageSharing":true}})");
    configure_performance_options();
    assert(!s_active_performance_options.contains("partialRepaint"));
    assert(!s_active_performance_options.contains("frameScheduling"));
    assert(!s_active_performance_options.contains("highRefreshWindow"));
    assert(!s_active_performance_options.contains("earlyVsync"));
    assert(!s_active_performance_options.contains("webGcTwoThreads"));
    assert(!s_active_performance_options["gpuImageSharing"].toBool());
    assert(QFile::remove(performance_options_path));
}

int main(int argc, char** argv)
{
    QApplication app(argc, argv);
    QWidget browser_window;
    QMenu browser_menu(&browser_window);
    browser_menu.setObjectName(QStringLiteral("LadybirdMenu"));
    install_performance_options(&browser_window);
    install_performance_options(&browser_window);
    assert(browser_menu.actions().size() == 1);
    assert(browser_menu.actions().first()->objectName() == QStringLiteral("OHOSPerformanceOptionsAction"));
    auto previous = QDir::currentPath();
    QTemporaryDir directory;
    assert(directory.isValid() && QDir::setCurrent(directory.path()));
    configure_performance_options();
    assert(qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "0" && !QFile::exists(performance_options_path));
    check_legacy_tuning_ignored();
    QByteArray legacy = "{  \"schemaVersion\":1, \"options\":{\"futureOption\":true}, \"futureKey\":17 }\r\n";
    QByteArray experimental = "{ \"webglEnabled\":true, \"webglConsentVersion\":2 }\n";
    write_fixture(performance_options_path, legacy);
    write_fixture("browser-experimental.json", experimental);
    assert(saved_webgl_enabled());
    configure_performance_options();
    QWidget window;
    show_performance_options(&window);
    auto* checkbox = window.findChild<QCheckBox*>("OHOSPerformanceOption_javascriptJit");
    auto* label = window.findChild<QLabel*>("OHOSJitStatus");
    assert(checkbox && !checkbox->isChecked() && label && label->text().isEmpty());
    auto consent = [&](bool accept) {
        QTimer::singleShot(0, &window, [&window, accept] {
            auto* dialog = window.findChild<QDialog*>("OHOSJitConsent");
            assert(dialog && dialog->isModal());
            if (accept) dialog->accept(); else dialog->reject();
        });
        checkbox->click();
    };
    consent(false);
    assert(!checkbox->isChecked() && contents(performance_options_path) == legacy);
    assert(contents("browser-experimental.json") == experimental);
    assert(saved_webgl_enabled());
    assert(save_performance_option("partialRepaint", true));
    assert(!contents(performance_options_path).contains("javascriptJit"));
    consent(true);
    assert(checkbox->isChecked() && s_report["performanceOptionsRestartRequired"].toBool());
    assert(qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "0");
    auto saved = QJsonDocument::fromJson(contents(performance_options_path)).object();
    assert(saved["futureKey"].toInt() == 17 && saved["options"].toObject()["futureOption"].toBool());
    configure_performance_options();
    assert(qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "1");
    using namespace Ladybird::OHOS;
    LadybirdSetWebContentReadyObserver(receive_jit_status);
    auto requested = qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "1";
    int error = 0;
    auto reason = JsJit::configure(requested, error, [] {
        return JsJit::check([] { return 0; }, [] { return 0; }, [] { return true; });
    }, []() -> int { std::abort(); });
    QJsonObject jit {{"requested", requested}, {"active", !std::strcmp(reason, "active")}, {"reason", reason}, {"errno", error}};
    QJsonObject ready {{"role", "WebContent"}, {"pid", 71}, {"libJsJit", jit}};
    LadybirdReportWebContentReady(QJsonDocument(ready).toJson(QJsonDocument::Compact).constData());
    app.processEvents();
    assert(label->text().contains("Not in effect") && label->text().contains("permission"));
    assert(s_report["webContentJit"].toObject().value("reason") == "acl-denied");
    jit["requested"] = false;
    ready["libJsJit"] = jit;
    LadybirdReportWebContentReady(QJsonDocument(ready).toJson(QJsonDocument::Compact).constData());
    app.processEvents();
    assert(label->text().contains("once a page has opened") && !s_active_performance_options.contains("javascriptJit"));
    LadybirdReportWebContentReady(R"({"role":"WebContent","pid":72,"libJsJit":{"requested":true,"active":true,"reason":"enabled","errno":0}})");
    app.processEvents();
    assert(label->text().startsWith("In effect"));
    LadybirdReportWebContentReady(R"({"role":"WebContent","pid":73})");
    app.processEvents();
    assert(label->text().contains("once a page has opened") && !s_active_performance_options.contains("javascriptJit"));
    checkbox->click();
    assert(!saved_performance_options()["javascriptJit"].toBool() && qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "1");
    write_fixture(performance_options_path, R"({"schemaVersion":1,"options":{"javascriptJit":true}})");
    assert(!saved_performance_options()["javascriptJit"].toBool());
    assert(contents("browser-experimental.json") == experimental);
    assert(QDir::setCurrent(previous));
}
