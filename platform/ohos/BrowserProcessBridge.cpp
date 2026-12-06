// SPDX-License-Identifier: BSD-2-Clause
#include "BrowserProcessBridge.h"
#include "ChildProcessManager.h"
#include "NativeServiceStartup.h"
#include "NativeServiceRuntime.h"
#include "ServicePolicy.h"
#include "OhosFrameTimeline.h"
#include <AK/JsonArray.h>
#include <AK/Hex.h>
#include <AK/Random.h>
#include <AK/JsonObject.h>
#include <AK/ScopeGuard.h>
#include <LibCore/Socket.h>
#include <LibCore/System.h>
#include <LibWebView/ProcessManager.h>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <poll.h>
#include <fcntl.h>
#include <unistd.h>
#ifdef OH_LADYBIRD_SERVICE_HILOG
#    include <hilog/log.h>
#    include <pthread.h>
#endif

namespace WebView {
#ifdef OH_LADYBIRD_SERVICE_HILOG
struct ServiceLogReader {
    FILE* stream;
    pid_t pid;
    ByteString role;
};

static void* forward_service_log(void* context)
{
    auto* reader = static_cast<ServiceLogReader*>(context);
    char line[1024];
    while (fgets(line, sizeof(line), reader->stream)) {
        line[strcspn(line, "\n")] = '\0';
        OH_LOG_Print(LOG_APP, LOG_INFO, 0, "LBService", "role=%{public}s childPid=%{public}d %{public}s", reader->role.characters(), reader->pid, line);
    }
    fclose(reader->stream);
    delete reader;
    return nullptr;
}
#endif

static ErrorOr<JsonObject> await_startup(int fd, StringView role, pid_t pid, bool independent_uid)
{
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(15);
    auto read_exact = [&](void* destination, size_t size) -> ErrorOr<void> {
        auto* bytes = static_cast<u8*>(destination);
        while (size) {
            auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now()).count();
            if (remaining <= 0)
                return Error::from_string_literal("Native service startup timed out");
            pollfd pending { fd, POLLIN, 0 };
            auto ready = poll(&pending, 1, static_cast<int>(remaining));
            if (ready < 0 && errno == EINTR)
                continue;
            if (ready < 0)
                return Error::from_errno(errno);
            if (ready == 0)
                return Error::from_string_literal("Native service startup timed out");
            auto count = read(fd, bytes, size);
            if (count < 0 && (errno == EINTR || errno == EAGAIN))
                continue;
            if (count < 0)
                return Error::from_errno(errno);
            if (count == 0)
                return Error::from_string_literal("Native service closed its startup channel");
            bytes += count;
            size -= static_cast<size_t>(count);
        }
        return {};
    };
    for (unsigned message = 0; message < 2; ++message) {
        LadybirdStartupHeader header {};
        TRY(read_exact(&header, sizeof(header)));
        if (header.magic != LADYBIRD_STARTUP_MAGIC || header.detail_size > LADYBIRD_STARTUP_MAX_DETAIL)
            return Error::from_string_literal("Invalid native service startup frame");
        auto detail = TRY(ByteBuffer::create_uninitialized(header.detail_size));
        TRY(read_exact(detail.data(), detail.size()));
        StringView text { detail.bytes() };
        if (header.stage == LADYBIRD_STARTUP_FAILED) {
            fprintf(stderr, "OHLadybird.NativeStartup %.*s failed: %.*s\n", static_cast<int>(role.length()), role.characters_without_null_termination(),
                static_cast<int>(text.length()), text.characters_without_null_termination());
            return Error::from_string_literal("Native service startup failed");
        }
        if (message == 0) {
            if (header.stage != LADYBIRD_STARTUP_ENTERED || text != role)
                return Error::from_string_literal("Native service bootstrap role mismatch");
            fprintf(stderr, "OHLadybird.NativeStartup %.*s bootstrap entered\n", static_cast<int>(role.length()), role.characters_without_null_termination());
            continue;
        }
        if (header.stage != LADYBIRD_STARTUP_READY)
            return Error::from_string_literal("Native service did not confirm readiness");
        auto record = TRY(JsonValue::from_string(text));
        if (!record.is_object())
            return Error::from_string_literal("Invalid native service startup information");
        auto object = record.as_object();
        auto recorded_role = object.get_string("role"sv);
        auto uid = object.get_integer<u32>("uid"sv);
        if (!recorded_role.has_value() || recorded_role->bytes_as_string_view() != role
            || object.get_integer<pid_t>("pid"sv) != pid || !uid.has_value()
            || (uid.value() != static_cast<u32>(getuid())) != independent_uid
            || object.get_integer<pid_t>("parentPid"sv) != getpid()
            || object.get_integer<u32>("parentUid"sv) != static_cast<u32>(getuid())
            || object.get_bool("experimentalWebGL"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdExperimentalWebGLEnabled())
            || object.get_bool("batchedWebGLReadback"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdBatchedWebGLReadbackEnabled())
            || object.get_bool("pageGpuPainting"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdPageGpuPaintingActive())
            || object.get_bool("nativeCompositorIpc"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdCompositorIpcEnabled())
            || object.get_bool("nativeCompositorIpcOwnerVerified"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdCompositorIpcEnabled())
            || object.get_bool("gpuImageSharing"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdGpuImageSharingActive())
            || object.get_bool("paintingMetrics"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdPaintingMetricsEnabled())
            || object.get_bool("frameTimeline"sv).value_or(false)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdFrameTimelineEnabled())
            || object.get_integer<u64>("frameTimelineWarmupEndNs"sv).value_or(0)
                != (role == "Compositor"sv ? Ladybird::OHOS::LadybirdFrameTimelineWarmupEnd() : 0)
            || object.get_integer<unsigned>("pageGpuFault"sv).value_or(0)
                != (role == "Compositor"sv && Ladybird::OHOS::LadybirdPageGpuPaintingActive() ? Ladybird::OHOS::LadybirdPageGpuFault() : 0)
            || object.get_bool("startupTokenVerified"sv) != true || object.get_bool("isolationVerified"sv) != true)
            return Error::from_string_literal("Native service startup identity mismatch");
        return object;
    }
    return Error::from_string_literal("Native service startup did not complete");
}

ErrorOr<NativeHelperProcess> launch_native_helper(ProcessType type, Core::ProcessSpawnOptions const& options, bool capture_output)
{
    using Ladybird::OHOS::Helper;
    using Ladybird::OHOS::Isolation;
    auto role = process_name_from_type(type);
    if (options.name != role || options.search_for_executable_in_path || !options.file_actions.is_empty()
        || options.environment.has_value())
        return Error::from_string_literal("OHOS helper launch does not accept executable overrides or undeclared file actions");
    Helper helper;
    switch (type) {
    case ProcessType::WebContent: helper = Helper::WebContent; break;
    case ProcessType::RequestServer: helper = Helper::RequestServer; break;
    case ProcessType::ImageDecoder: helper = Helper::ImageDecoder; break;
    case ProcessType::MediaServer: helper = Helper::MediaServer; break;
    case ProcessType::AudioServer: helper = Helper::AudioServer; break;
    case ProcessType::VideoDecoderServer: helper = Helper::VideoDecoderServer; break;
    case ProcessType::Compositor: helper = Helper::Compositor; break;
    default: return Error::from_string_literal("This role is not an OHOS native browser helper");
    }
    // Paths are fixed role identifiers on OHOS. No user-supplied path is ever
    // resolved by dlopen or executed by posix_spawn.
    if (options.executable != role)
        return Error::from_string_literal("OHOS helper executable must match its packaged role");
    if (options.arguments.size() > 128)
        return Error::from_string_literal("Too many native helper arguments");
    static bool gpu_compositor_started = false;
    if (type == ProcessType::Compositor && gpu_compositor_started
        && Ladybird::OHOS::LadybirdPageGpuPaintingActive()) {
        // This launch can race the old helper's diagnostic/EOF callbacks. Make
        // the decision here, before both identity selection and token validation.
        Ladybird::OHOS::LadybirdDisablePageGpuPainting();
        dbgln("OHLadybird.PageGpu fallback=cpu reason=Compositor-restart savedSettingUnchanged=true");
    }
    JsonArray arguments;
    if (type == ProcessType::MediaServer) {
        auto* enabled = getenv("OH_LADYBIRD_HARDWARE_VIDEO_DECODE");
        if (enabled && std::strcmp(enabled, "1") == 0)
            TRY(arguments.append("--ohcodec"sv));
    }
    for (auto const& argument : options.arguments) {
        if (argument.length() > 16 * 1024 || argument.contains('\0') || argument == "--disable-sandbox"sv
            || argument.starts_with("--disable-sandbox="sv))
            return Error::from_string_literal("Invalid or forbidden OHOS helper argument");
        TRY(arguments.append(TRY(String::from_byte_string(argument))));
    }
    JsonObject envelope;
    Array<u8, 32> startup_token;
    fill_with_random(startup_token.span());
    envelope.set("version"sv, 1u);
    envelope.set("role"sv, role);
    envelope.set("ownerPid"sv, static_cast<u32>(getpid()));
    envelope.set("ownerUid"sv, static_cast<u32>(getuid()));
    if (type == ProcessType::WebContent) {
        auto* requested = getenv("OH_LADYBIRD_JS_JIT_REQUESTED");
        envelope.set("jsJitRequested"sv, requested && std::strcmp(requested, "1") == 0);
        auto* gc_threads = getenv("OH_LADYBIRD_WEB_GC_TWO_THREADS");
        envelope.set("webGcTwoThreads"sv, gc_threads && std::strcmp(gc_threads, "1") == 0);
        if (auto* time_zone = getenv("OH_LADYBIRD_TIME_ZONE"))
            envelope.set("timeZone"sv, TRY(String::from_utf8(StringView { time_zone, std::strlen(time_zone) })));
    }
    envelope.set("experimentalWebGL"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdExperimentalWebGLEnabled());
    envelope.set("batchedWebGLReadback"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdBatchedWebGLReadbackEnabled());
    envelope.set("pageGpuPainting"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdPageGpuPaintingActive());
    envelope.set("nativeCompositorIpc"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdCompositorIpcEnabled());
    envelope.set("gpuImageSharing"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdGpuImageSharingActive());
    envelope.set("paintingMetrics"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdPaintingMetricsEnabled());
    envelope.set("frameTimeline"sv, type == ProcessType::Compositor
        && Ladybird::OHOS::LadybirdFrameTimelineEnabled());
    envelope.set("frameTimelineWarmupEndNs"sv, type == ProcessType::Compositor
        ? Ladybird::OHOS::LadybirdFrameTimelineWarmupEnd() : 0);
    envelope.set("pageGpuFault"sv, type == ProcessType::Compositor && Ladybird::OHOS::LadybirdPageGpuPaintingActive()
        ? Ladybird::OHOS::LadybirdPageGpuFault() : 0);
    envelope.set("arguments"sv, move(arguments));
    envelope.set("startupToken"sv, TRY(String::from_byte_string(encode_hex(startup_token.span()))));
    auto encoded = envelope.serialized().to_byte_string();

    auto& manager = Ladybird::OHOS::ChildProcessManager::the();
    if (auto code = manager.initialize(); code != NCP_NO_ERROR) {
        warnln("Native Child Process initialization failed: {}", code);
        return Error::from_string_literal("Native Child Process initialization failed");
    }

    // Every descriptor created here has one owner. The native manager passes
    // duplicated handles synchronously; the child receives platform-assigned
    // descriptor numbers and constructs SOCKET_TAKEOVER from those numbers.
    std::array<int, 8> descriptors { -1, -1, -1, -1, -1, -1, -1, -1 };
    ScopeGuard close_descriptors = [&] {
        for (auto fd : descriptors) {
            if (fd >= 0)
                close(fd);
        }
    };
    int sockets[2] { -1, -1 };
    TRY(Core::System::socketpair(AF_LOCAL, SOCK_STREAM | SOCK_CLOEXEC, 0, sockets));
    descriptors[0] = sockets[0];
    descriptors[1] = sockets[1];
    for (auto fd : sockets) {
        int type = 0;
        socklen_t size = sizeof(type);
        if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &size) != 0)
            return Error::from_syscall("getsockopt(UI socket type)"sv, errno);
        if (size != sizeof(type) || type != SOCK_STREAM)
            return Error::from_string_literal("UI native helper socket must be a stream");
    }
    size_t token_sent = 0;
    while (token_sent < startup_token.size()) {
        auto count = send(descriptors[0], startup_token.data() + token_sent, startup_token.size() - token_sent, MSG_NOSIGNAL | MSG_DONTWAIT);
        if (count < 0 && errno == EINTR)
            continue;
        if (count <= 0)
            return Error::from_syscall("send(native launch token)"sv, count == 0 ? EIO : errno);
        token_sent += static_cast<size_t>(count);
    }
    Vector<Ladybird::OHOS::NamedFd> passed;
    passed.append({ "ipc", descriptors[1] });
    int startup[2] { -1, -1 };
    TRY(Core::System::socketpair(AF_LOCAL, SOCK_STREAM | SOCK_CLOEXEC, 0, startup));
    descriptors[6] = startup[0];
    descriptors[7] = startup[1];
    passed.append({ "startup", descriptors[7] });
    if (capture_output) {
        auto stdout_pipe = TRY(Core::System::pipe2(O_CLOEXEC));
        descriptors[2] = stdout_pipe[0];
        descriptors[3] = stdout_pipe[1];
        passed.append({ "stdout", descriptors[3] });
        auto stderr_pipe = TRY(Core::System::pipe2(O_CLOEXEC));
        descriptors[4] = stderr_pipe[0];
        descriptors[5] = stderr_pipe[1];
        passed.append({ "stderr", descriptors[5] });
#ifdef OH_LADYBIRD_SERVICE_HILOG
    } else {
        int log_socket[2];
        TRY(Core::System::socketpair(AF_LOCAL, SOCK_STREAM | SOCK_CLOEXEC, 0, log_socket));
        descriptors[4] = log_socket[0];
        descriptors[5] = log_socket[1];
        passed.append({ "stderr", descriptors[5] });
#endif
    }
    // NB: An isolated AudioServer can't reach the system's audio policy service, so it couldn't play anything.
    auto isolation = type == ProcessType::RequestServer || type == ProcessType::MediaServer || type == ProcessType::AudioServer
        ? Isolation::Shared : Isolation::IndependentUid;
    if (type == ProcessType::Compositor && !Ladybird::OHOS::compositor_has_independent_uid())
        isolation = Isolation::Shared;
    auto started = manager.start(helper, role.to_byte_string().characters(), isolation,
        std::string(encoded.characters(), encoded.length()), { passed.data(), passed.size() });
    if (started.code != NCP_NO_ERROR) {
        warnln("Native {} launch failed: {}", role, started.code);
        return Error::from_string_literal("Native browser helper launch failed");
    }
    ArmedScopeGuard stop_on_failure = [&] {
        (void)manager.terminate(started.pid);
        if (manager.wait_for_exit(started.pid, std::chrono::seconds(2)).has_value())
            (void)manager.forget_exited(started.pid);
    };
#ifdef OH_LADYBIRD_SERVICE_HILOG
    if (!capture_output) {
        auto* stream = fdopen(descriptors[4], "r");
        if (!stream)
            return Error::from_syscall("fdopen(service stderr)"sv, errno);
        descriptors[4] = -1;
        auto* reader = new ServiceLogReader { stream, started.pid, role.to_byte_string() };
        pthread_t thread;
        auto error = pthread_create(&thread, nullptr, forward_service_log, reader);
        if (error) {
            fclose(stream);
            delete reader;
            return Error::from_syscall("pthread_create(service stderr)"sv, error);
        }
        pthread_detach(thread);
    }
#endif
    close(descriptors[7]);
    descriptors[7] = -1;
    TRY(Core::System::fcntl(descriptors[6], F_SETFL, O_NONBLOCK));
    auto startup_information = await_startup(descriptors[6], role, started.pid, isolation == Isolation::IndependentUid);
    if (startup_information.is_error()) {
        warnln("Native {} startup failed: {}", role, startup_information.error());
        return startup_information.release_error();
    }
    startup_information.value().set("uiSocketTypeVerified"sv, true);
    auto ready_record = startup_information.value().serialized().to_byte_string();
    if (type == ProcessType::WebContent)
        Ladybird::OHOS::LadybirdReportWebContentReady(ready_record.characters());
    fprintf(stderr, "OHLadybird.NativeReady %s\n", ready_record.characters());
    if (type == ProcessType::Compositor)
        Ladybird::OHOS::LadybirdFrameTimelineNewCompositor(started.pid);
    auto process = TRY(Core::Process::adopt_native_child(started.pid));
    auto socket = TRY(Core::LocalSocket::adopt_fd(descriptors[0]));
    descriptors[0] = -1;
    TRY(socket->set_blocking(true));
    auto transport = make<IPC::Transport>(move(socket));
    ProcessOutputCapture output;
    if (capture_output) {
        output.stdout_file = TRY(Core::File::adopt_fd(descriptors[2], Core::File::OpenMode::Read));
        descriptors[2] = -1;
        output.stderr_file = TRY(Core::File::adopt_fd(descriptors[4], Core::File::OpenMode::Read));
        descriptors[4] = -1;
    }
    TRY(observe_native_service_runtime(descriptors[6], started.pid, role));
    descriptors[6] = -1;
    stop_on_failure.disarm();
    if (type == ProcessType::Compositor && Ladybird::OHOS::LadybirdPageGpuPaintingActive()) gpu_compositor_started = true;
    return NativeHelperProcess { move(process), move(transport), move(output), startup_information.release_value() };
}
}
