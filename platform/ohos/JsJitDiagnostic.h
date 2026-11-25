#pragma once

namespace Ladybird::OHOS::JsJit {

template<typename Mode, typename Permission, typename Device>
char const* check(Mode query, Permission permission, Device device)
{
    int mode = query();
    if (mode != 0)
        return mode == 1 ? "secure-shield" : "mode-unknown";
    int granted = permission();
    if (granted != 1)
        return granted == 0 ? "acl-denied" : "acl-unknown";
    return device() ? nullptr : "device-unsupported";
}

template<typename Check, typename Install>
char const* configure(bool requested, int& error, Check check_policy, Install install)
{
    error = 0;
    if (!requested)
        return "disabled";
    if (auto reason = check_policy())
        return reason;
    error = install();
    return error ? "code-install-failed" : "active";
}

}

#ifdef __OHOS__
#include <accesstoken/ability_access_control.h>
#include <cstring>
#include <deviceinfo.h>
#include <dlfcn.h>
#if __has_include(<DeviceSecurityKit/device_security_mode.h>)
#    include <DeviceSecurityKit/device_security_mode.h>
#endif

namespace Ladybird::OHOS::JsJit {

template<typename Function>
Function load(char const* soname, char const* symbol)
{
    auto* library = dlopen(soname, RTLD_NOW | RTLD_LOCAL);
    return library ? reinterpret_cast<Function>(dlsym(library, symbol)) : nullptr;
}

inline char const* denial_reason()
{
    return check([] {
#if __has_include(<DeviceSecurityKit/device_security_mode.h>)
        static_assert(DSM_NORMAL_MODE == 0 && DSM_SECURE_SHIELD_MODE == 1);
        static auto query = load<decltype(&HMS_DSM_GetDeviceSecurityMode)>("libdevice_security_mode.z.so", "HMS_DSM_GetDeviceSecurityMode");
        if (query)
            return static_cast<int>(query());
#endif
        return -1;
    }, [] {
        static auto permission = load<decltype(&OH_AT_CheckSelfPermission)>("libability_access_control.so", "OH_AT_CheckSelfPermission");
        return permission ? static_cast<int>(permission("ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY")) : -1;
    }, [] {
        static auto device = load<decltype(&OH_GetDeviceType)>("libdeviceinfo_ndk.z.so", "OH_GetDeviceType");
        auto* type = device ? device() : nullptr;
        return type && (std::strcmp(type, "2in1") == 0 || std::strcmp(type, "tablet") == 0);
    });
}

}
#endif
