#include <AK/Platform.h>
#include <AK/Types.h>
#include <string>

#if !defined(AK_OS_OHOS) || defined(AK_OS_LINUX) || defined(AK_OS_ANDROID)
#    error "HarmonyOS must be recognized as its own AK platform"
#endif
static_assert(ARCH(AARCH64) && sizeof(void*) == 8);
static_assert(sizeof(u64) == 8);

extern "C" u32 ohos_rust_probe();

extern "C" u32 ohos_platform_probe()
{
    // Exercise real C++ and Rust standard-library linkage. Device execution
    // remains a separate check; this library is not an AK/LibCore build.
    const std::string marker = "OHOS";
    return marker.size() == 4 ? ohos_rust_probe() : 0;
}
