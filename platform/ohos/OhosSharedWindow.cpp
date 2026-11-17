// SPDX-License-Identifier: BSD-2-Clause
#include "OhosSharedWindow.h"
#include "ServicePolicy.h"
#include <dlfcn.h>
#include <map>
#include <mutex>

namespace Ladybird::OHOS {
namespace {
std::atomic<uint64_t> live_producer_surfaces { 0 }, producer_destroy_errors { 0 };
struct WindowApi {
    void* library { dlopen("libnative_window.so", RTLD_NOW | RTLD_LOCAL) };
#define PROC(name) decltype(&::name) name { library ? reinterpret_cast<decltype(&::name)>(dlsym(library, #name)) : nullptr }
    PROC(OH_NativeWindow_WriteToParcel);
    PROC(OH_NativeWindow_ReadFromParcel);
    PROC(OH_NativeWindow_DestroyNativeWindow);
#undef PROC
    bool valid() const { return OH_NativeWindow_WriteToParcel && OH_NativeWindow_ReadFromParcel && OH_NativeWindow_DestroyNativeWindow; }
};
WindowApi& api() { static WindowApi value; return value; }
using Key = std::pair<uint64_t, int32_t>;
struct Registry {
    std::mutex mutex;
    std::map<Key, std::shared_ptr<SharedNativeWindow>> windows;
};
Registry& registry() { static auto* value = new Registry; return *value; }
}
SharedNativeWindow::~SharedNativeWindow()
{
    if (window) api().OH_NativeWindow_DestroyNativeWindow(window);
}
int write_shared_window(OHNativeWindow* window, OHIPCParcel* parcel)
{
    return window && api().valid() ? api().OH_NativeWindow_WriteToParcel(window, parcel) : -1;
}
std::shared_ptr<SharedNativeWindow> find_shared_window(uint64_t context, int32_t bitmap)
{
    auto& state = registry();
    std::lock_guard lock(state.mutex);
    auto found = state.windows.find({ context, bitmap });
    return found == state.windows.end() ? nullptr : found->second;
}
void finish_shared_window_frame(std::shared_ptr<SharedNativeWindow> const& window, bool shared)
{
    if (!window) return;
    std::lock_guard lock(window->status_mutex);
    window->shared = shared;
    ++window->serial;
}
int handle_shared_window_request(uint32_t code, OHIPCParcel const* data, OHIPCParcel* reply)
{
    auto& state = registry();
    std::lock_guard lock(state.mutex);
    if (code == shared_window_stats) {
        uint64_t pixels = 0;
        for (auto const& [_, window] : state.windows) pixels += static_cast<uint64_t>(window->width) * window->height;
        return OH_IPCParcel_WriteUint64(reply,state.windows.size()) || OH_IPCParcel_WriteUint64(reply,pixels)
            || OH_IPCParcel_WriteUint64(reply,live_producer_surfaces.load())
            || OH_IPCParcel_WriteUint64(reply,producer_destroy_errors.load()) ? 1909003 : 0;
    }
    if (code == shared_window_disable) {
        LadybirdDisableGpuImageSharing();
        for (auto const& [_, window] : state.windows) window->retired.store(true);
        state.windows.clear();
        return OH_IPCParcel_WriteInt32(reply, 0) ? 1909003 : 0;
    }
    uint64_t context = 0;
    int32_t bitmap = -1;
    if (OH_IPCParcel_ReadUint64(data, &context) || OH_IPCParcel_ReadInt32(data, &bitmap)
        || !context || bitmap < 0) return 1909003;
    Key key { context, bitmap };
    if (code == shared_window_register) {
        if (!LadybirdGpuImageSharingActive() || state.windows.contains(key) || state.windows.size() >= 64) return 1909004;
        int32_t width = 0, height = 0;
        if (OH_IPCParcel_ReadInt32(data, &width) || OH_IPCParcel_ReadInt32(data, &height)
            || width <= 0 || height <= 0 || width > 16384 || height > 16384
            || static_cast<uint64_t>(width) * height > 16 * 1024 * 1024 || !api().valid()) return 1909003;
        uint64_t existing_pixels = 0;
        for (auto const& [_, window] : state.windows) existing_pixels += static_cast<uint64_t>(window->width) * window->height;
        if (existing_pixels + static_cast<uint64_t>(width) * height > 48 * 1024 * 1024) return 1909004;
        auto window = std::make_shared<SharedNativeWindow>();
        window->width = width; window->height = height;
        if (api().OH_NativeWindow_ReadFromParcel(const_cast<OHIPCParcel*>(data), &window->window) || !window->window) return 1909003;
        if (OH_IPCParcel_WriteInt32(reply, 0)) return 1909003;
        state.windows.emplace(key, std::move(window));
        return 0;
    }
    auto found = state.windows.find(key);
    if (code == shared_window_remove) {
        if (found != state.windows.end()) { found->second->retired.store(true); state.windows.erase(found); }
        return OH_IPCParcel_WriteInt32(reply, 0) ? 1909003 : 0;
    }
    if (code != shared_window_query) return 1909001;
    auto window = found == state.windows.end() ? nullptr : found->second;
    bool active = LadybirdGpuImageSharingActive() && window && !window->retired.load();
    std::unique_lock<std::mutex> status_lock;
    if (window) status_lock = std::unique_lock(window->status_mutex);
    return OH_IPCParcel_WriteInt32(reply, active) || OH_IPCParcel_WriteInt32(reply, window && window->shared)
        || OH_IPCParcel_WriteUint64(reply, window ? window->serial : 0)
        || OH_IPCParcel_WriteInt32(reply, window ? window->width : 0)
        || OH_IPCParcel_WriteInt32(reply, window ? window->height : 0) ? 1909003 : 0;
}
void shared_producer_surface_created() { live_producer_surfaces.fetch_add(1); }
void shared_producer_surface_destroyed(bool success)
{
    if (success) live_producer_surfaces.fetch_sub(1);
    else producer_destroy_errors.fetch_add(1);
}
}
