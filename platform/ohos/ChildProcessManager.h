// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#include <AbilityKit/native_child_process.h>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <map>
#include <mutex>
#include <memory>
#include <optional>
#include <span>
#include <string>

namespace Ladybird::OHOS {
class NativeCompositorIpc;

// Only packaged, explicitly registered entry points may be launched. Add actual
// browser helpers here when their shared libraries and entry points are built.
enum class Helper { Probe, LivenessProbe, WebContent, RequestServer, ImageDecoder, MediaServer, Compositor, AudioServer, VideoDecoderServer };
enum class Isolation { Shared, IndependentUid };
struct NamedFd { std::string name; int fd; };
struct StartResult { int code; int32_t pid; };
// CreateNativeChildProcess reports no exit signal. signal_available prevents
// its process-removal observation from being interpreted as a POSIX status.
struct ExitInfo { int32_t pid; int32_t signal; bool signal_available { true }; };

class ChildProcessManager final {
public:
    static ChildProcessManager& the();
    int initialize();
    StartResult start(Helper, std::string const& name, Isolation,
        std::string const& parameters, std::span<NamedFd const>);
    int terminate(int32_t pid);
    std::optional<ExitInfo> wait_for_exit(int32_t pid, std::chrono::milliseconds);
    bool forget_exited(int32_t pid);
    bool owns(int32_t pid);
    size_t running_count();
    std::pair<int32_t, std::shared_ptr<NativeCompositorIpc>> compositor_ipc();

private:
    ChildProcessManager() = default;
    static void on_exit(int32_t pid, int32_t signal);
    struct State { std::optional<ExitInfo> exit; std::shared_ptr<NativeCompositorIpc> ipc; };
    std::mutex m_operations;
    std::mutex m_mutex;
    std::condition_variable m_changed;
    std::map<int32_t, State> m_children;
    std::map<int32_t, ExitInfo> m_early_exits;
    int32_t m_owner_pid = -1;
    bool m_initialized = false;
    bool m_launching = false;
};
}
