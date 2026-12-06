// SPDX-License-Identifier: BSD-2-Clause
#include "ChildProcessManager.h"
#include "ServicePolicy.h"
#include "NativeCompositorIpc.h"
#include <algorithm>
#include <array>
#include <cstdio>
#include <fcntl.h>
#include <set>
#include <unistd.h>

namespace Ladybird::OHOS {

ChildProcessManager& ChildProcessManager::the()
{
    // Process lifetime: callbacks never reference a destroyed manager during
    // application teardown. System teardown releases this bounded registry.
    static auto* manager = new ChildProcessManager;
    return *manager;
}

int ChildProcessManager::initialize()
{
    std::lock_guard operation(m_operations);
    auto began = std::chrono::steady_clock::now();
    auto failed = [&](char const* stage, int code) {
        auto elapsed = std::chrono::duration_cast<std::chrono::microseconds>(
            std::chrono::steady_clock::now() - began).count();
        // Bounded failure evidence only: no launch tokens, URLs or settings.
        // Do not retry registration or start helpers without exit monitoring.
        fprintf(stderr, "OHLadybird.NativeInit {\"pid\":%d,\"stage\":\"%s\",\"code\":%d,\"elapsedUs\":%lld}\n",
            static_cast<int>(getpid()), stage, code, static_cast<long long>(elapsed));
        return code;
    };
    if (m_initialized)
        return getpid() == m_owner_pid ? NCP_NO_ERROR : failed("ownerProcess", NCP_ERR_ALREADY_IN_CHILD);
    if (OH_Ability_GetCurrentChildProcessArgs())
        return failed("childProcessArgs", NCP_ERR_ALREADY_IN_CHILD);
    if (!OH_Ability_IsNativeChildProcessSupported())
        return failed("nativeChildProcessSupport", NCP_ERR_NOT_SUPPORTED);
    auto result = OH_Ability_RegisterNativeChildProcessExitCallback(on_exit);
    if (result == NCP_NO_ERROR) {
        m_owner_pid = getpid();
        m_initialized = true;
    } else
        return failed("registerExitCallback", result);
    return result;
}

static bool valid_name(std::string const& name, size_t maximum)
{
    if (name.empty() || name.size() > maximum)
        return false;
    for (unsigned char c : name) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')
            || (c >= '0' && c <= '9') || c == '_'))
            return false;
    }
    return true;
}

StartResult ChildProcessManager::start(Helper helper, std::string const& name, Isolation isolation,
    std::string const& parameters, std::span<NamedFd const> fds)
{
    std::lock_guard operation(m_operations);
    if (!m_initialized || getpid() != m_owner_pid)
        return { NCP_ERR_ALREADY_IN_CHILD, -1 };
    char const* entry = nullptr;
    switch (helper) {
    case Helper::Probe: entry = "libohos_child_probe.so:LadybirdProbeMain"; break;
    case Helper::LivenessProbe: entry = "libohos_child_probe.so:LadybirdLivenessMain"; break;
    case Helper::WebContent: entry = "libohos_service_bootstrap.so:LadybirdWebContentMain"; break;
    case Helper::RequestServer: entry = "libohos_service_bootstrap.so:LadybirdRequestServerMain"; break;
    case Helper::ImageDecoder: entry = "libohos_service_bootstrap.so:LadybirdImageDecoderMain"; break;
    case Helper::MediaServer: entry = "libohos_service_bootstrap.so:LadybirdMediaServerMain"; break;
    case Helper::AudioServer: entry = "libohos_service_bootstrap.so:LadybirdAudioServerMain"; break;
    case Helper::VideoDecoderServer: entry = "libohos_service_bootstrap.so:LadybirdVideoDecoderServerMain"; break;
    case Helper::Compositor: entry = "libohos_service_bootstrap.so:LadybirdCompositorMain"; break;
    }
    // Use 19 bytes for FD names, leaving the documented 20-byte buffer room
    // for NUL. Parameters include their terminator in the 150 KiB bound.
    if (!entry || (isolation != Isolation::Shared && isolation != Isolation::IndependentUid)
        || !valid_name(name, 64) || parameters.size() >= 150 * 1024
        || parameters.find('\0') != std::string::npos || fds.size() > 16)
        return { NCP_ERR_INVALID_PARAM, -1 };
    if (helper != Helper::Probe && helper != Helper::LivenessProbe) {
        // NB: The AudioServer plays through OHAudio, whose audio policy service SELinux denies to isolated processes.
        auto expected_isolation = helper == Helper::RequestServer || helper == Helper::MediaServer || helper == Helper::AudioServer
            ? Isolation::Shared : Isolation::IndependentUid;
        if (helper == Helper::Compositor && !compositor_has_independent_uid())
            expected_isolation = Isolation::Shared;
        if (isolation != expected_isolation)
            return { NCP_ERR_INVALID_PARAM, -1 };
    }
    std::set<std::string> names;
    for (auto const& fd : fds) {
        if (!valid_name(fd.name, 19) || fd.fd < 0 || !names.insert(fd.name).second)
            return { NCP_ERR_INVALID_PARAM, -1 };
    }
    {
        std::lock_guard lock(m_mutex);
        if (m_children.size() >= 50)
            return { NCP_ERR_MAX_CHILD_PROCESSES_REACHED, -1 };
    }
    auto* configs = OH_Ability_CreateChildProcessConfigs();
    if (!configs)
        return { NCP_ERR_INTERNAL, -1 };
    struct ConfigGuard {
        Ability_ChildProcessConfigs* configs;
        ~ConfigGuard() { OH_Ability_DestroyChildProcessConfigs(configs); }
    } guard { configs };
    int code = OH_Ability_ChildProcessConfigs_SetProcessName(configs, name.c_str());
    if (code == NCP_NO_ERROR)
        code = OH_Ability_ChildProcessConfigs_SetIsolationMode(configs,
            isolation == Isolation::Shared ? NCP_ISOLATION_MODE_NORMAL : NCP_ISOLATION_MODE_ISOLATED);
    if (code == NCP_NO_ERROR)
        code = OH_Ability_ChildProcessConfigs_SetIsolationUid(configs, isolation == Isolation::IndependentUid);
    if (code != NCP_NO_ERROR)
        return { code, -1 };

    if (helper == Helper::Compositor && LadybirdCompositorIpcEnabled()) {
        if (isolation != Isolation::Shared) return { NCP_ERR_INVALID_PARAM, -1 };
        auto started = start_native_compositor_ipc(configs, parameters, fds);
        if (started.code != NCP_NO_ERROR) return { started.code, -1 };
        {
            std::lock_guard lock(m_mutex);
            State state;
            state.ipc = std::move(started.connection);
            m_children.insert_or_assign(started.pid, std::move(state));
        }
        return { NCP_NO_ERROR, started.pid };
    }

    // SDK consumes these arguments synchronously. Keep names, nodes and owned
    // duplicated FDs alive until it returns; callers retain their original FDs.
    std::array<NativeChildProcess_Fd, 16> nodes {};
    struct FdGuard {
        std::array<NativeChildProcess_Fd, 16>& nodes;
        size_t count = 0;
        ~FdGuard() { for (size_t i = 0; i < count; ++i) close(nodes[i].fd); }
    } owned { nodes };
    for (size_t i = 0; i < fds.size(); ++i) {
        auto fd = fcntl(fds[i].fd, F_DUPFD_CLOEXEC, 0);
        if (fd < 0)
            return { NCP_ERR_INVALID_PARAM, -1 };
        nodes[i] = { const_cast<char*>(fds[i].name.c_str()), fd,
            i + 1 < fds.size() ? &nodes[i + 1] : nullptr };
        ++owned.count;
    }
    NativeChildProcess_Args args { const_cast<char*>(parameters.c_str()),
        { fds.empty() ? nullptr : nodes.data() } };
    {
        std::lock_guard lock(m_mutex);
        m_launching = true;
        m_early_exits.clear();
    }
    int32_t pid = -1;
    code = OH_Ability_StartNativeChildProcessWithConfigs(entry, args, configs, &pid);
    {
        std::lock_guard lock(m_mutex);
        if (code == NCP_NO_ERROR && pid > 0) {
            State state;
            if (auto found = m_early_exits.find(pid); found != m_early_exits.end())
                state.exit = found->second;
            m_children.insert_or_assign(pid, state);
        } else if (code == NCP_NO_ERROR) {
            code = NCP_ERR_INTERNAL;
        }
        m_launching = false;
        m_early_exits.clear();
    }
    m_changed.notify_all();
    return { code, code == NCP_NO_ERROR ? pid : -1 };
}

void ChildProcessManager::on_exit(int32_t pid, int32_t signal)
{
    auto& self = the();
    {
        std::lock_guard lock(self.m_mutex);
        if (auto found = self.m_children.find(pid); found != self.m_children.end())
            found->second.exit = ExitInfo { pid, signal };
        else if (self.m_launching && self.m_early_exits.size() < 50)
            self.m_early_exits.emplace(pid, ExitInfo { pid, signal });
    }
    self.m_changed.notify_all();
    if (signal != 0)
        fprintf(stderr, "OHLadybird.NativeExit parentPid=%d pid=%d signal=%d\n", static_cast<int>(getpid()), pid, signal);
}

int ChildProcessManager::terminate(int32_t pid)
{
    std::lock_guard operation(m_operations);
    {
        std::lock_guard lock(m_mutex);
        auto found = m_children.find(pid);
        if (getpid() != m_owner_pid || found == m_children.end() || found->second.exit)
            return NCP_ERR_INVALID_PID;
    }
    return OH_Ability_KillChildProcess(pid);
}

std::optional<ExitInfo> ChildProcessManager::wait_for_exit(int32_t pid, std::chrono::milliseconds timeout)
{
    std::unique_lock lock(m_mutex);
    auto update_ipc_exit = [&] {
        auto found = m_children.find(pid);
        if (found != m_children.end() && !found->second.exit && found->second.ipc
            && found->second.ipc->process_gone(pid)) found->second.exit = ExitInfo { pid, 0, false };
    };
    update_ipc_exit();
    if (auto found = m_children.find(pid); found != m_children.end() && found->second.ipc && timeout.count() > 0) {
        auto deadline = std::chrono::steady_clock::now() + timeout;
        while (!found->second.exit && std::chrono::steady_clock::now() < deadline) {
            // Short callers must not turn into a fixed 50 ms GUI-thread wait.
            m_changed.wait_until(lock, std::min(deadline,
                std::chrono::steady_clock::now() + std::chrono::milliseconds(50)));
            update_ipc_exit();
            found = m_children.find(pid);
            if (found == m_children.end()) return std::nullopt;
        }
        return found->second.exit;
    }
    m_changed.wait_for(lock, timeout, [&] {
        auto found = m_children.find(pid);
        return found == m_children.end() || found->second.exit.has_value();
    });
    auto found = m_children.find(pid);
    return found == m_children.end() ? std::nullopt : found->second.exit;
}

bool ChildProcessManager::forget_exited(int32_t pid)
{
    std::optional<State> removed;
    {
        std::lock_guard lock(m_mutex);
        auto found = m_children.find(pid);
        if (found == m_children.end() || !found->second.exit)
            return false;
        removed.emplace(std::move(found->second));
        m_children.erase(found);
    }
    // Releasing a Binder proxy/death recipient can wait for platform work.
    // Never do that while holding the registry needed by exit callbacks.
    return true;
}

bool ChildProcessManager::owns(int32_t pid)
{
    std::lock_guard operation(m_operations);
    std::lock_guard lock(m_mutex);
    return m_initialized && getpid() == m_owner_pid && m_children.contains(pid);
}

size_t ChildProcessManager::running_count()
{
    std::lock_guard lock(m_mutex);
    size_t count = 0;
    for (auto const& [pid, state] : m_children) {
        if (!state.exit)
            ++count;
    }
    return count;
}
std::pair<int32_t, std::shared_ptr<NativeCompositorIpc>> ChildProcessManager::compositor_ipc()
{
    std::lock_guard lock(m_mutex);
    if (getpid() != m_owner_pid) return { -1, nullptr };
    for (auto const& [pid, state] : m_children)
        if (!state.exit && state.ipc) return { pid, state.ipc };
    return { -1, nullptr };
}
}
