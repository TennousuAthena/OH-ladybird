// SPDX-License-Identifier: BSD-2-Clause
// Diagnostic loader for the actual, separately built upstream Qt frontend.
#include <QApplication>
#include <QDateTime>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QSaveFile>
#include <QTimer>
#include <QUrl>
#include <QVBoxLayout>
#include <QWidget>
#include <QWindow>
#include <AbilityKit/native_child_process.h>
#include <cstdio>
#include <dlfcn.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <memory>

static QJsonObject s_report;
static bool s_explicit_initial_url = false;
static bool s_native_compositor_ipc = false;
static constexpr char report_path[] = "/data/storage/el2/base/files/browser-loader-report.json";
static void save_report();
#include "MediaCapabilities.h"
#include "PerformanceOptions.h"
#include "PerformanceDiagnostics.h"
#include "ExperimentalFeatures.h"
#include "Smoke.h"
#include "PerformanceWindowCheck.h"
#include "NativeImageSharingProbe.h"
#ifdef OH_LADYBIRD_WEBGL_SMOKE
#    include "WebGLSmoke.h"
#endif
#ifdef OH_LADYBIRD_WEBGL_VALIDATION
#    include "WebGLValidation.h"
#endif
#ifdef OH_LADYBIRD_WEBGL_CONSENT_SMOKE
#    include "WebGLConsentSmoke.h"
#endif

static bool s_disable_touch_gestures = false;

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

static void observe_browser_window()
{
    QApplication::instance()->setProperty("ohosGpuImageSharingEnabled", s_active_performance_options["gpuImageSharing"].toBool());
    QApplication::instance()->setProperty("ohosGpuImageSharingFault", s_gpu_image_sharing_fault);
    QApplication::instance()->setProperty("ohosSharedLifecycleCheck", s_shared_lifecycle_check);
    s_report["sharedLifecycleDiagnostic"] = s_shared_lifecycle_check;
    if (s_shared_lifecycle_check) {
        auto* frontend = dlopen("libLadybird.so", RTLD_NOW | RTLD_NOLOAD);
        auto start = frontend ? reinterpret_cast<void (*)()>(dlsym(frontend,"LadybirdOhosStartSharedDisplayValidation")) : nullptr;
        s_report["sharedLifecycleEntryAvailable"] = start != nullptr;
        if (start) start();
        if (frontend) dlclose(frontend);
    }
    s_report["gpuImageSharingFaultDiagnostic"] = s_gpu_image_sharing_fault;
    QApplication::instance()->setProperty("ohosTouchGesturesDisabled", s_disable_touch_gestures);
    s_report["touchGesturesDisabled"] = s_disable_touch_gestures;
    QApplication::instance()->setProperty("ohosPartialRepaintEnabled", s_active_performance_options["partialRepaint"].toBool());
    QApplication::instance()->setProperty("ohosPaintMetricsEnabled", !s_performance_mode.isEmpty() || s_performance_window_check || s_shared_lifecycle_check);
    QApplication::instance()->setProperty("ohosFrameTimelineEnabled", s_frame_timeline);
    QApplication::instance()->setProperty("ohosImmediateSoftwareFlush", s_active_performance_options["frameScheduling"].toBool());
    QApplication::instance()->setProperty("ohosWindowSubmitFault", s_window_submit_fault);
    s_report["windowSubmitFaultDiagnostic"] = s_window_submit_fault;
    auto* timer = new QTimer;
    timer->setInterval(5000);
    QObject::connect(timer, &QTimer::timeout, [] {
        QElapsedTimer observation_clock;
        observation_clock.start();
        QJsonArray windows;
        for (auto* window : QApplication::topLevelWidgets()) {
            if (!window->isVisible()) continue;
            if (QByteArray(window->metaObject()->className()) == "Ladybird::BrowserWindow")
                install_performance_options(window);
#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
            if (QByteArray(window->metaObject()->className()) == "Ladybird::BrowserWindow")
                install_experimental_features(window);
#endif
            QJsonObject item { {"class", window->metaObject()->className()}, {"title", window->windowTitle()},
                {"width", window->width()}, {"height", window->height()},
                {"lineEdits", window->findChildren<QLineEdit*>().size()} };
            int content_views = 0;
            for (auto* child : window->findChildren<QWidget*>())
                if (QByteArray(child->metaObject()->className()).contains("WebContentView")) ++content_views;
            item["webContentViews"] = content_views;
            QVariantMap touch_totals;
            for (auto* child : window->findChildren<QWidget*>()) {
                if (!QByteArray(child->metaObject()->className()).contains("WebContentView")) continue;
                auto stats = child->property("ohosTouchStats").toMap();
                for (auto it = stats.cbegin(); it != stats.cend(); ++it)
                    touch_totals[it.key()] = touch_totals.value(it.key()).toULongLong() + it.value().toULongLong();
            }
            if (!touch_totals.isEmpty()) {
                QJsonObject touch;
                for (auto it = touch_totals.cbegin(); it != touch_totals.cend(); ++it)
                    touch[it.key()] = static_cast<qint64>(it.value().toULongLong());
                item["touchGestures"] = touch;
            }
            if (auto* handle = window->windowHandle()) {
                auto safe = handle->safeAreaMargins();
                item["devicePixelRatio"] = handle->devicePixelRatio();
                item["safeAreaMargins"] = QJsonArray { safe.left(), safe.top(), safe.right(), safe.bottom() };
                item["fontHeight"] = window->fontMetrics().height();
                auto policy = handle->property("ohosSoftwareFlushVsyncEnabled");
                if (policy.isValid()) item["nativeWindowVsyncEnabled"] = policy.toBool();
                if (handle->property("ohosEarlyVsyncActive").isValid()) item["earlyVsyncActive"] = handle->property("ohosEarlyVsyncActive").toBool();
                item["nativeWindowSubmitFallback"] = handle->property("ohosImmediateFlushFallback").toBool();
                item["nativeWindowSubmitFaultConsumed"] = handle->property("ohosWindowSubmitFaultConsumed").toBool();
                item["nativeWindowGpuImageSharingBackend"] = handle->property("ohosGpuImageSharingGlBackingStore").toBool();
            }
            if (periodic_snapshots_enabled() && (window->objectName() == QStringLiteral("OHOSExperimentalFeatures")
                || window->objectName() == QStringLiteral("OHOSExperimentalWebGLConsent")
                || window->objectName() == QStringLiteral("OHOSPerformanceOptions"))) {
                auto path = window->objectName() == QStringLiteral("OHOSExperimentalFeatures")
                    ? QStringLiteral("/data/storage/el2/base/files/browser-experimental-settings.png")
                    : window->objectName() == QStringLiteral("OHOSPerformanceOptions")
                    ? QStringLiteral("/data/storage/el2/base/files/browser-performance-options.png")
                    : QStringLiteral("/data/storage/el2/base/files/browser-experimental-consent.png");
                QSaveFile snapshot(path);
                auto opened = snapshot.open(QIODevice::WriteOnly);
                if (opened)
                    snapshot.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                item["experimentalDialogSnapshotSaved"] = opened && window->grab().save(&snapshot, "PNG") && snapshot.commit();
            }
            if (content_views > 0) {
#ifdef OH_LADYBIRD_WEBGL_VALIDATION
                observe_webgl_validation(window->windowTitle());
#endif
                // HDC can read while the timer captures again. Commit the PNG
                // atomically so the collector receives a complete frame.
                if (periodic_snapshots_enabled()) {
                    QElapsedTimer snapshot_clock;
                    snapshot_clock.start();
                    QSaveFile snapshot(QStringLiteral("/data/storage/el2/base/files/browser-window.png"));
                    auto opened = snapshot.open(QIODevice::WriteOnly);
                    if (opened)
                        snapshot.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    item["snapshotSaved"] = opened && window->grab().save(&snapshot, "PNG") && snapshot.commit();
                    item["snapshotPid"] = static_cast<int>(getpid());
                    if (s_measurement_active) s_snapshot_us.push_back(snapshot_clock.nsecsElapsed() / 1000);
                }
            }
            windows.append(item);
        }
        s_report["qtEventLoopObserved"] = true;
        s_report["observationCount"] = s_report["observationCount"].toInt() + 1;
        s_report["windows"] = windows;
        report_page_gpu_runtime();
        save_report();
        if (s_measurement_active) s_observation_us.push_back(observation_clock.nsecsElapsed() / 1000);
    });
    timer->start();
    begin_performance_measurement();
    begin_performance_options_check();
    begin_performance_window_check();
    begin_native_image_sharing_probe();
#ifdef OH_LADYBIRD_BROWSER_SMOKE
    if (!s_explicit_initial_url && !s_performance_window_check)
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
}
Q_COREAPP_STARTUP_FUNCTION(observe_browser_window)

int main(int argc, char** argv)
{
    umask(0077);
    QByteArray initial_url("about:blank");
    for (int index = 1; index < argc; ++index) {
        QByteArray argument(argv[index]);
        if (argument == "--performance-early-vsync=on" || argument == "--performance-early-vsync=off") {
            if (s_report.contains("earlyVsyncRequested")) return 2;
            bool enabled = argument.endsWith("=on");
            if (!qputenv("OH_LADYBIRD_EARLY_VSYNC", enabled ? "1" : "0")) return 2;
            s_report["earlyVsyncRequested"] = enabled;
            continue;
        }
        if (argument == "--performance-stride-copy=on" || argument == "--performance-stride-copy=off") {
            if (s_report.contains("strideCopyRequested")) return 2;
            bool enabled = argument.endsWith("=on");
            if (!qputenv("OH_LADYBIRD_STRIDE_COPY", enabled ? "1" : "0")) return 2;
            s_report["strideCopyRequested"] = enabled;
            continue;
        }
        if (argument.startsWith("--diagnostic-run-id=")) {
            auto id = argument.mid(sizeof("--diagnostic-run-id=") - 1);
            if (s_report.contains("diagnosticRunId") || id.size() != 32) return 2;
            for (auto c : id)
                if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 2;
            s_report["diagnosticRunId"] = QString::fromLatin1(id);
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
        if (argument == "--native-image-sharing-probe=shared" || argument == "--native-image-sharing-probe=isolated") {
            if (s_native_image_probe >= 0) return 2;
            s_native_image_probe = argument.endsWith("=isolated") ? 1 : 0;
            continue;
        }
        if (argument == "--diagnostic-snapshots") {
            if (s_diagnostic_snapshots) return 2;
            s_diagnostic_snapshots = true;
            continue;
        }
        if (argument == "--performance-options-check") {
            if (s_performance_options_check) return 2;
            s_performance_options_check = true;
            continue;
        }
        if (argument == "--reset-performance-test-settings") {
            if (s_reset_performance_test_settings) return 2;
            s_reset_performance_test_settings = true;
            continue;
        }
        if (argument == "--performance-window-check") {
            if (s_performance_window_check) return 2;
            s_performance_window_check = true;
            continue;
        }
        if (argument == "--performance-shared-lifecycle-check") {
            if (s_shared_lifecycle_check) return 2;
            s_shared_lifecycle_check = true;
            continue;
        }
        if (argument == "--performance-baseline" || argument == "--performance-quiet") {
            if (!s_performance_mode.isEmpty()) return 2;
            s_performance_mode = argument == "--performance-baseline" ? QStringLiteral("baseline") : QStringLiteral("quiet");
            continue;
        }
        if (argument == "--performance-partial-repaint=on" || argument == "--performance-partial-repaint=off") {
            if (s_partial_repaint_override >= 0) return 2;
            s_partial_repaint_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-webgl-readback=on" || argument == "--performance-webgl-readback=off") {
            if (s_batched_readback_override >= 0) return 2;
            s_batched_readback_override = argument.endsWith("=on") ? 1 : 0;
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
        if (argument == "--performance-gpu-image-sharing-fault=consumer" || argument == "--performance-gpu-image-sharing-fault=window") {
            if (s_gpu_image_sharing_fault) return 2;
            s_gpu_image_sharing_fault = argument.endsWith("=consumer") ? 1 : 2;
            continue;
        }
        if (argument == "--performance-page-gpu-fault=init" || argument == "--performance-page-gpu-fault=loss") {
            if (s_page_gpu_fault) return 2;
            s_page_gpu_fault = argument.endsWith("=init") ? 1 : 2;
            continue;
        }
        if (argument == "--performance-frame-timeline") {
            if (s_frame_timeline) return 2;
            s_frame_timeline = true;
            continue;
        }
        if (argument == "--performance-frame-scheduling=on" || argument == "--performance-frame-scheduling=off") {
            if (s_frame_scheduling_override >= 0) return 2;
            s_frame_scheduling_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-high-refresh=on" || argument == "--performance-high-refresh=off") {
            if (s_high_refresh_window_override >= 0) return 2;
            s_high_refresh_window_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-hardware-video=on" || argument == "--performance-hardware-video=off") {
            if (s_hardware_video_override >= 0) return 2;
            s_hardware_video_override = argument.endsWith("=on") ? 1 : 0;
            continue;
        }
        if (argument == "--performance-window-submit-fault") {
            if (s_window_submit_fault) return 2;
            s_window_submit_fault = true;
            continue;
        }
        if (argument == "--performance-measure-ms=180000") {
            if (s_performance_measure_ms != 30000) return 2;
            s_performance_measure_ms = 180000;
            continue;
        }
        if (argument.startsWith("--performance-workload=")) {
            if (!s_performance_workload.isEmpty()) return 2;
            s_performance_workload = QString::fromUtf8(argument.mid(23));
            if (s_performance_workload != "webgl2" && s_performance_workload != "canvas2d" && s_performance_workload != "scroll"
                && s_performance_workload != "smallregion" && s_performance_workload != "gpu2d"
                && s_performance_workload != "gpurecovery") return 2;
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
    if (!s_performance_workload.isEmpty() && (s_performance_mode.isEmpty() || s_explicit_initial_url)) return 2;
    if (s_partial_repaint_override >= 0 && s_performance_mode.isEmpty() && !s_performance_window_check && !s_shared_lifecycle_check) return 2;
    if (s_batched_readback_override >= 0 && s_performance_mode.isEmpty() && !s_shared_lifecycle_check) return 2;
    if (s_disable_webgl_override && s_performance_mode.isEmpty() && !s_performance_window_check) return 2;
    if (s_page_gpu_override >= 0 && s_performance_mode.isEmpty() && !s_performance_window_check && !s_shared_lifecycle_check) return 2;
    if (s_gpu_image_sharing_override >= 0 && s_performance_mode.isEmpty() && !s_performance_window_check && !s_shared_lifecycle_check) return 2;
    if (s_gpu_image_sharing_override == 1 && s_page_gpu_override != 1) return 2;
    if (s_gpu_image_sharing_fault && (s_performance_mode.isEmpty() || s_gpu_image_sharing_override != 1
        || s_page_gpu_override != 1 || s_performance_workload != "gpurecovery")) return 2;
    if (s_page_gpu_fault && (s_performance_mode.isEmpty() || s_page_gpu_override != 1 || s_performance_workload != "gpurecovery")) return 2;
    if (s_frame_timeline && s_performance_mode.isEmpty()) return 2;
    if (s_frame_scheduling_override >= 0 && s_performance_mode.isEmpty() && !s_performance_window_check && !s_shared_lifecycle_check) return 2;
    if (s_shared_lifecycle_check && (!s_performance_mode.isEmpty() || s_performance_window_check || s_performance_options_check
        || s_reset_performance_test_settings || s_explicit_initial_url || s_native_image_probe >= 0 || s_native_compositor_ipc
        || s_page_gpu_override < 0 || s_gpu_image_sharing_override < 0)) return 2;
    if (s_window_submit_fault && s_gpu_image_sharing_override == 1) return 2;
    if (s_window_submit_fault && (s_performance_mode.isEmpty() || s_frame_scheduling_override != 1)) return 2;
    if (s_performance_measure_ms != 30000 && s_performance_mode.isEmpty()) return 2;
    if (s_performance_options_check && !s_diagnostic_snapshots) return 2;
    if (s_hardware_video_override >= 0 && (s_reset_performance_test_settings || s_performance_options_check)) return 2;
    if (s_high_refresh_window_override >= 0 && (s_reset_performance_test_settings || s_performance_options_check)) return 2;
    if (s_native_compositor_ipc && (s_performance_mode.isEmpty() || s_native_image_probe >= 0
        || s_performance_window_check || s_performance_options_check || s_reset_performance_test_settings)) return 2;
    if (s_reset_performance_test_settings && (!s_diagnostic_snapshots || s_performance_options_check || s_performance_window_check || !s_performance_mode.isEmpty() || s_explicit_initial_url)) return 2;
    if (s_performance_window_check && (!s_diagnostic_snapshots || !s_performance_mode.isEmpty() || s_performance_options_check || s_explicit_initial_url)) return 2;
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
        QLabel message(QStringLiteral("此设备的系统不支持原生子进程。Ladybird 需要独立进程运行网络服务和网页内容，因此无法打开网页。"));
        message.setWordWrap(true);
        layout.addWidget(&message);
        window.showMaximized();
        return application.exec();
    }
    s_report["stage"] = "loading upstream Qt frontend";
    s_report["periodicSnapshotsEnabled"] = periodic_snapshots_enabled();
    if (s_reset_performance_test_settings) {
        QFile settings(QString::fromUtf8(performance_options_path));
        auto removed = !settings.exists() || settings.remove();
        s_report["performanceOptionsTestResetPerformed"] = removed;
        if (!removed) { save_report(); return 1; }
    }
    configure_performance_options();
    s_report["nativeCompositorIpcDiagnostic"] = s_native_compositor_ipc;
    if (s_native_image_probe >= 0 && (!s_performance_mode.isEmpty() || s_performance_window_check
        || s_performance_options_check || s_reset_performance_test_settings || s_diagnostic_snapshots
        || s_explicit_initial_url || (s_native_image_probe == 0 && !saved_webgl_enabled()
            && !s_active_performance_options["pageGpuPainting"].toBool()))) {
        s_report["error"] = "Native image diagnostic requires an exclusive run and existing GPU consent for shared child";
        save_report(); return 2;
    }
    if (!s_performance_mode.isEmpty()) collect_media_capabilities();
    if (!configure_webgl_policy()) {
        s_report["error"] = "Native experimental policy configuration failed";
        save_report();
        return 1;
    }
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
    // Independent runtime opt-in. The default and every off comparison still
    // request the original CPU compositor. Both use the same private profile.
    char program[] = "Ladybird";
    char cpu[] = "--force-cpu-painting";
    char profile_option[] = "--profile-path";
    char profile[] = "/data/storage/el2/base/files/browser-profile";
    char content_lists[] = "--disable-content-blocker";
    std::vector<char*> arguments { program };
    char screenshot_option[] = "--screenshot-path";
    char screenshot_file[] = "/data/storage/el2/base/files/browser-shared-lifecycle-current.png";
    if (s_shared_lifecycle_check) { arguments.push_back(screenshot_option); arguments.push_back(screenshot_file); }
    if (!s_active_performance_options["pageGpuPainting"].toBool()) arguments.push_back(cpu);
    for (auto* item : { profile_option, profile, content_lists, initial_url.data() }) arguments.push_back(item);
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
