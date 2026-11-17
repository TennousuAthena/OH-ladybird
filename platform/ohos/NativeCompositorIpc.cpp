// SPDX-License-Identifier: BSD-2-Clause
#include "NativeCompositorIpc.h"
#include "ChildProcessManager.h"
#include "ServicePolicy.h"
#include <IPCKit/ipc_cskeleton.h>
#include <array>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <dlfcn.h>
#include <fcntl.h>
#include <set>
#include <signal.h>
#include <thread>
#include <unistd.h>

// The bounded image probe and the actual Compositor share only the SDK's two
// fixed export names. Their requests and process lifetimes remain separate.
// The probe is diagnostic-only and absent from ordinary packages.
#if defined(OH_LADYBIRD_NATIVE_IMAGE_PROBE)
int ladybird_native_image_child_request(uint32_t, OHIPCParcel const*, OHIPCParcel*);
void ladybird_native_image_child_main_entered();
void ladybird_native_image_child_main();
#else
static int ladybird_native_image_child_request(uint32_t, OHIPCParcel const*, OHIPCParcel*) { return 1909001; }
static void ladybird_native_image_child_main_entered() { }
[[noreturn]] static void ladybird_native_image_child_main() { _exit(73); }
#endif

namespace {
constexpr char descriptor[] = "moe.kiwi.ladybird.NativeCompositor.v1";
constexpr uint32_t initialize_compositor = 16;
constexpr size_t maximum_parameters = 150 * 1024;
struct Parcel {
    OHIPCParcel* value { OH_IPCParcel_Create() };
    ~Parcel() { if (value) OH_IPCParcel_Destroy(value); }
};
struct ChildState {
    std::mutex mutex;
    std::condition_variable changed;
    enum class Mode { Waiting, ImageProbe, Compositor } mode { Mode::Waiting };
    std::atomic<bool> main_entered { false };
    int32_t owner_pid { -1 };
    uint32_t owner_uid { 0 };
    std::string parameters;
    std::array<std::string, 4> names;
    std::array<NativeChildProcess_Fd, 4> nodes {};
    size_t count { 0 };
    ~ChildState() { for (size_t n = 0; n < count; ++n) if (nodes[n].fd >= 0) close(nodes[n].fd); }
};
ChildState& child() { static auto* state = new ChildState; return *state; }

int child_request(uint32_t code, OHIPCParcel const* data, OHIPCParcel* reply, void*)
{
    auto& state = child();
    std::unique_lock lock(state.mutex);
    if (code >= 1 && code <= 4) {
        if (state.mode == ChildState::Mode::Compositor) return 1909001;
        // The probe validates its own descriptor and actual caller identity.
        auto result = ladybird_native_image_child_request(code, data, reply);
        if (!result && state.mode == ChildState::Mode::Waiting) {
            state.mode = ChildState::Mode::ImageProbe;
            state.changed.notify_all();
        }
        return result;
    }
    bool window_request = code >= Ladybird::OHOS::shared_window_register && code <= Ladybird::OHOS::shared_window_stats;
    if ((!window_request && code != initialize_compositor)
        || (window_request ? state.mode != ChildState::Mode::Compositor : state.mode != ChildState::Mode::Waiting)) return 1909001;
    auto* token = OH_IPCParcel_ReadString(data);
    int32_t owner_pid = -1, owner_uid = -1, count = 0;
    if (!token || strcmp(token, descriptor) || OH_IPCParcel_ReadInt32(data, &owner_pid)
        || OH_IPCParcel_ReadInt32(data, &owner_uid) || owner_pid <= 0 || owner_uid < 0
        || OH_IPCSkeleton_GetCallingPid() != static_cast<uint64_t>(owner_pid)
        || OH_IPCSkeleton_GetCallingUid() != static_cast<uint64_t>(owner_uid)
        || static_cast<uint32_t>(owner_uid) != getuid()) return 1909002;
    if (window_request) {
        if (!state.main_entered.load() || state.owner_pid != owner_pid || state.owner_uid != static_cast<uint32_t>(owner_uid)
            || !Ladybird::OHOS::LadybirdCompositorIpcEnabled()) return 1909002;
        lock.unlock();
        return Ladybird::OHOS::handle_shared_window_request(code, data, reply);
    }
    auto* parameters = OH_IPCParcel_ReadString(data);
    if (!parameters || strnlen(parameters, maximum_parameters) >= maximum_parameters
        || OH_IPCParcel_ReadInt32(data, &count) || (count != 2 && count != 4)) return 1909003;
    std::string owned_parameters(parameters);
    std::array<std::string, 4> names;
    std::array<int, 4> fds { -1, -1, -1, -1 };
    struct Cleanup {
        std::array<int, 4>& fds;
        ~Cleanup() { for (auto fd : fds) if (fd >= 0) close(fd); }
    } cleanup { fds };
    std::set<std::string> unique_names;
    for (int n = 0; n < count; ++n) {
        auto* name = OH_IPCParcel_ReadString(data);
        if (!name || strnlen(name, 20) >= 20) return 1909003;
        names[n] = name;
        if ((names[n] != "ipc" && names[n] != "startup" && names[n] != "stdout" && names[n] != "stderr")
            || !unique_names.insert(names[n]).second || OH_IPCParcel_ReadFileDescriptor(data, &fds[n])
            || fds[n] < 0 || fcntl(fds[n], F_SETFD, FD_CLOEXEC) < 0) return 1909003;
        // ReadFileDescriptor returns an owned duplicate. Keep it past this
        // transaction; the original service entry duplicates and closes it.
    }
    if (!unique_names.contains("ipc") || !unique_names.contains("startup")
        || (count == 4 && (!unique_names.contains("stdout") || !unique_names.contains("stderr")))) return 1909003;
    if (OH_IPCParcel_WriteInt32(reply, getpid()) || OH_IPCParcel_WriteInt32(reply, getuid())
        || OH_IPCParcel_WriteInt32(reply, owner_pid) || OH_IPCParcel_WriteInt32(reply, owner_uid)
        || OH_IPCParcel_WriteInt32(reply, count)) return 1909003;
    state.owner_pid = owner_pid;
    state.owner_uid = static_cast<uint32_t>(owner_uid);
    state.parameters = std::move(owned_parameters);
    state.count = static_cast<size_t>(count);
    for (int n = 0; n < count; ++n) {
        state.names[n] = std::move(names[n]);
        state.nodes[n] = { state.names[n].data(), fds[n], n + 1 < count ? &state.nodes[n + 1] : nullptr };
        fds[n] = -1;
    }
    state.mode = ChildState::Mode::Compositor;
    state.changed.notify_all();
    return 0;
}
#ifndef OH_LADYBIRD_COMPOSITOR_CONNECT_TIMEOUT_MS
#    define OH_LADYBIRD_COMPOSITOR_CONNECT_TIMEOUT_MS 20000
#endif
#ifndef OH_LADYBIRD_COMPOSITOR_QUARANTINE_MS
// Longer than the 35 s a never-initialized child waits before _exit(71) in
// NativeChildProcess_OnConnect, so any proxy from an abandoned attempt is dead.
#    define OH_LADYBIRD_COMPOSITOR_QUARANTINE_MS 45000
#endif
constexpr std::chrono::milliseconds compositor_connect_timeout { OH_LADYBIRD_COMPOSITOR_CONNECT_TIMEOUT_MS };
constexpr std::chrono::milliseconds compositor_quarantine { OH_LADYBIRD_COMPOSITOR_QUARANTINE_MS };
struct ParentStart {
    std::mutex mutex;
    std::condition_variable changed;
    bool accepting { false }, called { false }, abandoned { false };
    std::chrono::steady_clock::time_point abandoned_at {};
    int code { NCP_ERR_INTERNAL };
    OHIPCRemoteProxy* proxy { nullptr };
};
ParentStart& pending() { static auto* state = new ParentStart; return *state; }
void on_started(int code, OHIPCRemoteProxy* proxy)
{
    auto& state = pending();
    {
        std::lock_guard lock(state.mutex);
        if (!state.accepting || state.called) {
            // The late callback of a timed-out attempt has now been consumed;
            // it can no longer be mistaken for a later helper's connection.
            if (!state.accepting) state.abandoned = false;
            if (proxy) OH_IPCRemoteProxy_Destroy(proxy);
            return;
        }
        state.called = true; state.code = code; state.proxy = proxy;
    }
    state.changed.notify_all();
}
}

extern "C" __attribute__((visibility("default"))) OHIPCRemoteStub* NativeChildProcess_OnConnect()
{
    // No graphics API is loaded by selecting this endpoint.
    auto* stub = OH_IPCRemoteStub_Create("moe.kiwi.ladybird.NativeProcess.v1", child_request, nullptr, nullptr);
    if (stub) std::thread([] {
        std::this_thread::sleep_for(std::chrono::seconds(35));
        std::lock_guard lock(child().mutex);
        if (child().mode == ChildState::Mode::Waiting) _exit(71);
    }).detach();
    return stub;
}
extern "C" __attribute__((visibility("default"))) void NativeChildProcess_MainProc()
{
    auto& state = child();
    state.main_entered.store(true);
    ladybird_native_image_child_main_entered();
    std::unique_lock lock(state.mutex);
    if (!state.changed.wait_for(lock, std::chrono::seconds(30), [&] { return state.mode != ChildState::Mode::Waiting; })) _exit(71);
    auto mode = state.mode;
    if (mode == ChildState::Mode::ImageProbe) { lock.unlock(); ladybird_native_image_child_main(); _exit(0); }
    NativeChildProcess_Args args { state.parameters.data(), { state.nodes.data() } };
    lock.unlock();
    // The library and symbol cannot be selected by a request. The existing
    // bootstrap still verifies role, launch token, FDs, policy and readiness.
    auto* library = dlopen("libohos_service_bootstrap.so", RTLD_NOW | RTLD_LOCAL);
    auto entry = library ? reinterpret_cast<void (*)(NativeChildProcess_Args)>(dlsym(library, "LadybirdCompositorMain")) : nullptr;
    if (!entry) _exit(72);
    entry(args);
    _exit(1);
}

namespace Ladybird::OHOS {
bool LadybirdNativeCompositorIpcOwner(int32_t pid, uint32_t uid)
{
    auto& state = child();
    std::lock_guard lock(state.mutex);
    return state.mode == ChildState::Mode::Compositor && state.main_entered.load()
        && state.owner_pid == pid && state.owner_uid == uid;
}
NativeCompositorIpc::NativeCompositorIpc(OHIPCRemoteProxy* proxy) : m_proxy(proxy) { }
NativeCompositorIpc::~NativeCompositorIpc()
{
    std::lock_guard lock(m_mutex);
    if (m_proxy && m_recipient) OH_IPCRemoteProxy_RemoveDeathRecipient(m_proxy, m_recipient);
    if (m_proxy) OH_IPCRemoteProxy_Destroy(m_proxy);
    if (m_recipient) OH_IPCDeathRecipient_Destroy(m_recipient);
}
void NativeCompositorIpc::on_remote_death(void* opaque)
{
    (*static_cast<std::shared_ptr<std::atomic<bool>>*>(opaque))->store(true);
}
void NativeCompositorIpc::on_recipient_destroy(void* opaque)
{
    delete static_cast<std::shared_ptr<std::atomic<bool>>*>(opaque);
}
bool NativeCompositorIpc::attach_death_recipient()
{
    auto* lifetime = new std::shared_ptr<std::atomic<bool>>(m_remote_dead);
    m_recipient = OH_IPCDeathRecipient_Create(on_remote_death, on_recipient_destroy, lifetime);
    if (!m_recipient) delete lifetime;
    return m_recipient && !OH_IPCRemoteProxy_AddDeathRecipient(m_proxy, m_recipient);
}
bool NativeCompositorIpc::process_gone(int32_t owned_pid)
{
    // Only the manager's authenticated, owned child PID is checked. Do not
    // manufacture an exit signal from IPC death or a cached proxy state.
    // ProcessMonitor polls this on the GUI thread, including with timeout=0.
    // Probing liveness must not wait behind synchronous window IPC or destroy
    // Binder objects. Their owner releases them when the connection retires;
    // request methods already reject a dead remote via m_remote_dead.
    return owned_pid > 0 && kill(owned_pid, 0) < 0 && errno == ESRCH;
}
bool NativeCompositorIpc::window_request(uint32_t code, uint64_t context, int32_t bitmap,
    int32_t width, int32_t height, OHNativeWindow* window, SharedWindowStatus* status)
{
    std::lock_guard lock(m_mutex);
    if (!m_proxy || m_remote_dead->load()) return false;
    Parcel data, reply;
    if (!data.value || !reply.value) return false;
    bool valid = !OH_IPCParcel_WriteString(data.value, descriptor)
        && !OH_IPCParcel_WriteInt32(data.value, getpid()) && !OH_IPCParcel_WriteInt32(data.value, getuid());
    if (code != shared_window_disable)
        valid = valid && !OH_IPCParcel_WriteUint64(data.value, context) && !OH_IPCParcel_WriteInt32(data.value, bitmap);
    if (code == shared_window_register)
        valid = valid && !OH_IPCParcel_WriteInt32(data.value, width) && !OH_IPCParcel_WriteInt32(data.value, height)
            && !write_shared_window(window, data.value);
    // The timeout field is reserved for RPC and ignored by local IPC. These
    // fixed handlers do no rendering or waits on the Binder thread.
    OH_IPC_MessageOption option { OH_IPC_REQUEST_MODE_SYNC, 0, nullptr };
    if (!valid || OH_IPCRemoteProxy_SendRequest(m_proxy, code, data.value, reply.value, &option)) return false;
    int32_t active = 0, shared = 0;
    if (OH_IPCParcel_ReadInt32(reply.value, &active)) return false;
    if (code != shared_window_query) return active == 0;
    if (!status || OH_IPCParcel_ReadInt32(reply.value, &shared) || OH_IPCParcel_ReadUint64(reply.value, &status->serial)
        || OH_IPCParcel_ReadInt32(reply.value, &status->width) || OH_IPCParcel_ReadInt32(reply.value, &status->height)) return false;
    status->active = active == 1; status->shared = shared == 1;
    return (active == 0 || active == 1) && (shared == 0 || shared == 1);
}
bool NativeCompositorIpc::register_window(uint64_t context, int32_t bitmap, int32_t width, int32_t height, OHNativeWindow* window)
{ return window_request(shared_window_register, context, bitmap, width, height, window, nullptr); }
bool NativeCompositorIpc::query_window(uint64_t context, int32_t bitmap, SharedWindowStatus& status)
{ return window_request(shared_window_query, context, bitmap, 0, 0, nullptr, &status); }
bool NativeCompositorIpc::remove_window(uint64_t context, int32_t bitmap)
{ return window_request(shared_window_remove, context, bitmap, 0, 0, nullptr, nullptr); }
bool NativeCompositorIpc::disable_sharing()
{ return window_request(shared_window_disable, 0, 0, 0, 0, nullptr, nullptr); }
bool NativeCompositorIpc::shared_window_stats(SharedWindowStats& result)
{
    std::lock_guard lock(m_mutex);
    if (!m_proxy || m_remote_dead->load()) return false;
    Parcel data, reply;
    if (!data.value || !reply.value || OH_IPCParcel_WriteString(data.value, descriptor)
        || OH_IPCParcel_WriteInt32(data.value,getpid()) || OH_IPCParcel_WriteInt32(data.value,getuid())) return false;
    OH_IPC_MessageOption option { OH_IPC_REQUEST_MODE_SYNC,0,nullptr };
    if (OH_IPCRemoteProxy_SendRequest(m_proxy,Ladybird::OHOS::shared_window_stats,data.value,reply.value,&option)) return false;
    return !OH_IPCParcel_ReadUint64(reply.value,&result.registered) && !OH_IPCParcel_ReadUint64(reply.value,&result.pixels)
        && !OH_IPCParcel_ReadUint64(reply.value,&result.producer_surfaces)
        && !OH_IPCParcel_ReadUint64(reply.value,&result.surface_destroy_errors);
}
NativeCompositorIpcStart start_native_compositor_ipc(Ability_ChildProcessConfigs* configs,
    std::string const& parameters, std::span<NamedFd const> fds)
{
    auto& state = pending();
    {
        std::lock_guard lock(state.mutex);
        // The SDK callback has no userData. After a timed-out attempt, a late
        // callback must never be mistaken for a later helper's connection.
        // If it never arrives, the quarantine outlasts the abandoned child's
        // own self-exit deadline; a stale proxy would then fail initialization.
        if (state.abandoned && std::chrono::steady_clock::now() - state.abandoned_at >= compositor_quarantine)
            state.abandoned = false;
        if (state.abandoned || state.accepting) return { NCP_ERR_BUSY };
        state.accepting = true; state.called = false; state.code = NCP_ERR_INTERNAL;
    }
    int code = OH_Ability_CreateNativeChildProcessWithConfigs("libohos_native_process.so", configs, on_started);
    OHIPCRemoteProxy* proxy = nullptr;
    {
        std::unique_lock lock(state.mutex);
        if (!code && !state.changed.wait_for(lock, compositor_connect_timeout, [&] { return state.called; })) {
            state.abandoned = true; state.abandoned_at = std::chrono::steady_clock::now(); code = NCP_ERR_TIMEOUT;
        }
        state.accepting = false;
        if (!code) code = state.code;
        if (!code && state.proxy) { proxy = state.proxy; state.proxy = nullptr; }
        else if (state.proxy) { OH_IPCRemoteProxy_Destroy(state.proxy); state.proxy = nullptr; }
    }
    if (code || !proxy) return { code ? code : NCP_ERR_CONNECTION_FAILED };
    auto connection = std::make_shared<NativeCompositorIpc>(proxy);
    Parcel data, reply;
    if (!data.value || !reply.value) return { NCP_ERR_INTERNAL };
    bool valid = !OH_IPCParcel_WriteString(data.value, descriptor)
        && !OH_IPCParcel_WriteInt32(data.value, getpid()) && !OH_IPCParcel_WriteInt32(data.value, getuid())
        && !OH_IPCParcel_WriteString(data.value, parameters.c_str())
        && !OH_IPCParcel_WriteInt32(data.value, static_cast<int32_t>(fds.size()));
    for (auto const& fd : fds) valid = valid && !OH_IPCParcel_WriteString(data.value, fd.name.c_str())
        && !OH_IPCParcel_WriteFileDescriptor(data.value, fd.fd);
    auto sent = valid ? OH_IPCRemoteProxy_SendRequest(proxy, initialize_compositor, data.value, reply.value, nullptr) : -1;
    int32_t pid = -1, uid = -1, owner_pid = -1, owner_uid = -1, count = -1;
    if (sent || OH_IPCParcel_ReadInt32(reply.value, &pid) || OH_IPCParcel_ReadInt32(reply.value, &uid)
        || OH_IPCParcel_ReadInt32(reply.value, &owner_pid) || OH_IPCParcel_ReadInt32(reply.value, &owner_uid)
        || OH_IPCParcel_ReadInt32(reply.value, &count) || pid <= 0 || pid == getpid()
        || uid != static_cast<int32_t>(getuid()) || owner_pid != getpid()
        || owner_uid != static_cast<int32_t>(getuid()) || count != static_cast<int32_t>(fds.size())) return { NCP_ERR_CONNECTION_FAILED };
    if (!connection->attach_death_recipient()) {
        (void)OH_Ability_KillChildProcess(pid);
        return { NCP_ERR_CONNECTION_FAILED };
    }
    return { NCP_NO_ERROR, pid, std::move(connection) };
}
}
