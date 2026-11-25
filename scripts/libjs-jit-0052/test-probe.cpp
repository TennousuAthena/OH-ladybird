#include "../../platform/ohos/JsJitDiagnostic.h"
#include <cassert>
#include <cerrno>
#include <cstring>
#include <string>

int main()
{
    using namespace Ladybird::OHOS::JsJit;
    auto verify = [](bool requested, int mode, int grant, bool device, int failure, char const* reason, char const* order) {
        std::string calls;
        int error = -1;
        auto result = configure(requested, error, [&] {
            return check([&] { calls += 'S'; return mode; }, [&] { calls += 'P'; return grant; }, [&] { calls += 'D'; return device; });
        }, [&] { calls += 'I'; return failure; });
        assert(!std::strcmp(result, reason) && calls == order && error == ((!calls.empty() && calls.back() == 'I') ? failure : 0));
    };
    verify(false, 0, 1, true, 0, "disabled", "");
    verify(true, 1, 1, true, 0, "secure-shield", "S");
    verify(true, -1, 1, true, 0, "mode-unknown", "S");
    verify(true, 0, -1, true, 0, "acl-unknown", "SP");
    verify(true, 0, 0, true, 0, "acl-denied", "SP");
    verify(true, 0, 1, false, 0, "device-unsupported", "SPD");
    verify(true, 0, 1, true, EACCES, "code-install-failed", "SPDI");
    verify(true, 0, 1, true, ENOMEM, "code-install-failed", "SPDI");
    verify(true, 0, 1, true, 0, "active", "SPDI");
}
