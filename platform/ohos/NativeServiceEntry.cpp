// SPDX-License-Identifier: BSD-2-Clause
#include "ServiceContext.h"
#ifdef OHOS_SANDBOX_RENDERER
extern "C" char const* LadybirdConfigureJsJit(bool requested, int* error);
#endif
#include "ServicePolicy.h"
#include "NativeCompositorIpc.h"
#include "OhosFrameTimeline.h"
#include "NativeServiceStartup.h"
#ifdef OHOS_RESOURCE_PROBE
#    include "ResourceCatalog.h"
#endif
#include <AK/ByteString.h>
#include <AK/AssertionFailure.h>
#include <AK/Hex.h>
#include <AK/JsonArray.h>
#include <AK/JsonObject.h>
#include <AK/JsonValue.h>
#include <AK/ScopeGuard.h>
#include <AK/StringBuilder.h>
#include <AK/Vector.h>
#include <AbilityKit/native_child_process.h>
#include <LibCore/System.h>
#include <LibCore/SystemServerTakeover.h>
#include <LibMain/Main.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <chrono>
#include <fcntl.h>
#include <dlfcn.h>
#include <execinfo.h>
#include <poll.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

#ifndef OHOS_SERVICE_ROLE
#    error "A fixed packaged service role is required"
#endif
static constexpr StringView service_role { OHOS_SERVICE_ROLE, sizeof(OHOS_SERVICE_ROLE) - 1 };
static int s_startup_fd = -1;
static int s_received_ipc_fd = -1;
static int s_preserved_ipc_fd = -1;
static bool s_assertion_reported = false;

static void report_assertion(AK::AssertionFailureKind, char const* message)
{
    if (!message || __atomic_exchange_n(&s_assertion_reported, true, __ATOMIC_ACQ_REL)) return;
    // Use the existing bounded channel; preserve the upstream assertion and
    // trap behavior. No signal handler or system crash-file access is added.
    if (!Ladybird::OHOS::LadybirdPaintingMetricsEnabled()) {
        (void)ladybird_startup_send(s_startup_fd, LADYBIRD_STARTUP_FAILED, message,
            strnlen(message, LADYBIRD_STARTUP_MAX_DETAIL));
        return;
    }
    // Explicit compositor diagnostics only: symbolize this helper's own stack
    // as library offsets, without reading system maps or OS crash files.
    char detail[LADYBIRD_STARTUP_MAX_DETAIL + 1] {};
    auto used = static_cast<size_t>(snprintf(detail, sizeof(detail), "%.*s", 768, message));
    void* frames[18] {};
    auto count = backtrace(frames, 18);
    for (int i = 0; i < count && used < sizeof(detail) - 96; ++i) {
        Dl_info info {};
        if (!dladdr(frames[i], &info) || !info.dli_fname || !info.dli_fbase) continue;
        auto* name = strrchr(info.dli_fname, '/');
        auto offset = reinterpret_cast<uintptr_t>(frames[i]) - reinterpret_cast<uintptr_t>(info.dli_fbase);
        auto added = snprintf(detail + used, sizeof(detail) - used, " | %s+0x%zx", name ? name + 1 : info.dli_fname, static_cast<size_t>(offset));
        if (added <= 0 || static_cast<size_t>(added) >= sizeof(detail) - used) break;
        used += static_cast<size_t>(added);
    }
    (void)ladybird_startup_send(s_startup_fd, LADYBIRD_STARTUP_FAILED, detail, used);
}

namespace Ladybird::OHOS {
static bool s_validated_entry = false;
static uid_t s_owner_uid = 0;

void report_graphics_diagnostic(StringView detail)
{
    static unsigned count = 0;
    if (!s_validated_entry || service_role != "Compositor"sv || count >= 64
        || detail.is_empty() || detail.length() > LADYBIRD_STARTUP_MAX_DETAIL)
        return;
    ++count;
    StringBuilder normalized;
    for (auto character : detail)
        normalized.append(character == '\n' || character == '\r' || character == '\0' ? ' ' : character);
    auto bytes = normalized.string_view();
    (void)ladybird_startup_send(s_startup_fd, LADYBIRD_RUNTIME_DIAGNOSTIC, bytes.characters_without_null_termination(), bytes.length());
}

ErrorOr<void> verify_service_sandbox(StringView expected_role, bool independent_uid)
{
    if (!s_validated_entry || expected_role != service_role)
        return Error::from_string_literal("OHOS sandbox requires a validated native service entry");
    if ((getuid() != s_owner_uid) != independent_uid || geteuid() != getuid())
        return Error::from_string_literal("OHOS native service UID does not match its isolation policy");
    return {};
}
}

// The Compositor presents every frame of every page. HarmonyOS raises the CPU for the threads that draw a foreground
// app's own frames, which do not include this process, so on its own it ran on slow cores at a low clock and missed
// frames. The thread that presents asks for the interactive QoS level instead (libqos, API 12).
static int request_interactive_thread_qos()
{
    static constexpr int qos_user_interactive = 5; // QoS_Level::QOS_USER_INTERACTIVE
    auto* library = dlopen("libqos.so", RTLD_NOW | RTLD_LOCAL);
    if (!library)
        return -1;
    auto set_thread_qos = reinterpret_cast<int (*)(int)>(dlsym(library, "OH_QoS_SetThreadQoS"));
    return set_thread_qos ? set_thread_qos(qos_user_interactive) : -2;
}

static ErrorOr<int> service_main(NativeChildProcess_Args args)
{
    int ipc_fd = -1;
    int stdout_fd = -1;
    int stderr_fd = -1;
    int startup_fd = -1;
    size_t descriptor_count = 0;
    for (auto* node = args.fdList.head; node; node = node->next) {
        if (++descriptor_count > 4 || !node->fdName || node->fd < 0)
            return Error::from_string_literal("Invalid native service descriptor list");
        auto name = StringView { node->fdName, strnlen(node->fdName, 20) };
        if (name == "ipc"sv && ipc_fd < 0)
            ipc_fd = node->fd;
        else if (name == "stdout"sv && stdout_fd < 0)
            stdout_fd = node->fd;
        else if (name == "stderr"sv && stderr_fd < 0)
            stderr_fd = node->fd;
        else if (name == "startup"sv && startup_fd < 0)
            startup_fd = node->fd;
        else
            return Error::from_string_literal("Undeclared or duplicate native service descriptor");
    }
    if (ipc_fd < 0 || startup_fd < 0 || stdout_fd == ipc_fd || stderr_fd == ipc_fd
        || startup_fd == ipc_fd || startup_fd == stdout_fd || startup_fd == stderr_fd
        || (stdout_fd >= 0 && stdout_fd == stderr_fd))
        return Error::from_string_literal("Native service descriptors must be distinct");
    // Native Child Process assigns descriptor numbers. A received handle may
    // occupy 0, 1 or 2, so preserve every handle before rebinding stdio.
    int owned_ipc = fcntl(ipc_fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
    s_received_ipc_fd = ipc_fd;
    s_preserved_ipc_fd = owned_ipc;
    if (owned_ipc < 0)
        return Error::from_syscall("fcntl(duplicate IPC)"sv, errno);
    ArmedScopeGuard close_ipc = [&] { close(owned_ipc); };
    int owned_stdout = stdout_fd >= 0 ? fcntl(stdout_fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1) : -1;
    if (stdout_fd >= 0 && owned_stdout < 0)
        return Error::from_syscall("fcntl(duplicate stdout)"sv, errno);
    ScopeGuard close_stdout = [&] { if (owned_stdout >= 0) close(owned_stdout); };
    int owned_stderr = stderr_fd >= 0 ? fcntl(stderr_fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1) : -1;
    if (stderr_fd >= 0 && owned_stderr < 0)
        return Error::from_syscall("fcntl(duplicate stderr)"sv, errno);
    ScopeGuard close_stderr = [&] { if (owned_stderr >= 0) close(owned_stderr); };
    close(ipc_fd);
    if (stdout_fd >= 0)
        close(stdout_fd);
    if (stderr_fd >= 0)
        close(stderr_fd);
    close(startup_fd);
    ipc_fd = owned_ipc;
    if (owned_stdout >= 0 && dup2(owned_stdout, STDOUT_FILENO) < 0)
        return Error::from_syscall("dup2(stdout)"sv, errno);
    if (owned_stderr >= 0 && dup2(owned_stderr, STDERR_FILENO) < 0)
        return Error::from_syscall("dup2(stderr)"sv, errno);
    fprintf(stderr, "OHLadybird.NativeService entry reached role=%s descriptors=%zu\n", OHOS_SERVICE_ROLE, descriptor_count);
    if (!args.entryParams || strnlen(args.entryParams, 150 * 1024) >= 150 * 1024)
        return Error::from_string_literal("Invalid native service launch envelope");
    auto payload = TRY(JsonValue::from_string(StringView { args.entryParams, strlen(args.entryParams) }));
    if (!payload.is_object())
        return Error::from_string_literal("Native service envelope must be an object");
    auto const& object = payload.as_object();
    auto version = object.get_integer<u32>("version"sv);
    auto role = object.get_string("role"sv);
    auto owner_pid = object.get_integer<u32>("ownerPid"sv);
    auto owner_uid = object.get_integer<u32>("ownerUid"sv);
    auto arguments = object.get_array("arguments"sv);
    auto token_text = object.get_string("startupToken"sv);
    if (version != 1u || !role.has_value() || role->bytes_as_string_view() != service_role
        || !owner_pid.has_value() || !owner_uid.has_value() || !arguments.has_value() || !token_text.has_value()
        || owner_pid.value() == 0 || arguments->size() > 128)
        return Error::from_string_literal("Native service envelope has an invalid role or argument list");

    int socket_type = 0;
    int type_query_errno = 0;
    socklen_t type_size = sizeof(socket_type);
    if (getsockopt(ipc_fd, SOL_SOCKET, SO_TYPE, &socket_type, &type_size) != 0) {
        type_query_errno = errno;
        if (type_query_errno != EACCES)
            return Error::from_syscall("getsockopt(SO_TYPE)"sv, type_query_errno);
    } else if (type_size != sizeof(socket_type) || socket_type != SOCK_STREAM)
        return Error::from_string_literal("Native service IPC requires a stream socket");
    sockaddr_storage local {};
    socklen_t local_size = sizeof(local);
    int name_query_errno = 0;
    if (getsockname(ipc_fd, reinterpret_cast<sockaddr*>(&local), &local_size) != 0) {
        name_query_errno = errno;
        if (name_query_errno != EACCES)
            return Error::from_syscall("getsockname(IPC)"sv, name_query_errno);
    } else if (local_size < sizeof(sa_family_t) || local.ss_family != AF_LOCAL)
        return Error::from_string_literal("Native service IPC requires a local socket");
    ucred peer {};
    socklen_t peer_size = sizeof(peer);
    int peer_query_errno = 0;
    if (getsockopt(ipc_fd, SOL_SOCKET, SO_PEERCRED, &peer, &peer_size) != 0) {
        peer_query_errno = errno;
        if (peer_query_errno != EACCES)
            return Error::from_syscall("getsockopt(SO_PEERCRED)"sv, peer_query_errno);
    } else if (peer_size != sizeof(peer) || peer.pid != static_cast<pid_t>(owner_pid.value())
        || peer.uid != owner_uid.value() || peer.pid == getpid())
        return Error::from_string_literal("Native service IPC peer does not match the application owner");

    // Bind this socket capability to the envelope delivered independently by
    // Native Child Process. The sandbox denies socket metadata queries, while
    // actual AF_UNIX send/recv remains available. Never invent peer credentials.
    if (token_text->byte_count() != 64)
        return Error::from_string_literal("Invalid native launch token");
    auto expected_token = TRY(decode_hex(token_text->bytes_as_string_view()));
    if (expected_token.size() != 32)
        return Error::from_string_literal("Invalid native launch token");
    Array<u8, 32> received_token;
    size_t received = 0;
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
    while (received < received_token.size()) {
        auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now()).count();
        if (remaining <= 0)
            return Error::from_string_literal("Native launch token timed out");
        pollfd pending { ipc_fd, POLLIN, 0 };
        auto ready = poll(&pending, 1, static_cast<int>(remaining));
        if (ready < 0 && errno == EINTR)
            continue;
        if (ready < 0)
            return Error::from_syscall("poll(native launch token)"sv, errno);
        if (ready == 0)
            return Error::from_string_literal("Native launch token timed out");
        auto count = recv(ipc_fd, received_token.data() + received, received_token.size() - received, MSG_DONTWAIT);
        if (count < 0 && (errno == EINTR || errno == EAGAIN))
            continue;
        if (count < 0)
            return Error::from_syscall("recv(native launch token)"sv, errno);
        if (count == 0)
            return Error::from_string_literal("Native launch token channel closed");
        received += static_cast<size_t>(count);
    }
    u8 difference = 0;
    for (size_t i = 0; i < received_token.size(); ++i)
        difference |= received_token[i] ^ expected_token[i];
    if (difference != 0)
        return Error::from_string_literal("Native launch token mismatch");

    // Only the verified UI launch envelope may select the packaged GPU
    // capability. Other roles always retain their fixed isolation policy.
    auto experimental_webgl = object.get_bool("experimentalWebGL"sv).value_or(false);
    if ((experimental_webgl && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigureExperimentalWebGL(experimental_webgl))
        return Error::from_string_literal("Invalid experimental WebGL launch policy");
    if (experimental_webgl && (peer_query_errno || type_query_errno || name_query_errno))
        return Error::from_string_literal("GPU Compositor requires verified application socket credentials");
    auto batched_readback = object.get_bool("batchedWebGLReadback"sv).value_or(false);
    if ((batched_readback && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigureBatchedWebGLReadback(batched_readback))
        return Error::from_string_literal("Invalid WebGL readback launch policy");

    auto page_gpu = object.get_bool("pageGpuPainting"sv).value_or(false);
    if ((page_gpu && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigurePageGpuPainting(page_gpu))
        return Error::from_string_literal("Invalid page GPU launch policy");
    if (page_gpu && (peer_query_errno || type_query_errno || name_query_errno))
        return Error::from_string_literal("GPU Compositor requires verified application socket credentials");
    auto compositor_ipc = object.get_bool("nativeCompositorIpc"sv).value_or(false);
    auto ipc_owner_verified = Ladybird::OHOS::LadybirdNativeCompositorIpcOwner(owner_pid.value(), owner_uid.value());
    if ((compositor_ipc && service_role != "Compositor"sv) || compositor_ipc != ipc_owner_verified
        || !Ladybird::OHOS::LadybirdConfigureCompositorIpc(compositor_ipc))
        return Error::from_string_literal("Invalid native Compositor IPC launch identity");
    auto image_sharing = object.get_bool("gpuImageSharing"sv).value_or(false);
    if ((image_sharing && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigureGpuImageSharing(image_sharing))
        return Error::from_string_literal("Invalid GPU image sharing launch policy");
    auto painting_metrics = object.get_bool("paintingMetrics"sv).value_or(false);
    if ((painting_metrics && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigurePaintingMetrics(painting_metrics))
        return Error::from_string_literal("Invalid painting measurement policy");
    auto frame_timeline = object.get_bool("frameTimeline"sv).value_or(false);
    auto frame_warmup_end = object.get_integer<u64>("frameTimelineWarmupEndNs"sv).value_or(0);
    if ((frame_timeline && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigureFrameTimeline(frame_timeline, frame_warmup_end))
        return Error::from_string_literal("Invalid frame timeline diagnostic policy");
    auto gpu_fault = object.get_integer<unsigned>("pageGpuFault"sv).value_or(0);
    if ((gpu_fault && service_role != "Compositor"sv)
        || !Ladybird::OHOS::LadybirdConfigurePageGpuFault(gpu_fault))
        return Error::from_string_literal("Invalid page GPU fault diagnostic policy");

    Vector<ByteString> storage;
    storage.append(OHOS_SERVICE_ROLE);
    for (auto const& value : arguments.value().values()) {
        if (!value.is_string())
            return Error::from_string_literal("Native service arguments must be strings");
        auto argument = value.as_string().to_byte_string();
        if (argument.length() > 16 * 1024 || argument.contains('\0') || argument == "--disable-sandbox"sv
            || argument.starts_with("--disable-sandbox="sv))
            return Error::from_string_literal("Invalid or forbidden native service argument");
        storage.append(move(argument));
    }
    if (fcntl(ipc_fd, F_SETFD, FD_CLOEXEC) < 0)
        return Error::from_syscall("fcntl(IPC FD_CLOEXEC)"sv, errno);
    Ladybird::OHOS::s_owner_uid = owner_uid.value();
    Ladybird::OHOS::s_validated_entry = true;
    if (service_role == "Compositor"sv) {
        Ladybird::OHOS::LadybirdSetPaintingDiagnostic([](char const* detail) {
            if (detail) Ladybird::OHOS::report_graphics_diagnostic(StringView { detail, strnlen(detail, LADYBIRD_STARTUP_MAX_DETAIL + 1) });
        });
    }
    AK::set_assertion_failure_callback(report_assertion);
    auto independent_uid = service_role == "Compositor"sv
        ? Ladybird::OHOS::compositor_has_independent_uid()
        : service_role != "RequestServer"sv && service_role != "MediaServer"sv && service_role != "AudioServer"sv;
    TRY(Ladybird::OHOS::verify_service_sandbox(service_role, independent_uid));
    JsonObject startup;
#ifdef OHOS_SANDBOX_RENDERER
    bool two_gc_threads = object.get_bool("webGcTwoThreads"sv).value_or(false);
    if ((two_gc_threads ? setenv("LIBGC_MARKER_THREADS", "2", 1) : unsetenv("LIBGC_MARKER_THREADS")) != 0)
        return Error::from_syscall("configure WebContent GC marker threads"sv, errno);
    startup.set("webGcTwoThreads"sv, two_gc_threads);
    // Helpers do not inherit the environment, so the launch names the system's time zone for LibUnicode.
    auto time_zone = object.get_string("timeZone"sv);
    if (time_zone.has_value() && setenv("OH_LADYBIRD_TIME_ZONE", time_zone->to_byte_string().characters(), 1) != 0)
        return Error::from_syscall("configure WebContent time zone"sv, errno);
    bool requested = object.get_bool("jsJitRequested"sv).value_or(false);
    int error = 0;
    auto* reason = LadybirdConfigureJsJit(requested, &error);
    JsonObject jit;
    jit.set("requested"sv, requested);
    jit.set("active"sv, strcmp(reason, "active") == 0);
    jit.set("reason"sv, StringView { reason, strlen(reason) });
    jit.set("errno"sv, error);
    startup.set("libJsJit"sv, move(jit));
#endif
    startup.set("role"sv, service_role);
    if (service_role == "Compositor"sv)
        startup.set("interactiveThreadQoS"sv, request_interactive_thread_qos());
    startup.set("parentPid"sv, owner_pid.value());
    startup.set("parentUid"sv, owner_uid.value());
    startup.set("pid"sv, static_cast<u32>(getpid()));
    startup.set("uid"sv, static_cast<u32>(getuid()));
    startup.set("independentUid"sv, independent_uid);
    startup.set("experimentalWebGL"sv, experimental_webgl);
    startup.set("batchedWebGLReadback"sv, batched_readback);
    startup.set("pageGpuPainting"sv, page_gpu);
    startup.set("nativeCompositorIpc"sv, compositor_ipc);
    startup.set("nativeCompositorIpcOwnerVerified"sv, ipc_owner_verified);
    startup.set("gpuImageSharing"sv, image_sharing);
    startup.set("paintingMetrics"sv, painting_metrics);
    startup.set("frameTimeline"sv, frame_timeline);
    startup.set("frameTimelineWarmupEndNs"sv, frame_warmup_end);
    startup.set("pageGpuFault"sv, gpu_fault);
    startup.set("socketPeerVerified"sv, peer_query_errno == 0);
    startup.set("socketTypeQueryErrno"sv, type_query_errno);
    startup.set("socketNameQueryErrno"sv, name_query_errno);
    startup.set("socketPeerQueryErrno"sv, peer_query_errno);
    startup.set("startupTokenVerified"sv, true);
    startup.set("parentIdentitySource"sv, peer_query_errno == 0 ? "SO_PEERCRED and launch token"sv : "NCP envelope and launch token"sv);
    startup.set("isolationVerified"sv, true);
#ifdef OHOS_RESOURCE_PROBE
    startup.set("resourceCatalog"sv, Ladybird::OHOS::verify_packaged_resources());
#endif
    auto startup_json = startup.serialized().to_byte_string();
    if (ladybird_startup_send(s_startup_fd, LADYBIRD_STARTUP_READY, startup_json.characters(), startup_json.length()) != 0)
        return Error::from_syscall("send(startup readiness)"sv, errno);
    fprintf(stderr, "OHLadybird.NativeService %s\n", startup_json.characters());
    Vector<char*> argv;
    Vector<StringView> views;
    for (auto& argument : storage) {
        argv.append(const_cast<char*>(argument.characters()));
        views.append(argument.view());
    }
    auto argc = static_cast<int>(argv.size());
    argv.append(nullptr);
    tzset();
    Core::install_native_socket_takeover(ipc_fd);
    close_ipc.disarm();
    return ladybird_main({ argc, argv.data(), views.span() });
}

extern "C" __attribute__((visibility("default"))) void LadybirdServiceMain(NativeChildProcess_Args);
extern "C" void LadybirdServiceMain(NativeChildProcess_Args args)
{
    unsigned count = 0;
    for (auto* node = args.fdList.head; node && count++ < 16; node = node->next) {
        if (node->fdName && strcmp(node->fdName, "startup") == 0 && node->fd >= 0) {
            s_startup_fd = fcntl(node->fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1);
            break;
        }
    }
    ScopeGuard close_startup = [&] { if (s_startup_fd >= 0) close(s_startup_fd); };
    auto result = service_main(args);
    if (result.is_error()) {
        auto const& error = result.error();
        auto diagnostic = ByteString::formatted("{} (received IPC fd {}, preserved IPC fd {})", error, s_received_ipc_fd, s_preserved_ipc_fd);
        (void)ladybird_startup_send(s_startup_fd, LADYBIRD_STARTUP_FAILED, diagnostic.characters(), min(diagnostic.length(), static_cast<size_t>(LADYBIRD_STARTUP_MAX_DETAIL)));
        if (error.is_errno())
            fprintf(stderr, "%s native service startup failed errno=%d\n", OHOS_SERVICE_ROLE, error.code());
        else {
            auto message = error.string_literal();
            fprintf(stderr, "%s native service startup failed: %.*s\n", OHOS_SERVICE_ROLE,
                static_cast<int>(message.length()), message.characters_without_null_termination());
        }
        _Exit(1);
    }
    _Exit(result.value());
}
