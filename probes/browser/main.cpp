// SPDX-License-Identifier: BSD-2-Clause
// Native HarmonyOS launcher for Ladybird's Qt frontend.
#include <QApplication>
#include <QDateTime>
#include <QEvent>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QLocale>
#include <QSaveFile>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>
#include <QWidget>
#include <QWindow>
#include <AbilityKit/native_child_process.h>
#include <BasicServicesKit/time_service.h>
#include <cstdio>
#include <dlfcn.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

static QJsonObject s_report;
static bool s_explicit_initial_url = false;
static bool s_native_compositor_ipc = false;
static bool s_frame_timeline = false;
static unsigned s_page_gpu_fault = 0;
static bool s_disable_touch_gestures = false;
static bool s_diagnostic_snapshots = false;
static QByteArray s_ui_language_override;
static constexpr char report_path[] = "/data/storage/el2/base/files/browser-loader-report.json";
static void save_report();

#include "PerformanceOptions.h"
#include "ExperimentalFeatures.h"
#if defined(OH_LADYBIRD_BROWSER_SMOKE) || defined(OH_LADYBIRD_WEBGL_SMOKE) || defined(OH_LADYBIRD_WEBGL_VALIDATION) || defined(OH_LADYBIRD_WEBGL_CONSENT_SMOKE)
#    include "Smoke.h"
#endif
#ifdef OH_LADYBIRD_WEBGL_SMOKE
#    include "WebGLSmoke.h"
#endif
#ifdef OH_LADYBIRD_WEBGL_VALIDATION
#    include "WebGLValidation.h"
#endif
#ifdef OH_LADYBIRD_WEBGL_CONSENT_SMOKE
#    include "WebGLConsentSmoke.h"
#endif

static void configure_ui_language()
{
    auto const languages = QLocale::system().uiLanguages();
    QList<QByteArray> tags;
    for (auto const& language : languages)
        tags.append(language.toUtf8());
    std::vector<char const*> pointers;
    for (auto const& tag : tags)
        pointers.push_back(tag.constData());
    auto const& functions = ui_language_functions();
    auto const* language = functions.configure
        ? functions.configure(pointers.data(), pointers.size(), s_ui_language_override.isEmpty() ? nullptr : s_ui_language_override.constData())
        : "en";
    s_report["uiLanguage"] = QString::fromUtf8(language);
    s_report["uiTranslations"] = static_cast<qint64>(functions.translation_count ? functions.translation_count() : 0);
    s_report["systemUILanguages"] = QJsonArray::fromStringList(languages);
    s_report["systemLocale"] = QLocale::system().name();
    static UICatalogTranslator translator;
    QCoreApplication::installTranslator(&translator);
}

static void save_report()
{
    s_report["pid"] = static_cast<int>(getpid());
    s_report["capturedAt"] = QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs);
    QSaveFile file(QString::fromUtf8(report_path));
    if (file.open(QIODevice::WriteOnly)) {
        file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        file.write(QJsonDocument(s_report).toJson(QJsonDocument::Indented));
        file.commit();
    }
}

// Install the Experimental Features menu action on each BrowserWindow when it is
// first shown — zero polling timers and zero periodic disk writes during browsing.
class BrowserWindowMenuInstaller final : public QObject {
public:
    using QObject::QObject;
    bool eventFilter(QObject* object, QEvent* event) override
    {
        if (event->type() != QEvent::Show)
            return false;
        auto* widget = qobject_cast<QWidget*>(object);
        if (widget && QByteArray(widget->metaObject()->className()) == "Ladybird::BrowserWindow")
            install_performance_options(widget);
        return false;
    }
};

// Raise the Qt UI thread to interactive QoS (libqos, API 12), matching the Compositor thread.
static int request_interactive_thread_qos()
{
    static constexpr int qos_user_interactive = 5;
    auto* library = dlopen("libqos.so", RTLD_NOW | RTLD_LOCAL);
    if (!library) return -1;
    auto set_thread_qos = reinterpret_cast<int (*)(int)>(dlsym(library, "OH_QoS_SetThreadQoS"));
    return set_thread_qos ? set_thread_qos(qos_user_interactive) : -2;
}

static void observe_browser_window()
{
    configure_ui_language();
    s_report["qtMainThreadInteractiveQoS"] = request_interactive_thread_qos();
    auto* app = QApplication::instance();
    app->setProperty("ohosGpuImageSharingEnabled", s_active_performance_options["gpuImageSharing"].toBool());
    app->setProperty("ohosPageGpuRequested", s_active_performance_options["pageGpuPainting"].toBool());
    app->setProperty("ohosTouchGesturesDisabled", s_disable_touch_gestures);
    app->setProperty("ohosFrameTimelineEnabled", s_frame_timeline);
    app->installEventFilter(new BrowserWindowMenuInstaller(app));
#ifdef OH_LADYBIRD_BROWSER_SMOKE
    if (!s_explicit_initial_url)
        begin_browser_smoke();
#endif
#ifdef OH_LADYBIRD_WEBGL_SMOKE
#    ifdef OH_LADYBIRD_WEBGL_VALIDATION
    if (!s_explicit_initial_url)
        begin_webgl_validation();
#    else
    if (!s_explicit_initial_url)
        begin_webgl_smoke();
#    endif
#endif
#ifdef OH_LADYBIRD_WEBGL_CONSENT_SMOKE
    begin_webgl_consent_smoke();
#endif
    if (s_diagnostic_snapshots) {
        auto* timer = new QTimer(app);
        timer->setInterval(5000);
        QObject::connect(timer, &QTimer::timeout, [] {
            for (auto* window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow")
                    continue;
                QSaveFile snapshot(QStringLiteral("/data/storage/el2/base/files/browser-window.png"));
                if (snapshot.open(QIODevice::WriteOnly)) {
                    snapshot.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    if (window->grab().save(&snapshot, "PNG")) snapshot.commit();
                }
            }
            save_report();
        });
        timer->start();
    }
}
Q_COREAPP_STARTUP_FUNCTION(observe_browser_window)

static void configure_system_time_zone()
{
    char zone[128] {};
    if (OH_TimeService_GetTimeZone(zone, sizeof(zone)) != TIMESERVICE_ERR_OK || !zone[0]) {
        qunsetenv("OH_LADYBIRD_TIME_ZONE");
        return;
    }
    qputenv("OH_LADYBIRD_TIME_ZONE", zone);
    s_report["systemTimeZone"] = QString::fromUtf8(zone);
}

int main(int argc, char** argv)
{
    umask(0077);
    QByteArray initial_url("about:blank");
    for (int index = 1; index < argc; ++index) {
        QByteArray argument(argv[index]);
        if (argument.startsWith("--ui-language=")) {
            if (!s_ui_language_override.isEmpty()) return 2;
            s_ui_language_override = argument.mid(sizeof("--ui-language=") - 1);
            if (s_ui_language_override.isEmpty() || s_ui_language_override.size() > 35) return 2;
            continue;
        }
        if (argument == "--disable-touch-gestures") {
            if (s_disable_touch_gestures) return 2;
            s_disable_touch_gestures = true;
            continue;
        }
        if (argument == "--native-compositor-ipc") {
            if (s_native_compositor_ipc) return 2;
            s_native_compositor_ipc = true;
            continue;
        }
        if (argument == "--diagnostic-snapshots") {
            if (s_diagnostic_snapshots) return 2;
            s_diagnostic_snapshots = true;
            continue;
        }
        if (argument == "--reset-performance-test-settings") {
            if (s_reset_performance_test_settings) return 2;
            s_reset_performance_test_settings = true;
            continue;
        }
        if (argument == "--performance-disable-webgl") {
            if (s_disable_webgl_override) return 2;
            s_disable_webgl_override = true;
            continue;
        }
        if (argument == "--performance-page-gpu=on" || argument == "--performance-page-gpu=off") {
#ifndef OHOS_SKIA_GLES
            if (argument.endsWith("=on")) return 2;
#endif
            if (s_page_gpu_override >= 0) return 2;
            s_page_gpu_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-gpu-image-sharing=on" || argument == "--performance-gpu-image-sharing=off") {
#ifndef OHOS_SKIA_GLES
            if (argument.endsWith("=on")) return 2;
#endif
            if (s_gpu_image_sharing_override >= 0) return 2;
            s_gpu_image_sharing_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-hardware-video=on" || argument == "--performance-hardware-video=off") {
            if (s_hardware_video_override >= 0) return 2;
            s_hardware_video_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-frame-timeline") {
            if (s_frame_timeline) return 2;
            s_frame_timeline = true;
            continue;
        }
        if (argument == "--performance-page-gpu-fault=init" || argument == "--performance-page-gpu-fault=loss") {
            if (s_page_gpu_fault) return 2;
            s_page_gpu_fault = argument.endsWith("=init") ? 1 : 2;
            continue;
        }
        if (s_explicit_initial_url) return 2;
        auto url = QUrl(QString::fromUtf8(argument), QUrl::StrictMode);
        if (!url.isValid() || url.host().isEmpty() || !url.userInfo().isEmpty()
            || (url.scheme() != QStringLiteral("https") && url.scheme() != QStringLiteral("http")))
            return 2;
        initial_url = url.toEncoded();
        s_explicit_initial_url = true;
    }
    auto log = open("/data/storage/el2/base/files/browser-startup.log", O_CREAT | O_TRUNC | O_WRONLY | O_CLOEXEC, 0600);
    if (log >= 0) { (void)dup2(log, STDERR_FILENO); (void)dup2(log, STDOUT_FILENO); close(log); }
    if (!OH_Ability_IsNativeChildProcessSupported()) {
        s_report["stage"] = "native child processes unsupported";
        save_report();
        QApplication application(argc, argv);
        QWidget window;
        window.setWindowTitle(QStringLiteral("Ladybird"));
        QVBoxLayout layout(&window);
        layout.setContentsMargins(24, 24, 24, 24);
        QLabel message(ui_qstring("This device’s system doesn’t support native child processes. Ladybird needs separate processes for networking and web content, so it can’t open web pages."));
        message.setWordWrap(true);
        layout.addWidget(&message);
        window.showMaximized();
        return application.exec();
    }
    if (s_reset_performance_test_settings) {
        QFile settings(QString::fromUtf8(performance_options_path));
        auto removed = !settings.exists() || settings.remove();
        s_report["performanceOptionsTestResetPerformed"] = removed;
        if (!removed) { save_report(); return 1; }
    }
    configure_performance_options();
    if (!configure_webgl_policy()) {
        s_report["error"] = "Native experimental policy configuration failed";
        save_report();
        return 1;
    }
    configure_system_time_zone();
    save_report();
    auto* library = dlopen("libLadybird.so", RTLD_NOW | RTLD_LOCAL);
    if (!library) {
        s_report["error"] = QString::fromUtf8(dlerror()); save_report(); return 1;
    }
    using Main = int (*)(int, char**);
    auto entry = reinterpret_cast<Main>(dlsym(library, "main"));
    if (!entry || entry == &main) {
        s_report["error"] = "Original frontend main entry unavailable"; save_report(); return 1;
    }
    char program[] = "Ladybird";
    char cpu[] = "--force-cpu-painting";
    char profile_option[] = "--profile-path";
    char profile[] = "/data/storage/el2/base/files/browser-profile";
    char content_lists[] = "--disable-content-blocker";
    std::vector<char*> arguments { program };
    if (!s_active_performance_options["pageGpuPainting"].toBool()) arguments.push_back(cpu);
    for (auto* item : { profile_option, profile, content_lists }) arguments.push_back(item);
#if defined(OH_LADYBIRD_BROWSER_SMOKE) || defined(OH_LADYBIRD_WEBGL_SMOKE) || defined(OH_LADYBIRD_WEBGL_CONSENT_SMOKE)
    arguments.push_back(initial_url.data());
#else
    if (s_explicit_initial_url) arguments.push_back(initial_url.data());
#endif
    auto argument_count = static_cast<int>(arguments.size());
    arguments.push_back(nullptr);
    s_report["paintingBackendRequested"] = s_active_performance_options["pageGpuPainting"].toBool() ? "GPU" : "CPU";
    s_report["stage"] = "executing upstream Qt frontend";
    s_report["initialUrl"] = QString::fromUtf8(initial_url);
    save_report();
    auto result = entry(argument_count, arguments.data());
    s_report["stage"] = "upstream frontend returned";
    s_report["returnCode"] = result;
    save_report();
    return result;
}
