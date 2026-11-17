// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/Error.h>
#include <AK/StringView.h>

namespace Ladybird::OHOS {
// Populated only after the Native Child Process entry validates its launch
// envelope against the connected UNIX socket's actual peer credentials.
ErrorOr<void> verify_service_sandbox(StringView expected_role, bool independent_uid);
// Bounded graphics diagnostics from the validated isolated Compositor entry.
void report_graphics_diagnostic(StringView detail);
}
