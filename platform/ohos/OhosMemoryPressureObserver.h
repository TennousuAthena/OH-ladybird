#pragma once

#include <QObject>
#include <atomic>
#include <memory>

namespace Ladybird {

class OhosMemoryPressureObserver final : public QObject {
public:
    explicit OhosMemoryPressureObserver(void (*release_caches)());
    ~OhosMemoryPressureObserver() override;

private:
    std::shared_ptr<std::atomic_bool> m_listening { std::make_shared<std::atomic_bool>(true) };
    std::shared_ptr<void> m_subscription;
};

}
