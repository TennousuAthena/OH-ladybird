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

static void check_scroll_settings()
{
    QWidget window;
    show_performance_options(&window);
    auto* refresh = window.findChild<QCheckBox*>("OHOSPerformanceOption_highRefreshWindow");
    auto* early = window.findChild<QCheckBox*>("OHOSPerformanceOption_earlyVsync");
    assert(refresh && early && !refresh->isChecked() && !early->isChecked());
    auto check = [](bool hint, bool ahead) {
        assert(qgetenv("OH_LADYBIRD_HIGH_REFRESH_WINDOW") == (hint ? "1" : "0"));
        assert(qgetenv("OH_LADYBIRD_EARLY_VSYNC") == (ahead ? "1" : "0"));
        assert(s_report["earlyVsyncRequested"].toBool() == ahead);
    };
    check(false, false);
    early->click();
    check(false, false);
    configure_performance_options();
    check(false, true);
    auto saved = contents(performance_options_path);
    s_early_vsync_override = 0;
    s_high_refresh_window_override = 1;
    configure_performance_options();
    check(true, false);
    assert(contents(performance_options_path) == saved);
    s_early_vsync_override = s_high_refresh_window_override = -1;
    refresh->click();
    configure_performance_options();
    check(true, true);
    early->click();
    configure_performance_options();
    check(true, false);
    refresh->click();
    configure_performance_options();
    check(false, false);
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
    check_scroll_settings();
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
    assert(checkbox && !checkbox->isChecked() && label && label->text().contains("未知"));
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
    assert(label->text().contains("实际关闭") && label->text().contains("权限") && label->text().contains("71"));
    assert(s_report["webContentJit"].toObject().value("reason") == "acl-denied");
    jit["requested"] = false;
    ready["libJsJit"] = jit;
    LadybirdReportWebContentReady(QJsonDocument(ready).toJson(QJsonDocument::Compact).constData());
    app.processEvents();
    assert(label->text().contains("未知") && !s_active_performance_options.contains("javascriptJit"));
    LadybirdReportWebContentReady(R"({"role":"WebContent","pid":72,"libJsJit":{"requested":true,"active":true,"reason":"enabled","errno":0}})");
    app.processEvents();
    assert(label->text().contains("实际开启"));
    LadybirdReportWebContentReady(R"({"role":"WebContent","pid":73})");
    app.processEvents();
    assert(label->text().contains("未知") && !s_active_performance_options.contains("javascriptJit"));
    checkbox->click();
    assert(!saved_performance_options()["javascriptJit"].toBool() && qgetenv("OH_LADYBIRD_JS_JIT_REQUESTED") == "1");
    write_fixture(performance_options_path, R"({"schemaVersion":1,"options":{"javascriptJit":true}})");
    assert(!saved_performance_options()["javascriptJit"].toBool());
    assert(contents("browser-experimental.json") == experimental);
    assert(QDir::setCurrent(previous));
}
