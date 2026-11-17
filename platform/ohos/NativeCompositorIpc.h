// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#include <AbilityKit/native_child_process.h>
#include <IPCKit/ipc_cremote_object.h>
#include <atomic>
#include <memory>
#include <mutex>
#include <span>
#include <string>
#include "OhosSharedWindow.h"

namespace Ladybird::OHOS {
struct NamedFd;

// Only the fixed packaged Compositor may use this private system-object channel.
// Ordinary launches continue to use StartNativeChildProcessWithConfigs.
class NativeCompositorIpc final {
public:
    explicit NativeCompositorIpc(OHIPCRemoteProxy*);
    ~NativeCompositorIpc();
    bool attach_death_recipient();
    bool process_gone(int32_t owned_pid);
    bool register_window(uint64_t context, int32_t bitmap, int32_t width, int32_t height, OHNativeWindow*);
    bool query_window(uint64_t context, int32_t bitmap, SharedWindowStatus&);
    bool remove_window(uint64_t context, int32_t bitmap);
    bool disable_sharing();
    bool shared_window_stats(SharedWindowStats&);
private:
    bool window_request(uint32_t, uint64_t, int32_t, int32_t, int32_t, OHNativeWindow*, SharedWindowStatus*);
    static void on_remote_death(void*);
    static void on_recipient_destroy(void*);
    std::mutex m_mutex;
    OHIPCRemoteProxy* m_proxy { nullptr };
    OHIPCDeathRecipient* m_recipient { nullptr };
    std::shared_ptr<std::atomic<bool>> m_remote_dead { std::make_shared<std::atomic<bool>>(false) };
};
struct NativeCompositorIpcStart {
    int code { NCP_ERR_INTERNAL };
    int32_t pid { -1 };
    std::shared_ptr<NativeCompositorIpc> connection;
};
NativeCompositorIpcStart start_native_compositor_ipc(Ability_ChildProcessConfigs*,
    std::string const& parameters, std::span<NamedFd const>);

// A service checks these after its original launch-token validation.
extern "C" __attribute__((visibility("default"))) bool LadybirdNativeCompositorIpcOwner(int32_t pid, uint32_t uid);
}
