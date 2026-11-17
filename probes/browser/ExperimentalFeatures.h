// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QCheckBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFile>
#include <QLabel>
#include <QMenu>
#include <QMessageBox>
#include <QPushButton>
#include <QSignalBlocker>
#include <QVBoxLayout>
#include <time.h>

static constexpr char experimental_settings_path[] = "/data/storage/el2/base/files/browser-experimental.json";
static bool s_webgl_enabled = false;
static bool s_disable_webgl_override = false;
static constexpr int webgl_consent_version = 2;

static bool saved_webgl_enabled()
{
    QFile file(QString::fromUtf8(experimental_settings_path));
    if (!file.open(QIODevice::ReadOnly) || file.size() > 4096)
        return false;
    auto value = QJsonDocument::fromJson(file.readAll()).object();
    return value["webglConsentVersion"].toInt() == webgl_consent_version && value["webglEnabled"].isBool()
        && value["webglEnabled"].toBool();
}

static bool save_webgl_setting(bool enabled)
{
    QSaveFile file(QString::fromUtf8(experimental_settings_path));
    if (!file.open(QIODevice::WriteOnly))
        return false;
    file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    auto bytes = QJsonDocument(QJsonObject { {"webglConsentVersion", webgl_consent_version}, {"webglEnabled", enabled} }).toJson();
    return file.write(bytes) == bytes.size() && file.commit();
}

static bool configure_webgl_policy()
{
    auto* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL);
    using Configure = bool (*)(bool);
    auto configure = library ? reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigureExperimentalWebGL")) : nullptr;
    if (!configure)
        return false;
#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
    s_webgl_enabled = saved_webgl_enabled();
#endif
    if (s_disable_webgl_override) s_webgl_enabled = false;
    s_report["experimentalWebGLCommandLineDisabled"] = s_disable_webgl_override;
    if (!configure(s_webgl_enabled))
        return false;
    auto configure_readback = reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigureBatchedWebGLReadback"));
    if (!configure_readback || !configure_readback(s_active_performance_options["batchedWebGLReadback"].toBool()))
        return false;
    auto configure_gpu = reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigurePageGpuPainting"));
    if (!configure_gpu || !configure_gpu(s_active_performance_options["pageGpuPainting"].toBool())) return false;
    auto configure_ipc = reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigureCompositorIpc"));
    if (!configure_ipc || !configure_ipc(s_native_compositor_ipc || s_active_performance_options["gpuImageSharing"].toBool())) return false;
    auto configure_sharing = reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigureGpuImageSharing"));
    if (!configure_sharing || !configure_sharing(s_active_performance_options["gpuImageSharing"].toBool())) return false;
    auto configure_metrics = reinterpret_cast<Configure>(dlsym(library, "LadybirdConfigurePaintingMetrics"));
    if (!configure_metrics || !configure_metrics(!s_performance_mode.isEmpty() || s_shared_lifecycle_check)) return false;
    auto configure_timeline = reinterpret_cast<bool (*)(bool, uint64_t)>(dlsym(library, "LadybirdConfigureFrameTimeline"));
    uint64_t timeline_warmup_end = 0;
    if (s_frame_timeline) {
        timespec now {};
        clock_gettime(CLOCK_MONOTONIC, &now);
        timeline_warmup_end = static_cast<uint64_t>(now.tv_sec) * 1000000000 + now.tv_nsec + 15000000000;
    }
    if (!configure_timeline || !configure_timeline(s_frame_timeline, timeline_warmup_end)) return false;
    s_report["frameTimelineDiagnostic"] = s_frame_timeline;
    auto configure_fault = reinterpret_cast<bool (*)(unsigned)>(dlsym(library, "LadybirdConfigurePageGpuFault"));
    if (!configure_fault || !configure_fault(s_page_gpu_fault)) return false;
    s_report["pageGpuFaultDiagnostic"] = static_cast<int>(s_page_gpu_fault);
    s_report["experimentalWebGLActive"] = s_webgl_enabled;
    s_report["experimentalWebGLSaved"] = saved_webgl_enabled();
    s_report["compositorSandboxPolicy"] = s_webgl_enabled || s_active_performance_options["pageGpuPainting"].toBool()
        ? "NCP NORMAL / application UID" : "NCP ISOLATED / independent UID";
    return true;
}

static void report_page_gpu_runtime()
{
    auto* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL);
    auto active = library ? reinterpret_cast<bool (*)()>(dlsym(library, "LadybirdPageGpuPaintingActive")) : nullptr;
    if (active) {
        auto enabled = active();
        s_report["pageGpuPaintingEffective"] = enabled;
        s_report["pageGpuRuntimeFallback"] = s_active_performance_options["pageGpuPainting"].toBool() && !enabled;
        if (auto* app = QApplication::instance()) app->setProperty("ohosPageGpuRuntimeFallback", s_report["pageGpuRuntimeFallback"].toBool());
    }
    auto sharing_active = library ? reinterpret_cast<bool (*)()>(dlsym(library, "LadybirdGpuImageSharingActive")) : nullptr;
    if (sharing_active) s_report["gpuImageSharingEffective"] = sharing_active();
    if (auto* app = QApplication::instance()) {
        s_report["gpuImageSharingDisplayMetrics"] = QJsonObject::fromVariantMap(app->property("ohosGpuImageSharingMetrics").toMap());
        s_report["gpuImageSharingFallbackReason"] = app->property("ohosGpuImageSharingFallbackReason").toString();
    }
    if (library) dlclose(library);
}

#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
static void show_experimental_features(QWidget* window)
{
    if (auto* existing = window->findChild<QDialog*>(QStringLiteral("OHOSExperimentalFeatures"))) {
        existing->show();
        existing->raise();
        return;
    }
    auto* dialog = new QDialog(window);
    dialog->setObjectName(QStringLiteral("OHOSExperimentalFeatures"));
    dialog->setAttribute(Qt::WA_DeleteOnClose);
    dialog->setWindowTitle(QStringLiteral("实验性功能"));
    dialog->setMinimumWidth(440);
    auto* layout = new QVBoxLayout(dialog);
    auto* description = new QLabel(QStringLiteral("WebGL 用于网页中的 3D 图形。支持 WebGL 1 和 WebGL 2，仍在试验中，可能出现显示异常或崩溃。"), dialog);
    description->setWordWrap(true);
    layout->addWidget(description);
    auto* checkbox = new QCheckBox(QStringLiteral("启用 WebGL 1 / 2（实验性）"), dialog);
    checkbox->setObjectName(QStringLiteral("OHOSExperimentalWebGL"));
    checkbox->setChecked(saved_webgl_enabled());
    layout->addWidget(checkbox);
    auto* status = new QLabel(dialog);
    status->setWordWrap(true);
    auto update_status = [status] {
        auto saved = saved_webgl_enabled();
        status->setText(saved == s_webgl_enabled
            ? (s_webgl_enabled ? QStringLiteral("当前已开启。") : QStringLiteral("当前已关闭。"))
            : (saved ? QStringLiteral("已保存。完全退出并重新打开浏览器后开启。")
                     : QStringLiteral("已保存。完全退出并重新打开浏览器后关闭，并恢复绘图进程的隔离。")));
        s_report["experimentalWebGLSaved"] = saved;
        s_report["experimentalWebGLRestartRequired"] = saved != s_webgl_enabled;
        save_report();
    };
    update_status();
    layout->addWidget(status);
    QObject::connect(checkbox, &QCheckBox::toggled, dialog, [dialog, checkbox, update_status](bool enabled) {
        if (enabled) {
            QMessageBox confirmation(QMessageBox::Warning, QStringLiteral("开启实验性 WebGL？"),
                QStringLiteral("开启后，负责绘图的独立进程会获得访问本应用数据和使用网络的权限。处理网页内容的进程仍保持隔离。\n\n此功能可能出现显示异常或崩溃。确认开启，并在重启浏览器后生效？"),
                QMessageBox::NoButton, dialog);
            confirmation.setTextFormat(Qt::PlainText);
            confirmation.setObjectName(QStringLiteral("OHOSExperimentalWebGLConsent"));
            auto* cancel = confirmation.addButton(QStringLiteral("取消"), QMessageBox::RejectRole);
            auto* accept = confirmation.addButton(QStringLiteral("确认开启"), QMessageBox::AcceptRole);
            confirmation.setDefaultButton(cancel);
            confirmation.setEscapeButton(cancel);
            confirmation.exec();
            if (confirmation.clickedButton() != accept) {
                QSignalBlocker blocker(checkbox);
                checkbox->setChecked(false);
                return;
            }
        }
        if (!save_webgl_setting(enabled)) {
            QSignalBlocker blocker(checkbox);
            checkbox->setChecked(saved_webgl_enabled());
            QMessageBox::critical(dialog, QStringLiteral("未能保存"), QStringLiteral("设置保存失败，请稍后重试。"));
            return;
        }
        update_status();
    });
    auto* buttons = new QDialogButtonBox(QDialogButtonBox::Close, dialog);
    buttons->button(QDialogButtonBox::Close)->setText(QStringLiteral("关闭"));
    QObject::connect(buttons, &QDialogButtonBox::rejected, dialog, &QDialog::close);
    layout->addWidget(buttons);
    dialog->show();
}

static void install_experimental_features(QWidget* window)
{
    auto* menu = window->findChild<QMenu*>(QStringLiteral("OHOSBrowserMenu"));
    if (!menu || menu->property("experimentalFeaturesInstalled").toBool())
        return;
    menu->setProperty("experimentalFeaturesInstalled", true);
    auto* action = new QAction(QStringLiteral("实验性功能…"), menu);
    action->setObjectName(QStringLiteral("OHOSExperimentalFeaturesAction"));
    auto actions = menu->actions();
    menu->insertAction(actions.isEmpty() ? nullptr : actions.last(), action);
    QObject::connect(action, &QAction::triggered, window, [window] { show_experimental_features(window); });
    s_report["experimentalFeaturesMenuInstalled"] = true;
}
#endif
