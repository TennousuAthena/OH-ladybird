// SPDX-License-Identifier: BSD-2-Clause
// Explicit diagnostic-only Qt control exercise. This header is never enabled
// in the ordinary browser HAP. It uses the same menu, checkbox and buttons as
// the user flow; it does not write preferences or alter the running policy.
#pragma once

static void begin_webgl_consent_smoke()
{
    if (s_webgl_enabled) {
        QTimer::singleShot(17000, [] {
            for (auto* window : QApplication::topLevelWidgets()) {
                if (QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow")
                    continue;
                auto* action = window->findChild<QAction*>(QStringLiteral("OHOSExperimentalFeaturesAction"));
                if (!action)
                    continue;
                action->trigger();
                auto* checkbox = window->findChild<QCheckBox*>(QStringLiteral("OHOSExperimentalWebGL"));
                if (!checkbox || !checkbox->isChecked())
                    return;
                checkbox->click();
                s_report["webglConsentDisableSavedPendingRestart"] = !checkbox->isChecked()
                    && !saved_webgl_enabled() && s_webgl_enabled;
                save_report();
                return;
            }
        });
        return;
    }
    if (saved_webgl_enabled())
        return;
    QTimer::singleShot(17000, [] {
        for (auto* window : QApplication::topLevelWidgets()) {
            if (QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow")
                continue;
            auto* action = window->findChild<QAction*>(QStringLiteral("OHOSExperimentalFeaturesAction"));
            if (!action)
                continue;
            action->trigger();
            auto* checkbox = window->findChild<QCheckBox*>(QStringLiteral("OHOSExperimentalWebGL"));
            if (!checkbox || checkbox->isChecked())
                return;
            QTimer::singleShot(700, [] {
                for (auto* widget : QApplication::topLevelWidgets()) {
                    auto* message = qobject_cast<QDialog*>(widget);
                    if (!message || message->objectName() != QStringLiteral("OHOSExperimentalWebGLConsent"))
                        continue;
                    for (auto* button : message->findChildren<QPushButton*>()) {
                        if (button->text() == QStringLiteral("取消")) {
                            s_report["webglConsentCancelButtonObserved"] = true;
                            button->click();
                            return;
                        }
                    }
                }
            });
            checkbox->click();
            s_report["webglConsentCancelKeepsDisabled"] = !checkbox->isChecked() && !saved_webgl_enabled()
                && !s_webgl_enabled;
            save_report();
            QTimer::singleShot(4000, checkbox, [checkbox] {
                QTimer::singleShot(6500, [] {
                    for (auto* widget : QApplication::topLevelWidgets()) {
                        auto* message = qobject_cast<QDialog*>(widget);
                        if (!message || message->objectName() != QStringLiteral("OHOSExperimentalWebGLConsent"))
                            continue;
                        for (auto* button : message->findChildren<QPushButton*>()) {
                            if (button->text() == QStringLiteral("确认开启")) {
                                s_report["webglConsentAcceptButtonObserved"] = true;
                                button->click();
                                return;
                            }
                        }
                    }
                });
                checkbox->click();
                s_report["webglConsentSavedPendingRestart"] = checkbox->isChecked() && saved_webgl_enabled()
                    && !s_webgl_enabled;
                save_report();
            });
            return;
        }
    });
}
