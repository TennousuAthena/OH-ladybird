#include "../../platform/ohos/JsJitDiagnostic.h"
#include <cassert>
#include <cstring>
#include <string>

int main()
{
    std::string calls;
    int error = 0;
    char token;
    auto map = [&](void* address, size_t size, int prot, int flags, int fd, off_t offset) -> void* {
        calls += 'M';
        assert(!address && size == 4 * 1024 * 1024 && prot == (PROT_READ | PROT_EXEC));
        assert(flags == (MAP_PRIVATE | MAP_ANONYMOUS) && fd == -1 && offset == 0);
        errno = error;
        return error ? MAP_FAILED : &token;
    };
    int release_error = 0;
    auto unmap = [&](void* address, size_t size) {
        calls += 'U';
        assert(address == &token && size == 4 * 1024 * 1024);
        errno = release_error;
        return release_error ? -1 : 0;
    };
    using namespace Ladybird::OHOS::JsJit;
    bool supported = false;
    auto check = [&](bool requested, int mode, int acl, char const* reason, char const* sequence, int expected_errno) {
        calls.clear();
        auto result = evaluate(requested, [&] { calls += 'S'; return mode; }, [&] { calls += 'P'; return acl; }, map, unmap, [&] {
            calls += 'A';
            return Result { supported, supported ? "active" : "allocator-unsupported", 0 };
        });
        assert(result.active == (strcmp(reason, "active") == 0));
        assert(!strcmp(result.reason, reason) && calls == sequence && result.error == expected_errno);
    };
    check(false, 0, 1, "disabled", "", 0);
    check(true, 1, 1, "secure-shield", "S", 0);
    check(true, 3, 1, "mode-unknown", "S", 0);
    check(true, -1, 1, "mode-unknown", "S", 0);
    check(true, 0, -1, "acl-unknown", "SP", 0);
    check(true, 0, 0, "acl-denied", "SP", 0);
    int errors[] = { EPERM, EACCES, ENOMEM };
    for (int failure : errors) {
        error = failure;
        check(true, 0, 1, "mmap-failed", "SPM", failure);
    }
    error = 0;
    release_error = EINVAL;
    check(true, 0, 1, "munmap-failed", "SPMU", EINVAL);
    release_error = 0;
    check(true, 0, 1, "allocator-unsupported", "SPMUA", 0);
    supported = true;
    check(true, 0, 1, "active", "SPMUA", 0);
}
