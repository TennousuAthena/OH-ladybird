// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include "SettingsDialogLayout.h"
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

#ifndef OHOS_BROWSER_SETTINGS_DIRECTORY
#define OHOS_BROWSER_SETTINGS_DIRECTORY "/data/storage/el2/base/files/"
#endif
static constexpr char performance_options_path[] = OHOS_BROWSER_SETTINGS_DIRECTORY "browser-performance-options.json";

struct PerformanceOption {
    char const* key;
    char const* label;
    bool available;
    bool user_facing;
    bool release_default;
};

static PerformanceOption performance_options[] {
    // One user switch: GPU painting pairs with Direct Composition (gpuImageSharing).
    // On by default like mainstream browsers; runtime failures fall back cleanly to CPU.
#ifdef OHOS_SKIA_GLES
    { "pageGpuPainting", "GPU acceleration", true, true, true },
    { "gpuImageSharing", "GPU image sharing", true, false, false },
#else
    { "pageGpuPainting", "GPU acceleration", false, true, false },
    { "gpuImageSharing", "GPU image sharing", false, false, false },
#endif
    // On by default where the package has the system's decoders (OHCodec).
    { "hardwareVideoDecode", "Hardware video decoding", false, true, true },
    { "javascriptJit", "JavaScript just-in-time compilation (JIT)", true, true, false },
};

static QJsonObject s_active_performance_options;
static QJsonObject s_requested_performance_options;
static int s_page_gpu_override = -1;
static int s_gpu_image_sharing_override = -1;
static int s_hardware_video_override = -1;
static bool s_reset_performance_test_settings = false;

static QJsonObject saved_performance_options()
{
    QJsonObject result;
    QFile file(QString::fromUtf8(performance_options_path));
    QJsonObject saved;
    bool gpu_choice = false;
    bool hardware_video_choice = false;
    bool jit_consent = false;
    if (file.open(QIODevice::ReadOnly) && file.size() <= 4096) {
        auto document = QJsonDocument::fromJson(file.readAll()).object();
        if (document["schemaVersion"].toInt() == 1) {
            saved = document["options"].toObject();
            gpu_choice = document["pageGpuChoiceVersion"].toInt() == 2;
            hardware_video_choice = document["hardwareVideoChoiceVersion"].toInt() == 1;
            jit_consent = document["javascriptJitConsentVersion"].toInt() == 1;
        }
    }
    for (auto const& option : performance_options) {
        auto key = QString::fromUtf8(option.key);
        if (key == QStringLiteral("gpuImageSharing")) {
            result[key] = option.available && result[QStringLiteral("pageGpuPainting")].toBool();
            continue;
        }
        if (key == QStringLiteral("pageGpuPainting")) {
            result[key] = option.available && (gpu_choice && saved[key].isBool() ? saved[key].toBool() : option.release_default);
            continue;
        }
        if (key == QStringLiteral("hardwareVideoDecode")) {
            result[key] = option.available && (hardware_video_choice && saved[key].isBool() ? saved[key].toBool() : option.release_default);
            continue;
        }
        result[key] = option.available && saved[key].isBool() && saved[key].toBool()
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
    if (key == QStringLiteral("pageGpuPainting")) {
        document["pageGpuChoiceVersion"] = 2;
        document.remove("pageGpuConsentVersion");
    }
    if (key == QStringLiteral("hardwareVideoDecode"))
        document["hardwareVideoChoiceVersion"] = 1;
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
    if (s_page_gpu_override >= 0) {
        s_active_performance_options["pageGpuPainting"] = s_page_gpu_override == 1;
        s_active_performance_options["gpuImageSharing"] = s_page_gpu_override == 1;
    }
    if (s_gpu_image_sharing_override >= 0)
        s_active_performance_options["gpuImageSharing"] = s_gpu_image_sharing_override == 1;
    if (!s_active_performance_options["pageGpuPainting"].toBool())
        s_active_performance_options["gpuImageSharing"] = false;
    s_requested_performance_options = s_active_performance_options;
    s_active_performance_options.remove("javascriptJit");
    qputenv("OH_LADYBIRD_JS_JIT_REQUESTED", s_requested_performance_options["javascriptJit"].toBool() ? "1" : "0");
    if (s_hardware_video_override >= 0) {
        s_requested_performance_options["hardwareVideoDecode"] = s_hardware_video_override == 1;
        s_active_performance_options["hardwareVideoDecode"] = s_hardware_video_override == 1 && hardware_video_available;
    }
    qputenv("OH_LADYBIRD_HARDWARE_VIDEO_DECODE", s_active_performance_options["hardwareVideoDecode"].toBool() ? "1" : "0");
    QJsonObject available;
    for (auto const& option : performance_options) available[QString::fromUtf8(option.key)] = option.available;
    s_report["performanceOptionsAvailable"] = available;
    s_report["performanceOptionsSaved"] = saved_performance_options();
    s_report["performanceOptionsActive"] = s_active_performance_options;
    s_report["performanceOptionsRequested"] = s_requested_performance_options;
    s_report["performanceOptionsFilePresent"] = QFile::exists(QString::fromUtf8(performance_options_path));
}

// Whether JIT works for this launch, in one sentence. Nothing is said while it's off.
static QString jit_status_text()
{
    auto receipt = s_report.value("webContentJit").toObject();
    if (!s_requested_performance_options.value("javascriptJit").toBool())
        return {};
    if (!receipt.value("active").isBool())
        return ui_qstring("Whether it’s in effect is known once a page has opened.");
    if (receipt.value("active").toBool())
        return ui_qstring("In effect for this launch.");
    static const QMap<QString, char const*> reasons {
        {"disabled", "it wasn’t requested for this launch"},
        {"secure-shield", "the system is in Shield Mode"},
        {"mode-unknown", "the system’s security mode couldn’t be determined"},
        {"acl-denied", "the web process lacks permission for executable memory"},
        {"acl-unknown", "the web process’s permissions couldn’t be queried"},
        {"allocator-unsupported", "the engine doesn’t support the system’s way of allocating executable memory yet"},
        {"mmap-failed", "mapping executable memory failed"},
        {"munmap-failed", "releasing the test mapping failed"},
        {"device-unsupported", "this device type doesn’t give apps’ own engines JIT permission"},
        {"code-install-failed", "installing native code failed, so it fell back to the interpreter"},
    };
    auto reason = receipt.value("reason").toString();
    auto detail = reasons.contains(reason) ? ui_qstring(reasons.value(reason)) : reason;
    return ui_qstring("Not in effect for this launch: %1.").arg(detail);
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
            if (auto* label = window->findChild<QLabel*>(QStringLiteral("OHOSJitStatus"))) {
                label->setText(jit_status_text());
                label->setVisible(!label->text().isEmpty());
            }
        }
        save_report();
    }, Qt::QueuedConnection);
}

static char const* performance_option_description(QByteArrayView key)
{
    if (key == "pageGpuPainting")
        return "Draws pages with the GPU, so scrolling is smoother. Turn it off if pages display incorrectly.";
    if (key == "hardwareVideoDecode")
        return "Plays H.264 and HEVC video with the system’s decoders, which use less power.";
    if (key == "javascriptJit")
        return "Runs page scripts faster. It works only if the system lets web processes use executable memory.";
    return "";
}

#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
static void add_webgl_controls(QDialog* dialog, SettingsCard* card, SettingsColors const& colors);
#endif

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
    dialog->setWindowTitle(ui_qstring("Experimental Features"));
    SettingsDialogLayout settings_layout(dialog, ui_qstring("Experimental Features"),
        ui_qstring("These features are still being tried out, and may cause display problems or crashes."));
    auto* card = new SettingsCard(settings_layout.contents);
    settings_layout.body->addWidget(card);
    auto* status = settings_layout.add_notice(dialog, QStringLiteral("OHOSPerformanceOptionsStatus"));
    auto* notice = settings_layout.notice;
    auto refresh_status = [status, notice] {
        auto saved = saved_performance_options();
        auto restart = saved != s_requested_performance_options;
        QStringList lines;
        if (restart)
            lines << ui_qstring("Settings saved. They take effect after a restart.");
        if (QApplication::instance()->property("ohosPageGpuRuntimeFallback").toBool())
            lines << ui_qstring("GPU acceleration failed, so the CPU draws pages for now. The setting is unchanged; GPU acceleration is tried again after a restart.");
        if (!QApplication::instance()->property("ohosGpuImageSharingFallbackReason").toString().isEmpty())
            lines << ui_qstring("The GPU-accelerated window display failed, so the regular window display is used for now. The setting is unchanged; if this keeps happening, turn off GPU acceleration and restart.");
        status->setText(lines.isEmpty() ? ui_qstring("Settings match this launch.") : lines.join(QLatin1Char('\n')));
        notice->setVisible(!lines.isEmpty());
        s_report["performanceOptionsSaved"] = saved;
        s_report["performanceOptionsRestartRequired"] = restart;
        save_report();
    };
    auto saved = saved_performance_options();
    for (auto const& option : performance_options) {
        if (!option.user_facing || !option.available)
            continue;
        auto key = QString::fromUtf8(option.key);
        auto* checkbox = new SettingsSwitch(settings_layout.colors, dialog);
        checkbox->setObjectName(QStringLiteral("OHOSPerformanceOption_") + key);
        checkbox->setChecked(saved[key].toBool());
        auto* row = new SettingsRow(ui_qstring(option.label), ui_qstring(performance_option_description(option.key)), checkbox, card);
        card->add_row(row);
#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
        if (key == QStringLiteral("pageGpuPainting"))
            add_webgl_controls(dialog, card, settings_layout.colors);
#endif
        if (key == QStringLiteral("javascriptJit")) {
            auto* effective = row->add_detail(jit_status_text(), QStringLiteral("OHOSJitStatus"));
            effective->setVisible(!effective->text().isEmpty());
        }
        QObject::connect(checkbox, &QCheckBox::toggled, dialog, [dialog, checkbox, key, refresh_status](bool enabled) {
            if (enabled && key == QStringLiteral("javascriptJit")) {
                SettingsConsentDialog confirmation(dialog, QStringLiteral("OHOSJitConsent"), ui_qstring("Turn On JavaScript JIT Compilation?"),
                    ui_qstring("JIT compiles web page scripts to machine code, which needs the system to let web processes use executable memory. This raises the risk of running untrusted scripts and may crash tabs. Turning it on only saves the request; whether JIT is actually used depends on the engine, signing permissions and system policy. It takes effect after you quit the browser completely and open it again."));
                if (confirmation.exec() != QDialog::Accepted) {
                    QSignalBlocker blocker(checkbox);
                    checkbox->setChecked(false);
                    s_report["javascriptJitConsentCancelled"] = true;
                    return;
                }
                s_report["javascriptJitConsentConfirmed"] = true;
            }
            if (!save_performance_option(key, enabled)) {
                QSignalBlocker blocker(checkbox);
                checkbox->setChecked(saved_performance_options()[key].toBool());
                QMessageBox::critical(dialog, ui_qstring("Couldn’t Save"), ui_qstring("The setting couldn’t be saved. Try again later."));
                return;
            }
            refresh_status();
        });
    }
    refresh_status();
    auto* done = new QPushButton(ui_qstring("Done"), dialog);
    set_primary(done);
    QObject::connect(done, &QPushButton::clicked, dialog, &QDialog::close);
    settings_layout.show(dialog, window, settings_buttons(dialog, { done }));
}

static void install_performance_options(QWidget* window)
{
    auto* menu = window->findChild<QMenu*>(QStringLiteral("LadybirdMenu"));
    if (!menu)
        menu = window->findChild<QMenu*>(QStringLiteral("OHOSBrowserMenu"));
    if (!menu || menu->property("performanceOptionsInstalled").toBool())
        return;
    menu->setProperty("performanceOptionsInstalled", true);
    auto* action = new QAction(ui_qstring("Experimental Features…"), menu);
    action->setObjectName(QStringLiteral("OHOSPerformanceOptionsAction"));
    auto actions = menu->actions();
    menu->insertAction(actions.isEmpty() ? nullptr : actions.last(), action);
    QObject::connect(action, &QAction::triggered, window, [window] { show_performance_options(window); });
    s_report["performanceOptionsMenuInstalled"] = true;
#ifdef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
    s_report["experimentalFeaturesMenuInstalled"] = true;
#endif
}
