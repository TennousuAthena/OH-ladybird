#pragma once

#include <functional>
#include <map>
#include <memory>
#include <string>

namespace QNapi { using Number = double; }
struct QOhosJsState {};
struct QOhosCallbackInfo {
    double level;
    template<typename T> T getFirstArg(const char*) const { return level; }
};

namespace QOhosJsThreadGateway {
inline auto eval(auto factory)
{
    QOhosJsState state;
    return factory(state);
}
}

namespace Fixture {
using Callback = std::function<void(QOhosCallbackInfo const&)>;
inline Callback notify;
inline bool registered = false;
}

inline std::shared_ptr<void> registerOhosAppContextEnvironmentCallback(QOhosJsState&, std::map<std::string, Fixture::Callback> callbacks)
{
    Fixture::notify = callbacks.at("onMemoryLevel");
    Fixture::registered = true;
    return std::shared_ptr<void>(nullptr, [](void*) { Fixture::registered = false; });
}
