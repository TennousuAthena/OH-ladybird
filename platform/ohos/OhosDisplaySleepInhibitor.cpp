#include <LibWakeLock/DisplaySleepInhibitor.h>
#include <QHash>
#include <QPointer>
#include <QWindow>
#include <QtGui/qpa/qplatformwindow_p.h>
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
        if (!entry->originally_enabled && OH_WindowManager_SetWindowKeepScreenOn(entry->id, false) != 0)
            warnln("Failed to release OHOS screen wake lock for window {}", entry->id);
        QObject::disconnect(entry->destruction);
        s_windows.erase(entry);
    }
};

}

ErrorOr<DisplaySleepInhibitor> DisplaySleepInhibitor::create_for_window(QWindow* window)
{
    if (!window)
        return Error::from_string_literal("Missing screen wake lock window");
    auto entry = Detail::s_windows.find(window);
    if (entry == Detail::s_windows.end()) {
        auto* native = window->nativeInterface<QNativeInterface::Private::QOhosWindow>();
        auto id = native ? native->windowId() : std::nullopt;
        if (!id || !(*id > 0 && *id <= std::numeric_limits<int32_t>::max()) || *id != static_cast<int32_t>(*id))
            return Error::from_string_literal("Missing OHOS window ID");
        auto window_id = static_cast<int32_t>(*id);
        WindowManager_WindowProperties properties {};
        if (OH_WindowManager_GetWindowProperties(window_id, &properties) != 0)
            return Error::from_string_literal("Could not read window wake lock state");
        if (!properties.isKeepScreenOn && OH_WindowManager_SetWindowKeepScreenOn(window_id, true) != 0)
            return Error::from_string_literal("Could not acquire window wake lock");
        auto destruction = QObject::connect(window, &QObject::destroyed, [window] { Detail::s_windows.remove(window); });
        entry = Detail::s_windows.insert(window, { window_id, 0, properties.isKeepScreenOn, destruction });
    }
    ++entry->holders;
    return DisplaySleepInhibitor { make<Detail::DisplaySleepInhibitorImpl>(window) };
}

ErrorOr<DisplaySleepInhibitor> DisplaySleepInhibitor::create(StringView)
{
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
