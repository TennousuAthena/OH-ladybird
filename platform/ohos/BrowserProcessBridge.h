// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <LibWebView/Process.h>
#include <AK/JsonObject.h>

namespace WebView {
struct NativeHelperProcess {
    Core::Process process;
    NonnullOwnPtr<IPC::Transport> transport;
    ProcessOutputCapture output_capture;
    JsonObject startup_information;
};
WEBVIEW_API ErrorOr<NativeHelperProcess> launch_native_helper(ProcessType, Core::ProcessSpawnOptions const&, bool capture_output);
}
