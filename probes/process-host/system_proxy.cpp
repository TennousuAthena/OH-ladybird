#include "SystemProxy.h"
#include <BasicServicesKit/oh_commonevent.h>
#include <BasicServicesKit/oh_commonevent_support.h>
#include <cassert>
#include <cstring>
#include <network/netmanager/net_connection.h>
#include <thread>

static NetConn_HttpProxy snapshot {};
static int read_status;
static bool fail_subscription;
static bool fail_app_subscription;
static OH_NetConn_AppHttpProxyChange notify_app;
static bool app_registered;
static CommonEvent_ReceiveCallback notify;
static int subscriptions;
static int handles;
struct CommonEvent_SubscribeInfo {};
static CommonEvent_SubscribeInfo info;

int32_t OH_NetConn_RegisterAppHttpProxyCallback(OH_NetConn_AppHttpProxyChange callback, uint32_t* id)
{
    if (fail_app_subscription)
        return 401;
    assert(!app_registered);
    notify_app = callback;
    app_registered = true;
    *id = 0;
    return 0;
}

void OH_NetConn_UnregisterAppHttpProxyCallback(uint32_t id)
{
    assert(app_registered && id == 0);
    app_registered = false;
}

int32_t OH_NetConn_GetDefaultHttpProxy(NetConn_HttpProxy* out)
{
    *out = snapshot;
    return read_status;
}

CommonEvent_SubscribeInfo* OH_CommonEvent_CreateSubscribeInfo(const char* events[], int32_t count)
{
    assert(count == 2 && !strcmp(events[0], COMMON_EVENT_HTTP_PROXY_CHANGE) && !strcmp(events[1], COMMON_EVENT_CONNECTIVITY_CHANGE));
    return &info;
}

void OH_CommonEvent_DestroySubscribeInfo(CommonEvent_SubscribeInfo*) { }
CommonEvent_Subscriber* OH_CommonEvent_CreateSubscriber(CommonEvent_SubscribeInfo const*, CommonEvent_ReceiveCallback callback)
{
    ++handles;
    notify = callback;
    return &handles;
}

void OH_CommonEvent_DestroySubscriber(CommonEvent_Subscriber*) { --handles; }
CommonEvent_ErrCode OH_CommonEvent_Subscribe(CommonEvent_Subscriber const*)
{
    if (fail_subscription)
        return COMMONEVENT_ERR_INVALID_PARAMETER;
    ++subscriptions;
    return COMMONEVENT_ERR_OK;
}
CommonEvent_ErrCode OH_CommonEvent_UnSubscribe(CommonEvent_Subscriber const*)
{
    --subscriptions;
    return COMMONEVENT_ERR_OK;
}

int main()
{
    using namespace OhosSystemProxy;
    assert(read()->host.empty());
    int notifications = 0;
    assert(start([&] { ++notifications; }));
    strcpy(snapshot.host, "proxy.example");
    snapshot.port = 3128;
    strcpy(snapshot.exclusionList[0], " https://intranet.example ");
    strcpy(snapshot.exclusionList[1], "[::1]");
    strcpy(snapshot.exclusionList[2], "*");
    snapshot.exclusionListSize = 300;
    std::thread([] { notify(nullptr); }).join();
    auto current = read().value();
    assert(notifications == 1 && current.host == "proxy.example" && current.port == 3128);
    assert((current.exclusions == std::vector<std::string> { "intranet.example", "::1" }));
    strcpy(snapshot.exclusionList[0], "*");
    snapshot.exclusionListSize = 1;
    assert(read()->host.empty());
    strcpy(snapshot.host, "[2001:db8::1]");
    snapshot.exclusionListSize = -1;
    assert(read()->host == "2001:db8::1" && read()->exclusions.empty());
    memset(snapshot.host, 'x', sizeof(snapshot.host));
    assert(read()->host.empty());
    strcpy(snapshot.host, "proxy.example/path");
    assert(read()->host.empty());
    snapshot = {};
    std::thread([] { notify_app(&snapshot); }).join();
    assert(notifications == 2 && read()->host.empty());
    read_status = 201;
    assert(!read());
    stop();
    notify(nullptr);
    notify_app(&snapshot);
    assert(!app_registered);
    assert(notifications == 2 && subscriptions == 0 && handles == 0);
    fail_subscription = true;
    assert(!start([&] { ++notifications; }));
    notify_app(&snapshot);
    assert(notifications == 3 && subscriptions == 0 && handles == 0);
    stop();
    fail_subscription = false;
    fail_app_subscription = true;
    assert(!start([&] { ++notifications; }));
    notify(nullptr);
    assert(notifications == 4 && subscriptions == 1 && !app_registered);
    stop();
}
