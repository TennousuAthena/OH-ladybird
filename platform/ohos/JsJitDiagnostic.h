#pragma once

#include <cerrno>
#include <sys/mman.h>
#include <unistd.h>

namespace Ladybird::OHOS::JsJit {

struct Result {
    bool active;
    char const* reason;
    int error;
};

template<typename Mode, typename Permission, typename Map, typename Unmap, typename Activate>
Result evaluate(bool requested, Mode query_mode, Permission check_permission, Map map, Unmap unmap, Activate activate)
{
    if (!requested)
        return { false, "disabled", 0 };
    int mode = query_mode();
    if (mode != 0)
        return { false, mode == 1 ? "secure-shield" : "mode-unknown", 0 };
    int permission = check_permission();
    if (permission != 1)
        return { false, permission == 0 ? "acl-denied" : "acl-unknown", 0 };
    constexpr size_t size = 4 * 1024 * 1024;
    void* region = map(nullptr, size, PROT_READ | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (region == MAP_FAILED)
        return { false, "mmap-failed", errno };
    if (unmap(region, size) != 0)
        return { false, "munmap-failed", errno };
    return activate();
}

}

#ifdef __OHOS__
#include <accesstoken/ability_access_control.h>
#include <dlfcn.h>
#if __has_include(<DeviceSecurityKit/device_security_mode.h>)
#    include <DeviceSecurityKit/device_security_mode.h>
#endif

namespace Ladybird::OHOS::JsJit {

inline int process_permission()
{
    int permission = -1;
    if (auto library = dlopen("libability_access_control.so", RTLD_NOW | RTLD_LOCAL)) {
        auto check = reinterpret_cast<decltype(&OH_AT_CheckSelfPermission)>(dlsym(library, "OH_AT_CheckSelfPermission"));
        if (check)
            permission = check("ohos.permission.kernel.ALLOW_EXECUTABLE_FORT_MEMORY");
        dlclose(library);
    }
    return permission;
}

inline int security_mode()
{
    int mode = -1;
#if __has_include(<DeviceSecurityKit/device_security_mode.h>)
    static_assert(DSM_NORMAL_MODE == 0);
    if (auto library = dlopen("libdevice_security_mode.z.so", RTLD_NOW | RTLD_LOCAL)) {
        auto query = reinterpret_cast<decltype(&HMS_DSM_GetDeviceSecurityMode)>(dlsym(library, "HMS_DSM_GetDeviceSecurityMode"));
        if (query)
            mode = static_cast<int>(query());
        dlclose(library);
    }
#endif
    return mode;
}

inline Result configure(bool requested)
{
    return evaluate(requested, security_mode, process_permission, mmap, munmap, [] {
        return Result { false, "allocator-unsupported", 0 };
    });
}

}
#endif
