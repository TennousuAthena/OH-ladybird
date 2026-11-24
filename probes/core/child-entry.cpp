// SPDX-License-Identifier: BSD-2-Clause
#include "child-protocol.h"
#include <AK/MemoryStream.h>
#include <AK/ScopeGuard.h>
#include <AbilityKit/native_child_process.h>
#include <LibCore/EventLoop.h>
#include <LibCore/Socket.h>
#include <LibGfx/Bitmap.h>
#include <core/SkCanvas.h>
#include <core/SkSurface.h>
#include <LibGfx/ShareableBitmap.h>
#include <LibIPC/Decoder.h>
#include <LibIPC/Encoder.h>
#include <LibIPC/Message.h>
#include <LibIPC/TransportSocket.h>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <unistd.h>

extern "C" __attribute__((visibility("default"))) void LadybirdNestedProbeMain(NativeChildProcess_Args);
extern "C" void LadybirdNestedProbeMain(NativeChildProcess_Args) { }

extern "C" __attribute__((visibility("default"))) void LadybirdLivenessMain(NativeChildProcess_Args);
extern "C" void LadybirdLivenessMain(NativeChildProcess_Args args)
{
    unsigned parent_pid = 0;
    char extra = 0;
    if (!args.entryParams || sscanf(args.entryParams, "heartbeat-v1:%u%c", &parent_pid, &extra) != 1 || !parent_pid)
        return;
    int fd = -1;
    for (auto* node = args.fdList.head; node; node = node->next) {
        if (node->fdName && strcmp(node->fdName, "heartbeat") == 0 && fd < 0)
            fd = node->fd;
        else if (node->fd >= 0)
            close(node->fd);
    }
    if (fd < 0)
        return;
    // No parent-PID polling, pipe-EOF exit or self-termination here: the
    // platform must end this helper when its parent process exits. The
    // 120-second ceiling only bounds a failed diagnostic run.
    for (unsigned beat = 0; beat < 480; ++beat) {
        char record[256];
        int length = snprintf(record, sizeof(record),
            "{\"parentPid\":%u,\"childPid\":%u,\"uid\":%u,\"beat\":%u}\n",
            parent_pid, getpid(), getuid(), beat);
        if (pwrite(fd, record, length, 0) != length || ftruncate(fd, length) != 0)
            break;
        usleep(250000);
    }
    close(fd);
}

static int nested_creation_result()
{
    auto* configs = OH_Ability_CreateChildProcessConfigs();
    if (!configs)
        return NCP_ERR_INTERNAL;
    ScopeGuard destroy = [&] { OH_Ability_DestroyChildProcessConfigs(configs); };
    auto code = OH_Ability_ChildProcessConfigs_SetProcessName(configs, "LadybirdNestedProbe");
    if (code != NCP_NO_ERROR)
        return code;
    char parameters[] = "no-recursion";
    NativeChildProcess_Args args { parameters, { nullptr } };
    int32_t pid = -1;
    code = OH_Ability_StartNativeChildProcessWithConfigs(
        "libohos_child_probe.so:LadybirdNestedProbeMain", args, configs, &pid);
    // The no-op entry returns immediately even if a platform unexpectedly
    // permits this call, so this diagnostic can never recursively spawn.
    if (code == NCP_NO_ERROR && pid > 0)
        (void)OH_Ability_KillChildProcess(pid);
    return code;
}

static int connect_to_parent(unsigned port)
{
    int fd = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (fd < 0)
        return errno;
    ScopeGuard close_socket = [&] { close(fd); };
    sockaddr_in address {};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    address.sin_port = htons(static_cast<uint16_t>(port));
    if (connect(fd, reinterpret_cast<sockaddr*>(&address), sizeof(address)) == 0)
        return 0;
    if (errno != EINPROGRESS)
        return errno;
    pollfd pending { fd, POLLOUT, 0 };
    if (poll(&pending, 1, 1000) != 1)
        return ETIMEDOUT;
    int error = 0;
    socklen_t size = sizeof(error);
    return getsockopt(fd, SOL_SOCKET, SO_ERROR, &error, &size) == 0 ? error : errno;
}

static ErrorOr<void> child_main(NativeChildProcess_Args args)
{
    unsigned port = 0;
    char extra = 0;
    if (!args.entryParams || sscanf(args.entryParams, "probe-v1:%u%c", &port, &extra) != 1 || port == 0 || port > 65535)
        return Error::from_string_literal("Invalid probe parameters");
    int ipc_fd = -1;
    size_t count = 0;
    for (auto* node = args.fdList.head; node && count++ < 16; node = node->next) {
        if (node->fdName && strcmp(node->fdName, "ipc") == 0 && ipc_fd < 0)
            ipc_fd = node->fd;
        else if (node->fd >= 0)
            close(node->fd);
    }
    if (ipc_fd < 0)
        return Error::from_string_literal("Missing child IPC FD");
    Core::EventLoop loop;
    auto socket = TRY(Core::LocalSocket::adopt_fd(ipc_fd));
    TRY(socket->set_blocking(false));
    auto transport = TRY(IPC::TransportSocket::from_socket(move(socket)));
    auto* current = OH_Ability_GetCurrentChildProcessArgs();
    bool current_args_match = current && current->entryParams && strcmp(current->entryParams, args.entryParams) == 0;
    auto file = open(ChildProbe::marker_path, O_RDONLY | O_CLOEXEC);
    int file_error = file < 0 ? errno : 0;
    if (file >= 0)
        close(file);
    int network_error = connect_to_parent(port);
    IPC::MessageBuffer greeting;
    IPC::Encoder encoder(greeting);
    TRY(encoder.encode(ChildProbe::hello));
    TRY(encoder.encode(static_cast<u32>(getpid())));
    TRY(encoder.encode(static_cast<u32>(getuid())));
    TRY(encoder.encode(static_cast<u32>(getgid())));
    TRY(encoder.encode(static_cast<i32>(file_error)));
    TRY(encoder.encode(static_cast<i32>(network_error)));
    TRY(encoder.encode(current_args_match));
    TRY(encoder.encode(current != nullptr));
    auto current_parameters = TRY(String::from_utf8(current && current->entryParams
        ? StringView(current->entryParams, strlen(current->entryParams)) : "<null>"sv));
    TRY(encoder.encode(current_parameters));
    TRY(encoder.encode(static_cast<i32>(nested_creation_result())));
    TRY(greeting.transfer_message(*transport));
    bool done = false;
    bool failed = false;
    // The helper remains in its actual Core event loop until an explicit
    // shutdown, peer closure, or a bounded diagnostic timeout.
    for (int attempt = 0; attempt < 6000 && !done; ++attempt) {
        (void)loop.pump(Core::EventLoop::WaitMode::PollForEvents);
        auto shutdown = transport->read_as_many_messages_as_possible_without_blocking([&](auto&& incoming) {
            FixedMemoryStream stream(incoming.bytes.bytes());
            IPC::Decoder decoder(stream, incoming.attachments);
            auto command = decoder.decode<u32>();
            if (command.is_error()) {
                failed = done = true;
                return;
            }
            if (command.value() == ChildProbe::finish) {
                done = true;
                return;
            }
            if (command.value() == ChildProbe::crash) {
                // Intentional fault in this diagnostic child only, to verify
                // the parent's SDK exit callback and subsequent restart.
                raise(SIGABRT);
                failed = done = true;
                return;
            }
            auto text = decoder.decode<String>();
            auto bitmap = decoder.decode<Gfx::ShareableBitmap>();
            if (command.value() != ChildProbe::pixels || text.is_error() || text.value() != "跨进程中文"_string
                || bitmap.is_error() || !bitmap.value().is_valid()
                || bitmap.value().bitmap()->size() != Gfx::IntSize { 64, 48 }
                || bitmap.value().bitmap()->get_pixel(8, 8) != Gfx::Color::Red) {
                failed = done = true;
                return;
            }
            bitmap.value().bitmap()->set_pixel(1, 1, Gfx::Color::Green);
            auto output = Gfx::Bitmap::create_shareable(Gfx::BitmapFormat::BGRA8888,
                Gfx::AlphaType::Premultiplied, { 16, 16 });
            if (output.is_error()) {
                failed = done = true;
                return;
            }
            auto info = SkImageInfo::Make(16, 16, kBGRA_8888_SkColorType, kPremul_SkAlphaType);
            auto surface = SkSurfaces::WrapPixels(info, output.value()->scanline_u8(0), output.value()->pitch());
            if (!surface) {
                failed = done = true;
                return;
            }
            surface->getCanvas()->clear(SK_ColorBLUE);
            IPC::MessageBuffer response;
            IPC::Encoder reply(response);
            if (reply.encode(ChildProbe::reply).is_error() || reply.encode("子进程绘图"_string).is_error()
                || reply.encode(output.value()->to_shareable_bitmap()).is_error()
                || response.transfer_message(*transport).is_error()) {
                failed = done = true;
            }
        });
        if (shutdown == IPC::TransportSocket::ShouldShutdown::Yes)
            done = true;
        if (!done)
            usleep(5000);
    }
    transport->close();
    if (failed || !done)
        return Error::from_string_literal("Child protocol failed or timed out");
    return {};
}

extern "C" __attribute__((visibility("default"))) void LadybirdProbeMain(NativeChildProcess_Args args);
extern "C" void LadybirdProbeMain(NativeChildProcess_Args args)
{
    auto result = child_main(args);
    if (result.is_error()) {
        if (result.error().is_errno())
            fprintf(stderr, "OHLadybird.ChildProbe errno=%d\n", result.error().code());
        else {
            auto message = result.error().string_literal();
            fprintf(stderr, "OHLadybird.ChildProbe: %.*s\n", static_cast<int>(message.length()), message.characters_without_null_termination());
        }
    }
}
