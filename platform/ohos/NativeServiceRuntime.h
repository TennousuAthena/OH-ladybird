// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/Error.h>
#include <AK/StringView.h>
#include <sys/types.h>
namespace WebView {
ErrorOr<void> observe_native_service_runtime(int fd, pid_t, StringView role);
}
