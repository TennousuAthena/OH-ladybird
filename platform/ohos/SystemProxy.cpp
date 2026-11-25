#include "SystemProxy.h"

#include <BasicServicesKit/oh_commonevent.h>
#include <BasicServicesKit/oh_commonevent_support.h>
#include <arpa/inet.h>
#include <cstring>
#include <iterator>
#include <mutex>
#include <network/netmanager/net_connection.h>
#include <string_view>

namespace OhosSystemProxy {

static std::mutex callback_mutex;
static std::function<void()> on_change;
static CommonEvent_Subscriber* subscriber;
static std::optional<uint32_t> app_callback_id;

static void notify_change()
{
    std::lock_guard lock(callback_mutex);
    if (on_change)
        on_change();
}

template<size_t size>
static std::string_view field(char const (&buffer)[size])
{
    auto length = strnlen(buffer, size);
    if (length == size)
        return {};
    std::string_view value(buffer, length);
    auto first = value.find_first_not_of(" \t\r\n");
    if (first == value.npos)
        return {};
    return value.substr(first, value.find_last_not_of(" \t\r\n") - first + 1);
}

std::optional<Configuration> read()
{
    NetConn_HttpProxy proxy {};
    if (OH_NetConn_GetDefaultHttpProxy(&proxy) != 0)
        return {};
    auto host = field(proxy.host);
    if (host.starts_with('[') && host.ends_with(']'))
        host = host.substr(1, host.size() - 2);
    if (host.empty() || !proxy.port || host.find_first_of("/@?#[]\\%") != host.npos)
        return Configuration {};
    for (unsigned char ch : host) {
        if (ch <= 0x20 || ch == 0x7f)
            return Configuration {};
    }
    Configuration result { std::string(host), proxy.port, {} };
    in6_addr address {};
    if (host.find(':') != host.npos && inet_pton(AF_INET6, result.host.c_str(), &address) != 1)
        return Configuration {};
    bool wildcard = false;
    for (int32_t index = 0; index < proxy.exclusionListSize && index < static_cast<int32_t>(std::size(proxy.exclusionList)); ++index) {
        auto entry = field(proxy.exclusionList[index]);
        if (entry.starts_with("http://"))
            entry.remove_prefix(7);
        else if (entry.starts_with("https://"))
            entry.remove_prefix(8);
        if (entry.starts_with('[') && entry.ends_with(']'))
            entry = entry.substr(1, entry.size() - 2);
        if (entry == "*")
            wildcard = true;
        else if (!entry.empty())
            result.exclusions.emplace_back(entry);
    }
    if (wildcard && result.exclusions.empty())
        return Configuration {};
    return result;
}

bool start(std::function<void()> schedule_refresh)
{
    stop();
    {
        std::lock_guard lock(callback_mutex);
        on_change = std::move(schedule_refresh);
    }
    uint32_t id {};
    if (OH_NetConn_RegisterAppHttpProxyCallback([](NetConn_HttpProxy*) { notify_change(); }, &id) == 0)
        app_callback_id = id;
    char const* events[] { COMMON_EVENT_HTTP_PROXY_CHANGE, COMMON_EVENT_CONNECTIVITY_CHANGE };
    auto* info = OH_CommonEvent_CreateSubscribeInfo(events, std::size(events));
    if (!info)
        return false;
    subscriber = OH_CommonEvent_CreateSubscriber(info, [](CommonEvent_RcvData const*) { notify_change(); });
    OH_CommonEvent_DestroySubscribeInfo(info);
    if (!subscriber)
        return false;
    if (OH_CommonEvent_Subscribe(subscriber) != COMMONEVENT_ERR_OK) {
        OH_CommonEvent_DestroySubscriber(subscriber);
        subscriber = nullptr;
        return false;
    }
    return app_callback_id.has_value();
}

void stop()
{
    {
        std::lock_guard lock(callback_mutex);
        on_change = {};
    }
    if (subscriber) {
        OH_CommonEvent_UnSubscribe(subscriber);
        OH_CommonEvent_DestroySubscriber(subscriber);
        subscriber = nullptr;
    }
    if (app_callback_id) {
        OH_NetConn_UnregisterAppHttpProxyCallback(*app_callback_id);
        app_callback_id.reset();
    }
}

}
