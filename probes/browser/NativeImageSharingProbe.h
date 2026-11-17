// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QMetaObject>
#include <QPointer>
#include <cstdlib>
#include <thread>

static int s_native_image_probe = -1;
static void begin_native_image_sharing_probe()
{
    s_report["nativeImageSharingProbeRequested"] = s_native_image_probe >= 0;
    if (s_native_image_probe < 0) return;
    QTimer::singleShot(7000, [] {
        auto independent = static_cast<unsigned>(s_native_image_probe);
        s_report["nativeImageSharingProbeStarted"] = true;
        save_report();
        QPointer<QCoreApplication> application(QCoreApplication::instance());
        std::thread([independent, application] {
            auto* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL);
            using Run = char* (*)(unsigned);
            auto run = library ? reinterpret_cast<Run>(dlsym(library, "LadybirdRunNativeImageSharingProbe")) : nullptr;
            char* raw = run ? run(independent) : nullptr;
            auto report = raw ? QJsonDocument::fromJson(QByteArray(raw)).object()
                              : QJsonObject { { "passed", false }, { "error", "Native image probe entry unavailable" } };
            free(raw);
            if (library) dlclose(library);
            report["capturedAt"] = QDateTime::currentDateTimeUtc().toString(Qt::ISODate);
            report["complete"] = true;
            // Never touch widgets or the loader report from the worker thread.
            if (!application) return;
            QMetaObject::invokeMethod(application, [report] {
                QSaveFile file(QStringLiteral("/data/storage/el2/base/files/browser-native-image-sharing.json"));
                bool saved = file.open(QIODevice::WriteOnly);
                if (saved) {
                    file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    auto bytes = QJsonDocument(report).toJson(QJsonDocument::Indented);
                    saved = file.write(bytes) == bytes.size() && file.commit();
                }
                s_report["nativeImageSharingProbeComplete"] = true;
                s_report["nativeImageSharingProbeReportSaved"] = saved;
                s_report["nativeImageSharingProbePassed"] = report["passed"].toBool();
                save_report();
            }, Qt::QueuedConnection);
        }).detach();
    });
}
