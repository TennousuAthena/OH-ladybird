#include "OhosMemoryPressureObserver.h"

#include <QtCore/private/qohosjstools_p.h>
#include <QDebug>
#include <atomic>

namespace Ladybird {

OhosMemoryPressureObserver::OhosMemoryPressureObserver(void (*release_caches)())
{
    m_subscription = QOhosJsThreadGateway::eval([&](QOhosJsState& state) {
        auto on_memory_level = [this, release_caches, listening = m_listening, pending = std::make_shared<std::atomic_bool>(false)](QOhosCallbackInfo const& info) {
            if (!listening->load())
                return;
            double level = info.getFirstArg<QNapi::Number>(Q_FUNC_INFO);
            if (level != 0 && level != 1 && level != 2 && level != 4 && level != 5 && level != 6)
                return;
            if (pending->exchange(true))
                return;
            QMetaObject::invokeMethod(this, [release_caches, pending, level] {
                pending->store(false);
                release_caches();
                qInfo() << "Ladybird memory pressure: dispatched cache trim, level" << level;
            }, Qt::QueuedConnection);
        };
        return registerOhosAppContextEnvironmentCallback(state, {
            { "onConfigurationUpdated", [](QOhosCallbackInfo const&) {} },
            { "onMemoryLevel", std::move(on_memory_level) },
        });
    });
    if (!m_subscription.use_count())
        qWarning() << "Ladybird memory pressure: no ability context";
}

OhosMemoryPressureObserver::~OhosMemoryPressureObserver()
{
    m_listening->store(false);
    m_subscription.reset();
}

}
