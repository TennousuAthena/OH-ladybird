// SPDX-License-Identifier: BSD-2-Clause
// Host-only fakes of public SDK calls. These tests exercise the real adapters;
// they do not establish device startup, Binder, GPU or display performance.
#include "ChildProcessManager.h"
#include "NativeCompositorIpc.h"
#include "ServicePolicy.h"
#include <IPCKit/ipc_error_code.h>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <fcntl.h>
#include <future>
#include <functional>
#include <signal.h>
#include <sys/wait.h>
#include <thread>
#include <unistd.h>
#include <vector>
using namespace Ladybird::OHOS;
using namespace std::chrono_literals;

struct OHIPCParcel { mutable size_t index = 0; std::vector<int32_t> integers; };
struct Ability_ChildProcessConfigs {};
struct OHIPCRemoteProxy {};
struct OHIPCDeathRecipient { OH_OnDeathRecipientDestroyCallback destroy; void* data; };
static int registration_code = NCP_NO_ERROR, registration_calls = 0, start_calls = 0;
static bool supported = true, child_args = false, early_exit = false;
static OH_Ability_OnNativeChildProcessExit exit_callback;
static std::vector<int> duplicated_fds;
static int32_t child_pid;
static std::function<void()> on_proxy_destroy;
static std::promise<void>* request_entered = nullptr;
static std::shared_future<void> release_request;

extern "C" {
NativeChildProcess_Args* OH_Ability_GetCurrentChildProcessArgs() { return child_args ? reinterpret_cast<NativeChildProcess_Args*>(1) : nullptr; }
bool OH_Ability_IsNativeChildProcessSupported() { return supported; }
Ability_NativeChildProcess_ErrCode OH_Ability_RegisterNativeChildProcessExitCallback(OH_Ability_OnNativeChildProcessExit cb)
{ ++registration_calls; if (!registration_code) exit_callback = cb; return static_cast<Ability_NativeChildProcess_ErrCode>(registration_code); }
Ability_ChildProcessConfigs* OH_Ability_CreateChildProcessConfigs() { return new Ability_ChildProcessConfigs; }
Ability_NativeChildProcess_ErrCode OH_Ability_DestroyChildProcessConfigs(Ability_ChildProcessConfigs* c) { delete c; return NCP_NO_ERROR; }
Ability_NativeChildProcess_ErrCode OH_Ability_ChildProcessConfigs_SetProcessName(Ability_ChildProcessConfigs*, const char*) { return NCP_NO_ERROR; }
Ability_NativeChildProcess_ErrCode OH_Ability_ChildProcessConfigs_SetIsolationMode(Ability_ChildProcessConfigs*, NativeChildProcess_IsolationMode) { return NCP_NO_ERROR; }
Ability_NativeChildProcess_ErrCode OH_Ability_ChildProcessConfigs_SetIsolationUid(Ability_ChildProcessConfigs*, bool) { return NCP_NO_ERROR; }
Ability_NativeChildProcess_ErrCode OH_Ability_StartNativeChildProcessWithConfigs(const char*, NativeChildProcess_Args args, Ability_ChildProcessConfigs*, int32_t* pid)
{
    ++start_calls;
    for (auto* node = args.fdList.head; node; node = node->next) {
        assert(fcntl(node->fd, F_GETFD) & FD_CLOEXEC); duplicated_fds.push_back(node->fd);
    }
    *pid = child_pid;
    if (early_exit) exit_callback(*pid, 0);
    return NCP_NO_ERROR;
}
Ability_NativeChildProcess_ErrCode OH_Ability_KillChildProcess(int32_t) { return NCP_NO_ERROR; }
static bool defer_connect = false;
static OH_Ability_OnNativeChildProcessStarted deferred_connect;
Ability_NativeChildProcess_ErrCode OH_Ability_CreateNativeChildProcessWithConfigs(const char*, Ability_ChildProcessConfigs*, OH_Ability_OnNativeChildProcessStarted cb)
{ if (defer_connect) deferred_connect = cb; else cb(NCP_NO_ERROR, new OHIPCRemoteProxy); return NCP_NO_ERROR; }
OHIPCParcel* OH_IPCParcel_Create() { return new OHIPCParcel; }
void OH_IPCParcel_Destroy(OHIPCParcel* p) { delete p; }
int OH_IPCParcel_WriteString(OHIPCParcel*, const char*) { return 0; }
int OH_IPCParcel_WriteInt32(OHIPCParcel* p, int32_t v) { p->integers.push_back(v); return 0; }
int OH_IPCParcel_WriteFileDescriptor(OHIPCParcel*, int) { return 0; }
int OH_IPCParcel_ReadInt32(const OHIPCParcel* p, int32_t* v) { assert(p->index < p->integers.size()); *v = p->integers[p->index++]; return 0; }
int OH_IPCParcel_ReadUint64(const OHIPCParcel*, uint64_t* v) { *v = 0; return 0; }
int OH_IPCRemoteProxy_SendRequest(const OHIPCRemoteProxy*, uint32_t code, const OHIPCParcel* data, OHIPCParcel* reply, const OH_IPC_MessageOption*)
{
    if (code == 16) reply->integers = { child_pid, static_cast<int32_t>(getuid()), static_cast<int32_t>(getpid()), static_cast<int32_t>(getuid()), data->integers.back() };
    if (code == shared_window_stats && request_entered) { request_entered->set_value(); release_request.wait(); }
    return 0;
}
void OH_IPCRemoteProxy_Destroy(OHIPCRemoteProxy* p) { if (on_proxy_destroy) on_proxy_destroy(); delete p; }
OHIPCDeathRecipient* OH_IPCDeathRecipient_Create(OH_OnDeathRecipientCallback, OH_OnDeathRecipientDestroyCallback destroy, void* data) { return new OHIPCDeathRecipient { destroy, data }; }
void OH_IPCDeathRecipient_Destroy(OHIPCDeathRecipient* p) { p->destroy(p->data); delete p; }
int OH_IPCRemoteProxy_AddDeathRecipient(OHIPCRemoteProxy*, OHIPCDeathRecipient*) { return 0; }
int OH_IPCRemoteProxy_RemoveDeathRecipient(OHIPCRemoteProxy*, OHIPCDeathRecipient*) { return 0; }
}

int main(int argc, char** argv)
{
    bool skip_release = argc == 2 && std::string(argv[1]) == "--skip-release";
    auto& manager = ChildProcessManager::the();
    child_args = true; assert(manager.initialize() == NCP_ERR_ALREADY_IN_CHILD);
    child_args = false; supported = false; assert(manager.initialize() == NCP_ERR_NOT_SUPPORTED);
    supported = true; registration_code = NCP_ERR_INTERNAL;
    assert(manager.initialize() == NCP_ERR_INTERNAL && registration_calls == 1 && start_calls == 0);
    // An explicit new call verifies that failure didn't mark initialization complete.
    registration_code = NCP_NO_ERROR; assert(manager.initialize() == NCP_NO_ERROR);
    assert(manager.initialize() == NCP_NO_ERROR && registration_calls == 2);
    assert(manager.start(Helper::Probe, "bad-name", Isolation::Shared, "", {}).code == NCP_ERR_INVALID_PARAM);
    assert(manager.start(Helper::WebContent, "WebContent", Isolation::Shared, "", {}).code == NCP_ERR_INVALID_PARAM);
    assert(start_calls == 0);
    int descriptors[2]; assert(pipe(descriptors) == 0);
    NamedFd fd { "ipc", descriptors[0] }; child_pid = getpid() + 10000; early_exit = true;
    auto started = manager.start(Helper::Probe, "Probe", Isolation::Shared, "probe", { &fd, 1 });
    assert(started.code == NCP_NO_ERROR && manager.wait_for_exit(started.pid, 0ms).has_value());
    assert(fcntl(descriptors[0], F_GETFD) >= 0);
    for (int duplicate : duplicated_fds) assert(fcntl(duplicate, F_GETFD) == -1);
    assert(manager.forget_exited(started.pid));
    close(descriptors[0]); close(descriptors[1]);

    // Keep one actual host child alive; only this test-owned PID is ever killed.
    int lifetime[2]; assert(pipe(lifetime) == 0);
    child_pid = fork(); assert(child_pid >= 0);
    if (!child_pid) {
        close(lifetime[1]); char byte; (void)read(lifetime[0], &byte, 1); _exit(0);
    }
    close(lifetime[0]);
    assert(LadybirdConfigureExperimentalWebGL(true));
    assert(LadybirdConfigureCompositorIpc(true));
    started = manager.start(Helper::Compositor, "Compositor", Isolation::Shared, "{}", {});
    assert(started.code == NCP_NO_ERROR);
    double short_wait_ms = 0, liveness_ms = 0;
    bool returned_without_ipc = false, released = false;
    {
        auto [pid, ipc] = manager.compositor_ipc(); assert(pid == child_pid && ipc);
        auto began = std::chrono::steady_clock::now();
        assert(!manager.wait_for_exit(pid, 5ms));
        short_wait_ms = std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - began).count();
        std::promise<void> entered, release; request_entered = &entered; release_request = release.get_future().share();
        std::thread slow_ipc([&] { SharedWindowStats result; assert(ipc->shared_window_stats(result)); });
        entered.get_future().wait();
        auto check = std::async(std::launch::async, [&] {
            auto start = std::chrono::steady_clock::now(); assert(!ipc->process_gone(pid));
            return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
        });
        returned_without_ipc = check.wait_for(40ms) == std::future_status::ready;
        release.set_value(); slow_ipc.join(); liveness_ms = check.get();
        request_entered = nullptr;
        assert(!ipc->process_gone(0) && !ipc->process_gone(-1));
        on_proxy_destroy = [&] { if (!skip_release) (void)manager.running_count(); released = true; };
        kill(child_pid, SIGKILL); waitpid(child_pid, nullptr, 0);
        close(lifetime[1]);
        assert(manager.wait_for_exit(pid, 0ms).has_value());
    }
    // Reentrant registry access from system-object cleanup used to deadlock.
    assert(manager.forget_exited(child_pid) && released); on_proxy_destroy = {};
    assert(manager.running_count() == 0);

    // A timed-out compositor connection must not disable the compositor for the
    // rest of the session. Timeouts are shortened via compile definitions.
    auto start_compositor = [&] { return manager.start(Helper::Compositor, "Compositor", Isolation::Shared, "{}", {}).code; };
    auto forget_compositor = [&] {
        auto [pid, ipc] = manager.compositor_ipc(); assert(pid > 0 && ipc);
        assert(manager.wait_for_exit(pid, 0ms).has_value() && manager.forget_exited(pid));
    };
    defer_connect = true;
    assert(start_compositor() == NCP_ERR_TIMEOUT);
    assert(start_compositor() == NCP_ERR_BUSY);
    int destroyed = 0; on_proxy_destroy = [&] { ++destroyed; };
    deferred_connect(NCP_NO_ERROR, new OHIPCRemoteProxy); // Late callback is discarded...
    assert(destroyed == 1); on_proxy_destroy = {};
    defer_connect = false;
    assert(start_compositor() == NCP_NO_ERROR);           // ...and unblocks the next start.
    forget_compositor();
    defer_connect = true;
    assert(start_compositor() == NCP_ERR_TIMEOUT);        // Callback never arrives:
    assert(start_compositor() == NCP_ERR_BUSY);
    std::this_thread::sleep_for(std::chrono::milliseconds(OH_LADYBIRD_COMPOSITOR_QUARANTINE_MS + 20));
    defer_connect = false;
    assert(start_compositor() == NCP_NO_ERROR);           // quarantine expires.
    forget_compositor();
    assert(manager.running_count() == 0);
    bool passed = returned_without_ipc && short_wait_ms < 40;
    printf("{\"passed\":%s,\"shortWaitMs\":%.3f,\"livenessWhileIpcBlockedMs\":%.3f,\"returnedWithoutIpc\":%s,\"reentrantReleaseChecked\":%s,\"scope\":\"host fakes and test-owned host child only\"}\n",
        passed ? "true" : "false", short_wait_ms, liveness_ms, returned_without_ipc ? "true" : "false", skip_release ? "false" : "true");
    return passed ? 0 : 1;
}
