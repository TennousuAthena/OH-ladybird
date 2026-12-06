// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <IPCKit/ipc_cparcel.h>
#include <native_window/external_window.h>
#include <atomic>
#include <cstdint>
#include <memory>

namespace Ladybird::OHOS {
constexpr uint32_t shared_window_register = 32,
    shared_window_remove = 34, shared_window_disable = 35, shared_window_stats = 36;
struct SharedWindowStats {
    uint64_t registered { 0 }, pixels { 0 }, producer_surfaces { 0 }, surface_destroy_errors { 0 };
};
struct SharedNativeWindow {
    OHNativeWindow* window { nullptr };
    int32_t width { 0 }, height { 0 };
    std::atomic<bool> retired { false };
    ~SharedNativeWindow();
};
// Called only after the native Compositor broker authenticates its owner.
int handle_shared_window_request(uint32_t, OHIPCParcel const*, OHIPCParcel*);
std::shared_ptr<SharedNativeWindow> find_shared_window(uint64_t context, int32_t bitmap);
int write_shared_window(OHNativeWindow*, OHIPCParcel*);
void shared_producer_surface_created();
void shared_producer_surface_destroyed(bool success);
}
