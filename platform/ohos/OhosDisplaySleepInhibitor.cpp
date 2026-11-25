#include <LibWakeLock/DisplaySleepInhibitor.h>
#include <QHash>
#include <QPointer>
#include <QWindow>
#include <QtGui/qpa/qplatformwindow.h>
#include <QtGui/qpa/qplatformwindow_p.h>
#include <hilog/log.h>
#include <limits>
#include <window_manager/oh_window.h>

namespace WakeLock {
namespace Detail {

struct WindowInhibition {
    int32_t id;
    int holders;
    bool originally_enabled;
    QMetaObject::Connection destruction;
};

static QHash<QWindow*, WindowInhibition> s_windows;

static void log_failure(char const* reason, double id = -1, int status = 0)
{
    OH_LOG_Print(LOG_APP, LOG_ERROR, 0, "LBWakeLock", "windowId=%{public}.17g reason=%{public}s status=%{public}d", id, reason, status);
}

struct DisplaySleepInhibitorImpl {
    AK_ALLOC_WITH_KMALLOC;
    QPointer<QWindow> window;

    explicit DisplaySleepInhibitorImpl(QWindow* owner)
        : window(owner)
    {
    }

    ~DisplaySleepInhibitorImpl()
    {
        if (!window)
            return;
        auto entry = s_windows.find(window.data());
        if (entry == s_windows.end() || --entry->holders > 0)
            return;
        if (!entry->originally_enabled) {
            if (auto status = OH_WindowManager_SetWindowKeepScreenOn(entry->id, false); status != 0)
                log_failure("release-failed", entry->id, status);
        }
        QObject::disconnect(entry->destruction);
        s_windows.erase(entry);
    }
};

}

ErrorOr<DisplaySleepInhibitor> DisplaySleepInhibitor::create_for_window(QWindow* window)
{
    if (!window) {
        Detail::log_failure("missing-window");
        return Error::from_string_literal("Missing screen wake lock window");
    }
    auto entry = Detail::s_windows.find(window);
    if (entry == Detail::s_windows.end()) {
        auto* platform_window = window->handle();
        auto* native = dynamic_cast<QNativeInterface::Private::QOhosWindow*>(platform_window);
        if (!native) {
            Detail::log_failure(platform_window ? "missing-ohos-interface" : "missing-platform-window");
            return Error::from_string_literal("Missing OHOS platform window");
        }
        auto id = native->windowId();
        if (!id || !(*id > 0 && *id <= std::numeric_limits<int32_t>::max()) || *id != static_cast<int32_t>(*id)) {
            Detail::log_failure(id ? "invalid-window-id" : "unregistered-window", id.value_or(-1));
            return Error::from_string_literal("Missing OHOS window ID");
        }
        auto window_id = static_cast<int32_t>(*id);
        WindowManager_WindowProperties properties {};
        if (auto status = OH_WindowManager_GetWindowProperties(window_id, &properties); status != 0) {
            Detail::log_failure("read-state-failed", window_id, status);
            return Error::from_string_literal("Could not read window wake lock state");
        }
        if (!properties.isKeepScreenOn) {
            if (auto status = OH_WindowManager_SetWindowKeepScreenOn(window_id, true); status != 0) {
                Detail::log_failure("acquire-failed", window_id, status);
                return Error::from_string_literal("Could not acquire window wake lock");
            }
        }
        auto destruction = QObject::connect(window, &QObject::destroyed, [window] { Detail::s_windows.remove(window); });
        entry = Detail::s_windows.insert(window, { window_id, 0, properties.isKeepScreenOn, destruction });
    }
    ++entry->holders;
    return DisplaySleepInhibitor { make<Detail::DisplaySleepInhibitorImpl>(window) };
}

ErrorOr<DisplaySleepInhibitor> DisplaySleepInhibitor::create(StringView)
{
    Detail::log_failure("missing-requesting-window");
    return Error::from_string_literal("OHOS screen wake lock requires the requesting window");
}

DisplaySleepInhibitor::DisplaySleepInhibitor(NonnullOwnPtr<Detail::DisplaySleepInhibitorImpl> impl)
    : m_impl(move(impl))
{
}

DisplaySleepInhibitor::DisplaySleepInhibitor(DisplaySleepInhibitor&&) = default;
DisplaySleepInhibitor& DisplaySleepInhibitor::operator=(DisplaySleepInhibitor&&) = default;
DisplaySleepInhibitor::~DisplaySleepInhibitor() = default;

}
