// SPDX-License-Identifier: BSD-2-Clause
#include "child-protocol.h"
#include "../../platform/ohos/ChildProcessManager.h"
#include <AK/MemoryStream.h>
#include <AK/ScopeGuard.h>
#include <LibCore/EventLoop.h>
#include <LibCore/Socket.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/ShareableBitmap.h>
#include <LibIPC/Decoder.h>
#include <LibIPC/Encoder.h>
#include <LibIPC/Message.h>
#include <LibIPC/TransportSocket.h>
#include <cerrno>
#include <csignal>
#include <cstdio>
#include <fcntl.h>
#include <netinet/in.h>
#include <unistd.h>

using namespace Ladybird::OHOS;
using namespace std::chrono_literals;
static char s_details[4096] = "Not run";
static char s_metrics[8192] = "{}";
static int32_t s_liveness_pid = 0;
extern "C" int32_t ohos_child_start_liveness();
extern "C" int32_t ohos_child_liveness_pid();
extern "C" int32_t ohos_child_liveness_pid() { return s_liveness_pid; }
extern "C" int32_t ohos_child_start_liveness()
{
    int fd = open(ChildProbe::liveness_path, O_CREAT | O_TRUNC | O_WRONLY | O_CLOEXEC, 0600);
    if (fd < 0)
        return -errno;
    ScopeGuard close_file = [&] { close(fd); };
    char parameters[64];
    snprintf(parameters, sizeof(parameters), "heartbeat-v1:%u", getpid());
    NamedFd descriptor { "heartbeat", fd };
    auto started = ChildProcessManager::the().start(Helper::LivenessProbe, "LadybirdLivenessProbe",
        Isolation::Shared, parameters, std::span<NamedFd const>(&descriptor, 1));
    if (started.code != NCP_NO_ERROR)
        return -started.code;
    s_liveness_pid = started.pid;
    fprintf(stderr, "OHLadybird.ChildProbe parent-exit liveness parent=%u child=%d\n", getpid(), s_liveness_pid);
    return s_liveness_pid;
}
extern "C" unsigned int ohos_child_probe();
extern "C" char const* ohos_child_probe_details();
extern "C" char const* ohos_child_probe_metrics();
extern "C" char const* ohos_child_probe_details() { return s_details; }
extern "C" char const* ohos_child_probe_metrics() { return s_metrics; }

static void checkpoint(char const* message)
{
    snprintf(s_details, sizeof(s_details), "%s", message);
    fprintf(stderr, "OHLadybird.ChildProbe %s\n", message);
    fflush(stderr);
}

struct Result {
    u32 pid = 0;
    u32 uid = 0;
    u32 gid = 0;
    i32 file_error = -1;
    i32 network_error = -1;
    i32 exit_signal = -1;
    bool current_args = false;
    bool current_args_present = false;
    String current_parameters;
    i32 nested_creation_code = -1;
    bool pixels = false;
    bool eof = false;
    bool exit_callback = false;
};
static Result s_results[4];

static ErrorOr<unsigned> run_child(Core::EventLoop& loop, unsigned port, int index, Isolation isolation, u32 action)
{
    auto& manager = ChildProcessManager::the();
    int fds[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, fds) != 0)
        return Error::from_errno(errno);
    ArmedScopeGuard close_remote = [&] { close(fds[1]); };
    auto socket = TRY(Core::LocalSocket::adopt_fd(fds[0]));
    TRY(socket->set_blocking(false));
    auto transport = TRY(IPC::TransportSocket::from_socket(move(socket)));
    char parameters[64];
    snprintf(parameters, sizeof(parameters), "probe-v1:%u", port);
    NamedFd fd { "ipc", fds[1] };
    auto started = manager.start(Helper::Probe, "LadybirdProbe" + std::to_string(index), isolation,
        parameters, std::span<NamedFd const>(&fd, 1));
    if (started.code != NCP_NO_ERROR) {
        snprintf(s_details, sizeof(s_details), "StartNativeChildProcessWithConfigs case=%d code=%d", index, started.code);
        return 10 + index;
    }
    close(fds[1]);
    close_remote.disarm();
    ScopeGuard cleanup = [&] {
        (void)manager.terminate(started.pid);
        (void)manager.wait_for_exit(started.pid, 2s);
        (void)manager.forget_exited(started.pid);
        transport->close();
    };
    auto& result = s_results[index];
    bool hello = false;
    bool bad = false;
    for (int attempt = 0; attempt < 1200 && !hello; ++attempt) {
        (void)loop.pump(Core::EventLoop::WaitMode::PollForEvents);
        (void)transport->read_as_many_messages_as_possible_without_blocking([&](auto&& incoming) {
            hello = true;
            FixedMemoryStream stream(incoming.bytes.bytes());
            IPC::Decoder decoder(stream, incoming.attachments);
            auto type = decoder.decode<u32>();
            auto pid = decoder.decode<u32>();
            auto uid = decoder.decode<u32>();
            auto gid = decoder.decode<u32>();
            auto file_error = decoder.decode<i32>();
            auto network_error = decoder.decode<i32>();
            auto current_args = decoder.decode<bool>();
            auto current_args_present = decoder.decode<bool>();
            auto current_parameters = decoder.decode<String>();
            auto nested_creation_code = decoder.decode<i32>();
            if (type.is_error() || type.value() != ChildProbe::hello || pid.is_error() || uid.is_error()
                || gid.is_error() || file_error.is_error() || network_error.is_error() || current_args.is_error()
                || current_args_present.is_error() || current_parameters.is_error() || nested_creation_code.is_error()) {
                bad = true;
                return;
            }
            result.pid = pid.value();
            result.uid = uid.value();
            result.gid = gid.value();
            result.file_error = file_error.value();
            result.network_error = network_error.value();
            result.current_args = current_args.value();
            result.current_args_present = current_args_present.value();
            result.current_parameters = current_parameters.release_value();
            result.nested_creation_code = nested_creation_code.value();
        });
        if (!hello)
            usleep(5000);
    }
    if (!hello || bad || result.pid != static_cast<u32>(started.pid) || result.pid == static_cast<u32>(getpid()))
        return 20 + index;
    if (!result.current_args) {
        fprintf(stderr, "OHLadybird.ChildProbe currentArgs pid=%u present=%d entry=%.*s\n", result.pid,
            result.current_args_present, static_cast<int>(result.current_parameters.bytes().size()), result.current_parameters.bytes().data());
    }
    if (result.nested_creation_code != NCP_ERR_ALREADY_IN_CHILD)
        return 90 + index;
    bool isolated = isolation == Isolation::IndependentUid;
    if ((!isolated && (result.uid != static_cast<u32>(getuid()) || result.file_error != 0 || result.network_error != 0))
        || (isolated && (result.uid == static_cast<u32>(getuid()) || result.file_error == 0
            || (result.network_error != EACCES && result.network_error != EPERM))))
        return 30 + index;
    auto bitmap = TRY(Gfx::Bitmap::create_shareable(Gfx::BitmapFormat::BGRA8888,
        Gfx::AlphaType::Premultiplied, { 64, 48 }));
    for (int y = 0; y < 48; ++y)
        for (int x = 0; x < 64; ++x)
            bitmap->set_pixel(x, y, Gfx::Color::Red);
    IPC::MessageBuffer pixels;
    IPC::Encoder encoder(pixels);
    TRY(encoder.encode(ChildProbe::pixels));
    TRY(encoder.encode("跨进程中文"_string));
    TRY(encoder.encode(bitmap->to_shareable_bitmap()));
    TRY(pixels.transfer_message(*transport));
    bool replied = false;
    for (int attempt = 0; attempt < 1200 && !replied; ++attempt) {
        (void)loop.pump(Core::EventLoop::WaitMode::PollForEvents);
        (void)transport->read_as_many_messages_as_possible_without_blocking([&](auto&& incoming) {
            replied = true;
            FixedMemoryStream stream(incoming.bytes.bytes());
            IPC::Decoder decoder(stream, incoming.attachments);
            auto type = decoder.decode<u32>();
            auto text = decoder.decode<String>();
            auto output = decoder.decode<Gfx::ShareableBitmap>();
            result.pixels = !type.is_error() && type.value() == ChildProbe::reply
                && !text.is_error() && text.value() == "子进程绘图"_string && !output.is_error()
                && output.value().is_valid() && output.value().bitmap()->size() == Gfx::IntSize { 16, 16 }
                && output.value().bitmap()->get_pixel(8, 8) == Gfx::Color::Blue
                && bitmap->get_pixel(1, 1) == Gfx::Color::Green;
        });
        if (!replied)
            usleep(5000);
    }
    if (!result.pixels)
        return 40 + index;
    if (action == 0) {
        auto code = manager.terminate(started.pid);
        if (code != NCP_NO_ERROR)
            return 50 + index;
    } else {
        IPC::MessageBuffer command;
        IPC::Encoder command_encoder(command);
        TRY(command_encoder.encode(action));
        TRY(command.transfer_message(*transport));
    }
    auto exit = manager.wait_for_exit(started.pid, 8s);
    result.exit_callback = exit.has_value();
    if (exit)
        result.exit_signal = exit->signal;
    for (int attempt = 0; attempt < 400 && !result.eof; ++attempt) {
        (void)loop.pump(Core::EventLoop::WaitMode::PollForEvents);
        result.eof = transport->read_as_many_messages_as_possible_without_blocking([](auto&&) { })
            == IPC::TransportSocket::ShouldShutdown::Yes;
        if (!result.eof)
            usleep(5000);
    }
    if (!result.exit_callback || !result.eof)
        return 60 + index;
    if ((action == ChildProbe::finish && result.exit_signal != 0)
        || (action == ChildProbe::crash && result.exit_signal != SIGABRT)
        || (action == 0 && result.exit_signal != SIGKILL))
        return 70 + index;
    if (!manager.forget_exited(started.pid) || manager.terminate(started.pid) != NCP_ERR_INVALID_PID)
        return 80 + index;
    return 0;
}

static ErrorOr<unsigned> run_checks()
{
    auto& manager = ChildProcessManager::the();
    checkpoint("Initialize API26 NCP capability and API20 exit callback");
    auto initialized = manager.initialize();
    if (initialized != NCP_NO_ERROR) {
        snprintf(s_details, sizeof(s_details), "NCP capability/register code=%d", initialized);
        return 1;
    }
    if (manager.start(Helper::Probe, "invalid:name", Isolation::Shared, "", {}).code != NCP_ERR_INVALID_PARAM
        || manager.terminate(getpid()) != NCP_ERR_INVALID_PID)
        return 2;
    int marker = open(ChildProbe::marker_path, O_CREAT | O_TRUNC | O_WRONLY | O_CLOEXEC, 0600);
    if (marker < 0)
        return Error::from_errno(errno);
    ScopeGuard remove_marker = [&] { close(marker); unlink(ChildProbe::marker_path); };
    constexpr char content[] = "OH-Ladybird own sandbox probe";
    if (write(marker, content, sizeof(content) - 1) != sizeof(content) - 1)
        return 3;
    checkpoint("Create controlled loopback listener in the parent application");
    int listener = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (listener < 0)
        return Error::from_errno(errno);
    ScopeGuard close_listener = [&] { close(listener); };
    sockaddr_in address {};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(listener, reinterpret_cast<sockaddr*>(&address), sizeof(address)) != 0 || listen(listener, 8) != 0)
        return Error::from_errno(errno);
    socklen_t size = sizeof(address);
    if (getsockname(listener, reinterpret_cast<sockaddr*>(&address), &size) != 0)
        return Error::from_errno(errno);
    unsigned port = ntohs(address.sin_port);
    Core::EventLoop loop;
    checkpoint("NORMAL child: UID, own private file, controlled loopback, framed IPC and bidirectional shared bitmap");
    auto result = TRY(run_child(loop, port, 0, Isolation::Shared, ChildProbe::finish));
    if (result)
        return result;
    checkpoint("ISOLATED independent UID: denied file/network, shared bitmap IPC and API22 kill");
    result = TRY(run_child(loop, port, 1, Isolation::IndependentUid, 0));
    if (result)
        return result;
    checkpoint("ISOLATED child: intentional SIGABRT and API20 exit notification");
    result = TRY(run_child(loop, port, 2, Isolation::IndependentUid, ChildProbe::crash));
    if (result)
        return result;
    checkpoint("ISOLATED child restart: fresh PID, IPC, pixels and normal entry return");
    result = TRY(run_child(loop, port, 3, Isolation::IndependentUid, ChildProbe::finish));
    if (result)
        return result;
    if (manager.running_count() != 0 || s_results[2].pid == s_results[3].pid)
        return 4;
    checkpoint("PASS: 4 distinct native children; isolation/UID/file/network, real IPC/Skia shared bitmap, return/kill/crash/restart and EOF");
    return 0;
}

extern "C" unsigned int ohos_child_probe()
{
    auto result = run_checks();
    unsigned code = result.is_error() ? 99 : result.value();
    if (result.is_error()) {
        if (result.error().is_errno())
            snprintf(s_details, sizeof(s_details), "Native child probe errno=%d", result.error().code());
        else {
            auto message = result.error().string_literal();
            snprintf(s_details, sizeof(s_details), "Native child probe error: %.*s", static_cast<int>(message.length()), message.characters_without_null_termination());
        }
    } else if (code != 0) {
        auto length = strlen(s_details);
        snprintf(s_details + length, sizeof(s_details) - length, "; failure=%u", code);
    }
    size_t offset = snprintf(s_metrics, sizeof(s_metrics), "{\"parentPid\":%u,\"parentUid\":%u,\"children\":[", getpid(), getuid());
    for (size_t i = 0; i < 4; ++i) {
        auto const& r = s_results[i];
        offset += snprintf(s_metrics + offset, sizeof(s_metrics) - offset,
            "%s{\"case\":%zu,\"pid\":%u,\"uid\":%u,\"gid\":%u,\"fileErrno\":%d,\"networkErrno\":%d,\"exitSignal\":%d,\"currentArgs\":%s,\"nestedCreationCode\":%d,\"pixels\":%s,\"eof\":%s,\"exitCallback\":%s}",
            i ? "," : "", i, r.pid, r.uid, r.gid, r.file_error, r.network_error, r.exit_signal,
            r.current_args ? "true" : "false", r.nested_creation_code, r.pixels ? "true" : "false", r.eof ? "true" : "false", r.exit_callback ? "true" : "false");
    }
    snprintf(s_metrics + offset, sizeof(s_metrics) - offset, "]}");
    fprintf(stderr, "OHLadybird.ChildProbe %s %s\n", s_details, s_metrics);
    fflush(stderr);
    return code;
}
