// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include "SettingsDialogLayout.h"
#include <QCheckBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFile>
#include <QLabel>
#include "ScrollReleaseDefaults.h"
#include <QMenu>
#include <QMessageBox>
#include <QPushButton>
#include <QPointer>
#include <QSignalBlocker>
#include <QVBoxLayout>

#ifndef OHOS_BROWSER_SETTINGS_DIRECTORY
#define OHOS_BROWSER_SETTINGS_DIRECTORY "/data/storage/el2/base/files/"
#endif
static constexpr char performance_options_path[] = OHOS_BROWSER_SETTINGS_DIRECTORY "browser-performance-options.json";
struct PerformanceOption {
    char const* key;
    char const* label;
    bool available;
};
static PerformanceOption performance_options[] {
    { "partialRepaint", "局部刷新", true },
#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
    { "batchedWebGLReadback", "WebGL 画面搬运优化（需已开启 WebGL）", true },
#endif
    { "frameScheduling", "减少窗口提交等待", true },
    { "highRefreshWindow", "软件窗口优先请求 120 Hz（需使用 VSync 提交）", true },
    { "earlyVsync", "绘制开始时提前请求 VSync（需使用软件窗口 VSync 提交）", true },
#ifdef OHOS_SKIA_GLES
    { "pageGpuPainting", "普通网页 GPU 绘制", true },
    { "gpuImageSharing", "GPU 图像共享（需普通网页 GPU 绘制）", true },
#else
    { "pageGpuPainting", "普通网页 GPU 绘制", false },
    { "gpuImageSharing", "GPU 图像共享", false },
#endif
    { "hardwareVideoDecode", "视频硬件解码", false },
    { "scriptAndMemory", "脚本与内存优化", false },
    { "webGcTwoThreads", "网页垃圾回收使用两个标记线程（含主标记线程）", true },
    { "javascriptJit", "JavaScript 即时编译（JIT）", true },
};
static QJsonObject s_active_performance_options;
static QJsonObject s_requested_performance_options;
static int s_partial_repaint_override = -1;
static int s_batched_readback_override = -1;
static int s_page_gpu_override = -1;
static int s_frame_scheduling_override = -1;
static int s_high_refresh_window_override = -1;
static int s_early_vsync_override = -1;
static int s_hardware_video_override = -1;
static int s_gpu_image_sharing_override = -1;
static int s_gpu_image_sharing_fault = 0;
static bool s_window_submit_fault = false;
static bool s_gpu_consent_check_cancel = false;
static bool s_performance_options_check = false;
static bool s_shared_lifecycle_check = false;
static bool s_reset_performance_test_settings = false;

static QJsonObject saved_performance_options()
{
    QJsonObject result;
    QFile file(QString::fromUtf8(performance_options_path));
    QJsonObject saved;
    bool gpu_consent = false;
    bool jit_consent = false;
    if (file.open(QIODevice::ReadOnly) && file.size() <= 4096) {
        auto document = QJsonDocument::fromJson(file.readAll()).object();
        if (document["schemaVersion"].toInt() == 1) {
            saved = document["options"].toObject();
            gpu_consent = document["pageGpuConsentVersion"].toInt() == 1;
            jit_consent = document["javascriptJitConsentVersion"].toInt() == 1;
        }
    }
    for (auto const& option : performance_options) {
        auto key = QString::fromUtf8(option.key);
        if (key == QStringLiteral("highRefreshWindow") && !saved.contains(key)) {
            result[key] = option.available && default_high_refresh_window;
            continue;
        }
        if (key == QStringLiteral("earlyVsync") && !saved.contains(key)) {
            result[key] = option.available && default_early_vsync;
            continue;
        }
        result[key] = option.available && saved[key].isBool() && saved[key].toBool()
            && (key != QStringLiteral("pageGpuPainting") || gpu_consent)
            && (key != QStringLiteral("javascriptJit") || jit_consent);
    }
    return result;
}

static bool save_performance_option(QString const& key, bool enabled)
{
    QJsonObject document;
    QFile source(QString::fromUtf8(performance_options_path));
    if (source.exists()) {
        if (!source.open(QIODevice::ReadOnly) || source.size() > 4096)
            return false;
        document = QJsonDocument::fromJson(source.readAll()).object();
        if (document["schemaVersion"].toInt() != 1 || !document["options"].isObject())
            return false;
    }
    auto options = document.value("options").toObject();
    options[key] = enabled;
    document["options"] = options;
    document["schemaVersion"] = 1;
    if (key == QStringLiteral("javascriptJit")) document["javascriptJitConsentVersion"] = enabled ? 1 : 0;
    if (key == QStringLiteral("pageGpuPainting")) document["pageGpuConsentVersion"] = enabled ? 1 : 0;
    auto bytes = QJsonDocument(document).toJson(QJsonDocument::Compact);
    if (bytes.size() > 4096) return false;
    QSaveFile file(QString::fromUtf8(performance_options_path));
    if (!file.open(QIODevice::WriteOnly))
        return false;
    file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    return file.write(bytes) == bytes.size() && file.commit();
}

static void configure_performance_options()
{
    struct AVCodec;
    bool hardware_video_available = false;
    auto* library = dlopen("libavcodec-ladybird.so", RTLD_NOW | RTLD_LOCAL);
    if (library) {
        auto find = reinterpret_cast<AVCodec const* (*)(char const*)>(dlsym(library, "avcodec_find_decoder_by_name"));
        hardware_video_available = find && find("h264_ohcodec") && find("hevc_ohcodec");
        for (auto& option : performance_options) {
            if (QByteArrayView(option.key) == "hardwareVideoDecode")
                option.available = hardware_video_available;
        }
        dlclose(library);
    }
    s_active_performance_options = saved_performance_options();
    if (s_partial_repaint_override >= 0)
        s_active_performance_options["partialRepaint"] = s_partial_repaint_override == 1;
    if (s_batched_readback_override >= 0)
        s_active_performance_options["batchedWebGLReadback"] = s_batched_readback_override == 1;
    if (s_page_gpu_override >= 0)
        s_active_performance_options["pageGpuPainting"] = s_page_gpu_override == 1;
    if (s_frame_scheduling_override >= 0)
        s_active_performance_options["frameScheduling"] = s_frame_scheduling_override == 1;
    if (s_gpu_image_sharing_override >= 0)
        s_active_performance_options["gpuImageSharing"] = s_gpu_image_sharing_override == 1;
    if (s_early_vsync_override >= 0)
        s_active_performance_options["earlyVsync"] = s_early_vsync_override == 1;
    s_requested_performance_options = s_active_performance_options;
    s_active_performance_options.remove("javascriptJit");
    qputenv("OH_LADYBIRD_WEB_GC_TWO_THREADS", s_requested_performance_options["webGcTwoThreads"].toBool() ? "1" : "0");
    qputenv("OH_LADYBIRD_JS_JIT_REQUESTED", s_requested_performance_options["javascriptJit"].toBool() ? "1" : "0");
    if (s_high_refresh_window_override >= 0) {
        s_active_performance_options["highRefreshWindow"] = s_high_refresh_window_override == 1;
        s_requested_performance_options["highRefreshWindow"] = s_high_refresh_window_override == 1;
        s_report["highRefreshWindowCommandLineOverride"] = s_high_refresh_window_override == 1;
    }
    if (s_hardware_video_override >= 0) {
        s_requested_performance_options["hardwareVideoDecode"] = s_hardware_video_override == 1;
        s_active_performance_options["hardwareVideoDecode"] = s_hardware_video_override == 1 && hardware_video_available;
        s_report["hardwareVideoDecodeCommandLineOverride"] = s_hardware_video_override == 1;
    }
    qputenv("OH_LADYBIRD_HIGH_REFRESH_WINDOW", s_active_performance_options["highRefreshWindow"].toBool() ? "1" : "0");
    auto early_vsync = s_active_performance_options["earlyVsync"].toBool();
    qputenv("OH_LADYBIRD_EARLY_VSYNC", early_vsync ? "1" : "0");
    s_report["earlyVsyncRequested"] = early_vsync;
    if (!s_report.contains("strideCopyRequested"))
        qputenv("OH_LADYBIRD_STRIDE_COPY", default_stride_copy ? "1" : "0");
    qputenv("OH_LADYBIRD_HARDWARE_VIDEO_DECODE", s_active_performance_options["hardwareVideoDecode"].toBool() ? "1" : "0");
    // A saved sharing preference never implicitly enables GPU painting or
    // bypasses its consent. Keep the saved value for the user's next restart.
    if (!s_active_performance_options["pageGpuPainting"].toBool())
        s_active_performance_options["gpuImageSharing"] = false;
    QJsonObject available;
    for (auto const& option : performance_options) available[QString::fromUtf8(option.key)] = option.available;
    s_report["performanceOptionsAvailable"] = available;
    s_report["performanceOptionsSaved"] = saved_performance_options();
    s_report["performanceOptionsActive"] = s_active_performance_options;
    s_report["performanceOptionsRequested"] = s_requested_performance_options;
    s_report["gpuImageSharingDependencySatisfied"] = s_active_performance_options["pageGpuPainting"].toBool();
    s_report["performanceOptionsCommandLineOverride"] = s_partial_repaint_override >= 0 || s_batched_readback_override >= 0 || s_page_gpu_override >= 0 || s_frame_scheduling_override >= 0 || s_gpu_image_sharing_override >= 0 || s_hardware_video_override >= 0 || s_high_refresh_window_override >= 0 || s_early_vsync_override >= 0;
    s_report["performanceOptionsFilePresent"] = QFile::exists(QString::fromUtf8(performance_options_path));
}

static QString jit_status_text()
{
    auto receipt = s_report.value("webContentJit").toObject();
    auto requested = s_requested_performance_options.value("javascriptJit").toBool();
    auto text = QStringLiteral("JIT 本次启动请求%1。").arg(requested ? QStringLiteral("开启") : QStringLiteral("关闭"));
    if (!receipt.value("active").isBool())
        return text + QStringLiteral("实际状态未知，尚无匹配的 WebContent 引擎回执。");
    static const QMap<QString, QString> reasons {
        {"disabled", "本次启动未请求开启"}, {"secure-shield", "系统处于坚盾守护模式"},
        {"mode-unknown", "无法确认系统安全模式"}, {"acl-denied", "网页进程缺少可执行内存权限"},
        {"acl-unknown", "无法查询网页进程权限"}, {"allocator-unsupported", "当前引擎尚不支持系统的可执行内存分配方式"},
        {"mmap-failed", "可执行内存映射失败"}, {"munmap-failed", "释放测试映射失败"},
        {"device-unsupported", "当前设备类型不支持自带引擎的 JIT 权限"},
        {"code-install-failed", "安装本机代码失败，已回退到解释器"}, {"active", "本机代码入口已就绪"}
    };
    auto reason = receipt.value("reason").toString();
    auto detail = reasons.value(reason, reason);
    auto error = receipt.value("errno").toInt();
    if (error)
        detail += QStringLiteral("（errno %1）").arg(error);
    return text + QStringLiteral("最近启动的 WebContent（PID %1）实际%2。原因：%3")
        .arg(receipt.value("pid").toInt()).arg(receipt.value("active").toBool() ? QStringLiteral("开启") : QStringLiteral("关闭"), detail);
}

static void receive_jit_status(char const* json)
{
    auto record = QJsonDocument::fromJson(QByteArray(json)).object();
    auto* app = QApplication::instance();
    if (!app) return;
    QMetaObject::invokeMethod(app, [record] {
        auto jit = record.value("libJsJit").toObject();
        auto requested = jit.value("requested");
        auto actual = jit.value("active");
        auto reason = jit.value("reason").toString();
        QJsonObject receipt;
        if (record.value("role").toString() == QStringLiteral("WebContent") && record.value("pid").toInt() > 0
            && requested.isBool() && requested == s_requested_performance_options.value("javascriptJit") && actual.isBool() && !reason.trimmed().isEmpty()) {
            receipt = jit;
            receipt["pid"] = record.value("pid");
        }
        s_report["webContentJit"] = receipt;
        s_active_performance_options["javascriptJit"] = receipt.value("active");
        s_report["performanceOptionsActive"] = s_active_performance_options;
        for (auto* window : QApplication::topLevelWidgets()) {
            if (auto* label = window->findChild<QLabel*>(QStringLiteral("OHOSJitStatus"))) label->setText(jit_status_text());
        }
        save_report();
    }, Qt::QueuedConnection);
}

static void show_performance_options(QWidget* window)
{
    if (auto* existing = window->findChild<QDialog*>(QStringLiteral("OHOSPerformanceOptions"))) {
        existing->show();
        existing->raise();
        return;
    }
    auto* dialog = new QDialog(window);
    dialog->setObjectName(QStringLiteral("OHOSPerformanceOptions"));
    dialog->setAttribute(Qt::WA_DeleteOnClose);
    dialog->setWindowTitle(QStringLiteral("性能优化（实验性）"));
    SettingsDialogLayout settings_layout(dialog);
    auto* layout = settings_layout.body;
    auto* description = new QLabel(QStringLiteral("各项优化独立开关，默认关闭。修改后完全退出并重新打开浏览器生效。若出现显示或播放异常，可关闭对应优化后重启。"), dialog);
    description->setWordWrap(true);
    layout->addWidget(description);
    auto* status = new QLabel(dialog);
    status->setObjectName(QStringLiteral("OHOSPerformanceOptionsStatus"));
    status->setWordWrap(true);
    auto refresh_status = [status] {
        auto saved = saved_performance_options();
        auto restart = saved != s_requested_performance_options;
        auto text = restart ? QStringLiteral("设置已保存，重启后生效。") : QStringLiteral("设置与本次启动一致。");
        if (saved["gpuImageSharing"].toBool() && !saved["pageGpuPainting"].toBool())
            text += QStringLiteral("\nGPU 图像共享需要先确认开启“普通网页 GPU 绘制”。目前已保存选择，但不会生效。");
        if (s_active_performance_options["gpuImageSharing"].toBool() && s_active_performance_options["frameScheduling"].toBool())
            text += QStringLiteral("\n本次使用 GPU 窗口；“减少窗口提交等待”仅适用于软件窗口，本次不生效。");
        if (QApplication::instance()->property("ohosPageGpuRuntimeFallback").toBool())
            text += QStringLiteral("\nGPU 绘制发生异常，本次已临时改用 CPU。保存的开关未改变；重启后会再尝试 GPU。");
        if (!QApplication::instance()->property("ohosGpuImageSharingFallbackReason").toString().isEmpty())
            text += QStringLiteral("\nGPU 图像共享发生异常，本次已停用并重新获取画面。保存的开关未改变；可关闭后重启恢复原显示路径。");
        status->setText(text);
        s_report["performanceOptionsSaved"] = saved;
        s_report["performanceOptionsRestartRequired"] = restart;
        save_report();
    };
    auto saved = saved_performance_options();
    for (auto const& option : performance_options) {
        auto key = QString::fromUtf8(option.key);
        auto label = QString::fromUtf8(option.label);
        auto* checkbox = new QCheckBox(option.available ? label : label + QStringLiteral("（尚未接入）"), dialog);
        checkbox->setObjectName(QStringLiteral("OHOSPerformanceOption_") + key);
        checkbox->setEnabled(option.available);
        checkbox->setChecked(saved[key].toBool());
        layout->addWidget(checkbox);
        if (key == QStringLiteral("javascriptJit")) {
            auto* effective = new QLabel(jit_status_text(), dialog);
            effective->setObjectName(QStringLiteral("OHOSJitStatus"));
            effective->setTextFormat(Qt::PlainText);
            effective->setWordWrap(true);
            layout->addWidget(effective);
        }
        if (!option.available)
            continue;
        QObject::connect(checkbox, &QCheckBox::toggled, dialog, [dialog, checkbox, key, refresh_status](bool enabled) {
            bool jit = key == QStringLiteral("javascriptJit");
            if (enabled && (jit || key == QStringLiteral("pageGpuPainting"))) {
                SettingsConsentDialog confirmation(dialog, jit ? QStringLiteral("OHOSJitConsent") : QStringLiteral("OHOSPageGpuConsent"),
                    jit ? QStringLiteral("开启 JavaScript 即时编译？") : QStringLiteral("开启实验性 GPU 绘制？"),
                    jit ? QStringLiteral("JIT 将网页脚本编译为机器码，需要系统允许网页进程使用可执行内存。这会增加运行不受信任脚本的风险，也可能造成标签页崩溃。确认仅保存请求，实际启用取决于引擎、签名权限和系统策略。完全退出并重新打开浏览器后生效。") : QStringLiteral("让显卡参与普通网页绘制，仍在试验中，可能出现显示异常或崩溃。\n\n开启后，负责绘图的进程会获得访问本应用数据和使用网络的权限；处理网页内容的进程仍保持隔离。确认开启，并在重启后生效？"));
                if (s_performance_options_check) {
                    QTimer::singleShot(0, &confirmation, [&confirmation, jit] {
                        (jit || s_gpu_consent_check_cancel ? confirmation.cancel : confirmation.accept_button)->click();
                    });
                }
                if (confirmation.exec() != QDialog::Accepted) {
                    QSignalBlocker blocker(checkbox);
                    checkbox->setChecked(false);
                    s_report[jit ? "javascriptJitConsentCancelled" : "pageGpuConsentCancelled"] = true;
                    return;
                }
                s_report[jit ? "javascriptJitConsentConfirmed" : "pageGpuConsentConfirmed"] = true;
            }
            if (!save_performance_option(key, enabled)) {
                QSignalBlocker blocker(checkbox);
                checkbox->setChecked(saved_performance_options()[key].toBool());
                QMessageBox::critical(dialog, QStringLiteral("未能保存"), QStringLiteral("设置保存失败，请稍后重试。"));
                return;
            }
            refresh_status();
        });
    }
    layout->addWidget(status);
    refresh_status();
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, dialog);
    buttons->button(QDialogButtonBox::Close)->setText(QStringLiteral("关闭"));
    QObject::connect(buttons, &QDialogButtonBox::rejected, dialog, &QDialog::close);
    settings_layout.show(dialog, window, buttons);
}

static void install_performance_options(QWidget* window)
{
    auto* menu = window->findChild<QMenu*>(QStringLiteral("LadybirdMenu"));
    if (!menu)
        menu = window->findChild<QMenu*>(QStringLiteral("OHOSBrowserMenu"));
    if (!menu || menu->property("performanceOptionsInstalled").toBool())
        return;
    menu->setProperty("performanceOptionsInstalled", true);
    auto* action = new QAction(QStringLiteral("性能优化（实验性）…"), menu);
    action->setObjectName(QStringLiteral("OHOSPerformanceOptionsAction"));
    auto actions = menu->actions();
    menu->insertAction(actions.isEmpty() ? nullptr : actions.last(), action);
    QObject::connect(action, &QAction::triggered, window, [window] { show_performance_options(window); });
    s_report["performanceOptionsMenuInstalled"] = true;
}

static void begin_performance_options_check()
{
    if (!s_performance_options_check) return;
    QTimer::singleShot(7000, [] {
        QJsonObject cases;
        for (auto* window : QApplication::topLevelWidgets()) {
            if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
            auto* action = window->findChild<QAction*>(QStringLiteral("OHOSPerformanceOptionsAction"));
            cases["menuActionAvailable"] = action != nullptr;
            if (!action) break;
            action->trigger();
            auto* dialog = window->findChild<QDialog*>(QStringLiteral("OHOSPerformanceOptions"));
            auto* checkbox = dialog ? dialog->findChild<QCheckBox*>(QStringLiteral("OHOSPerformanceOption_partialRepaint")) : nullptr;
            auto* status = dialog ? dialog->findChild<QLabel*>(QStringLiteral("OHOSPerformanceOptionsStatus")) : nullptr;
            cases["dialogAndControlVisible"] = dialog && dialog->isVisible() && checkbox && checkbox->isVisible() && checkbox->isEnabled() && status;
            if (!checkbox || !status) break;
            auto original = saved_performance_options();
            auto active = s_active_performance_options;
            cases["initialControlMatchesSaved"] = checkbox->isChecked() == original["partialRepaint"].toBool();
            bool unavailable_disabled = true;
            for (auto const& option : performance_options) {
                if (option.available) continue;
                auto* control = dialog->findChild<QCheckBox*>(QStringLiteral("OHOSPerformanceOption_") + QString::fromUtf8(option.key));
                unavailable_disabled = unavailable_disabled && control && !control->isEnabled() && !control->isChecked();
            }
            cases["unavailableControlsDisabled"] = unavailable_disabled;
            QFile file(QString::fromUtf8(performance_options_path));
            auto existed = file.exists();
            if (existed && !file.open(QIODevice::ReadOnly)) {
                cases["settingsBackupReadable"] = false;
                break;
            }
            auto bytes = existed ? file.readAll() : QByteArray {};
            file.close();
            checkbox->click();
            cases["actualControlPersistsChangedValue"] = saved_performance_options()["partialRepaint"].toBool() != original["partialRepaint"].toBool();
            cases["activePolicyUnchangedUntilRestart"] = s_active_performance_options == active;
            cases["restartNoticeAfterChange"] = status->text().contains(QStringLiteral("重启")) && s_report["performanceOptionsRestartRequired"].toBool();
            checkbox->click();
            cases["actualControlRestoresSavedValue"] = saved_performance_options() == original;
            bool restored = true;
            if (existed) {
                QSaveFile restore(QString::fromUtf8(performance_options_path));
                restored = restore.open(QIODevice::WriteOnly);
                if (restored) {
                    restore.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    restored = restore.write(bytes) == bytes.size() && restore.commit();
                }
            } else {
                restored = QFile::remove(QString::fromUtf8(performance_options_path));
            }
            cases["originalSettingsFileRestored"] = restored && saved_performance_options() == original;
            cases["restartStateRestored"] = s_report["performanceOptionsRestartRequired"].toBool() == (original != s_requested_performance_options);
            QJsonObject secondary;
            for (auto const& option : performance_options) {
                if (!option.available || QByteArrayView(option.key) == "partialRepaint") continue;
                auto key = QString::fromUtf8(option.key);
                auto* control = dialog->findChild<QCheckBox*>(QStringLiteral("OHOSPerformanceOption_") + key);
                bool verified = control && control->isEnabled() && control->isChecked() == original[key].toBool();
                if (verified && key == QStringLiteral("javascriptJit")) {
                    if (!control->isChecked()) {
                        control->click();
                        verified = !control->isChecked() && saved_performance_options() == original
                            && s_report["javascriptJitConsentCancelled"].toBool();
                    }
                } else if (verified) {
                    if (key == QStringLiteral("pageGpuPainting") && !control->isChecked()) {
                        s_gpu_consent_check_cancel = true;
                        control->click();
                        verified = !control->isChecked() && saved_performance_options() == original
                            && s_report["pageGpuConsentCancelled"].toBool();
                        s_gpu_consent_check_cancel = false;
                    }
                    control->click();
                    verified = saved_performance_options()[key].toBool() != original[key].toBool()
                        && s_active_performance_options == active;
                    control->click();
                    verified = verified && saved_performance_options() == original;
                }
                secondary[key] = verified;
            }
            // Secondary controls also create/write the preference file. Return
            // its exact original contents or absence after all real clicks.
            if (!secondary.isEmpty()) {
                bool exact_restore = false;
                if (existed) {
                    QSaveFile restore(QString::fromUtf8(performance_options_path));
                    if (restore.open(QIODevice::WriteOnly)) {
                        restore.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                        exact_restore = restore.write(bytes) == bytes.size() && restore.commit();
                    }
                } else {
                    exact_restore = QFile::remove(QString::fromUtf8(performance_options_path));
                }
                cases["originalSettingsFileRestored"] = cases["originalSettingsFileRestored"].toBool() && exact_restore;
            }
            bool secondary_passed = true;
            for (auto it = secondary.begin(); it != secondary.end(); ++it) secondary_passed = secondary_passed && it.value().toBool();
            cases["otherAvailableControlsCheck"] = secondary_passed;
            s_report["performanceOptionsSecondaryControls"] = secondary;
            s_report["performanceOptionsOriginalFilePresent"] = existed;
            s_report["performanceOptionsFilePresent"] = QFile::exists(QString::fromUtf8(performance_options_path));
            QPointer<QDialog> guarded(dialog);
            QTimer::singleShot(6000, [guarded] { if (guarded) guarded->close(); });
            break;
        }
        bool passed = cases.size() == 11;
        for (auto it = cases.begin(); it != cases.end(); ++it) passed = passed && it.value().toBool();
        s_report["performanceOptionsControlCheck"] = QJsonObject { {"passed", passed}, {"checks", cases},
            {"scope", "Actual Qt menu/dialog/checkbox persistence and pending-restart behavior; cold-start activation checked separately"} };
        save_report();
    });
}
