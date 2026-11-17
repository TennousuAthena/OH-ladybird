// SPDX-License-Identifier: BSD-2-Clause
#pragma once

namespace Ladybird::OHOS {
// A Compositor EOF is recoverable. Keep the existing IPC failure API and lost
// notification; an empty response lets Canvas/WebGL use their existing loss
// paths instead of aborting WebContent while waiting for a GPU reply.
template<typename Request, typename Connection, typename Notify, typename... Args>
auto compositor_sync(Connection& connection, Notify&& notify, Args&&... args)
{
    auto response = connection.template send_sync_but_allow_failure<Request>(forward<Args>(args)...);
    if (!response) notify();
    return response;
}
}
