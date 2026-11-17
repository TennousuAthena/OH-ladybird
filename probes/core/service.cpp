// SPDX-License-Identifier: BSD-2-Clause
#include <BrowserProcessBridge.h>
#include <ChildProcessManager.h>
#include <NativeServiceStartup.h>
#ifdef OHOS_RESOURCE_PROBE
#    include <ResourceCatalog.h>
#endif
#include <AK/Hex.h>
#include <AK/JsonArray.h>
#include <AK/JsonObject.h>
#include <AK/JsonValue.h>
#include <AK/ScopeGuard.h>
#include <LibCore/EventLoop.h>
#include <LibCore/AnonymousBuffer.h>
#include <LibCore/System.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/ImageFormats/PNGWriter.h>
#include <LibImageDecoderClient/Client.h>
#include <LibWebView/ProcessManager.h>
#include <chrono>
#include <cstdio>
#include <dlfcn.h>
#include <fcntl.h>
#include <poll.h>
#include <unistd.h>

static ByteString s_metrics = "{}";
static char s_details[512] = "Not run";
extern "C" unsigned int ohos_service_probe();
extern "C" char const* ohos_service_probe_details();
extern "C" char const* ohos_service_probe_metrics();
extern "C" char const* ohos_service_probe_details() { return s_details; }
extern "C" char const* ohos_service_probe_metrics() { return s_metrics.characters(); }

static void checkpoint(char const* text)
{
    snprintf(s_details, sizeof(s_details), "%s", text);
    fprintf(stderr, "OHLadybird.ServiceProbe %s\n", text);
}

static bool pump_until(Core::EventLoop& loop, Function<bool()> condition, unsigned seconds)
{
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(seconds);
    while (!condition() && std::chrono::steady_clock::now() < deadline) {
        loop.pump(Core::EventLoop::WaitMode::PollForEvents);
        usleep(1000);
    }
    return condition();
}

static void capture_stderr(Core::File& file)
{
    auto flags = fcntl(file.fd(), F_GETFL);
    if (flags < 0 || fcntl(file.fd(), F_SETFL, flags | O_NONBLOCK) < 0)
        return;
    char diagnostic[4096];
    auto count = read(file.fd(), diagnostic, sizeof(diagnostic));
    if (count > 0)
        fprintf(stderr, "OHLadybird.ServiceProbe child stderr: %.*s\n", static_cast<int>(count), diagnostic);
}

static ErrorOr<JsonObject> check_rejected_launch(unsigned test_case)
{
    auto& manager = Ladybird::OHOS::ChildProcessManager::the();
    int ipc[2] { -1, -1 };
    int startup[2] { -1, -1 };
    TRY(Core::System::socketpair(AF_LOCAL, SOCK_STREAM | SOCK_CLOEXEC, 0, ipc));
    ScopeGuard close_ipc = [&] { for (auto fd : ipc) if (fd >= 0) close(fd); };
    TRY(Core::System::socketpair(AF_LOCAL, SOCK_STREAM | SOCK_CLOEXEC, 0, startup));
    ScopeGuard close_startup = [&] { for (auto fd : startup) if (fd >= 0) close(fd); };
    Array<u8, 32> supplied_token;
    supplied_token.fill(0xaa);
    Array<u8, 32> expected_token;
    expected_token.fill(test_case == 0 ? 0 : 0xaa);
    Core::AnonymousBuffer file_buffer;
    if (test_case == 2) {
        file_buffer = TRY(Core::AnonymousBuffer::create_with_size(supplied_token.size()));
        memcpy(file_buffer.data<void>(), supplied_token.data(), supplied_token.size());
    } else {
        auto sent = send(ipc[0], supplied_token.data(), supplied_token.size(), MSG_NOSIGNAL | MSG_DONTWAIT);
        if (sent != static_cast<ssize_t>(supplied_token.size()))
            return Error::from_string_literal("Could not send negative launch token");
    }
    JsonObject envelope;
    envelope.set("version"sv, 1u);
    envelope.set("role"sv, test_case == 1 ? "WebContent"sv : "ImageDecoder"sv);
    envelope.set("ownerPid"sv, static_cast<u32>(getpid()));
    envelope.set("ownerUid"sv, static_cast<u32>(getuid()));
    envelope.set("arguments"sv, JsonArray {});
    envelope.set("startupToken"sv, TRY(String::from_byte_string(encode_hex(expected_token.span()))));
    auto encoded = envelope.serialized().to_byte_string();
    Ladybird::OHOS::NamedFd passed[2] { { "ipc", test_case == 2 ? file_buffer.fd() : ipc[1] }, { "startup", startup[1] } };
    auto name = ByteString::formatted("ImageDecoderNegative{}", test_case);
    auto child = manager.start(Ladybird::OHOS::Helper::ImageDecoder, name.characters(), Ladybird::OHOS::Isolation::IndependentUid,
        std::string(encoded.characters(), encoded.length()), { passed, 2 });
    if (child.code != NCP_NO_ERROR || child.pid <= 0)
        return Error::from_string_literal("Negative launch did not create a real native child");
    ArmedScopeGuard terminate_on_error = [&] { (void)manager.terminate(child.pid); };
    close(startup[1]);
    startup[1] = -1;
    TRY(Core::System::fcntl(startup[0], F_SETFL, O_NONBLOCK));
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(10);
    auto read_exact = [&](void* destination, size_t size) -> ErrorOr<void> {
        auto* bytes = static_cast<u8*>(destination);
        while (size) {
            auto remaining = std::chrono::duration_cast<std::chrono::milliseconds>(deadline - std::chrono::steady_clock::now()).count();
            if (remaining <= 0)
                return Error::from_string_literal("Negative launch startup timed out");
            pollfd pending { startup[0], POLLIN, 0 };
            auto ready = poll(&pending, 1, static_cast<int>(remaining));
            if (ready < 0 && errno == EINTR)
                continue;
            if (ready <= 0)
                return Error::from_string_literal("Negative launch startup did not become readable");
            auto count = recv(startup[0], bytes, size, MSG_DONTWAIT);
            if (count < 0 && (errno == EINTR || errno == EAGAIN))
                continue;
            if (count <= 0)
                return Error::from_string_literal("Negative launch startup ended prematurely");
            bytes += count;
            size -= static_cast<size_t>(count);
        }
        return {};
    };
    ByteString failure_reason;
    for (unsigned message = 0; message < 2; ++message) {
        LadybirdStartupHeader header {};
        TRY(read_exact(&header, sizeof(header)));
        if (header.magic != LADYBIRD_STARTUP_MAGIC || header.detail_size > LADYBIRD_STARTUP_MAX_DETAIL)
            return Error::from_string_literal("Invalid negative launch startup frame");
        auto detail = TRY(ByteBuffer::create_uninitialized(header.detail_size));
        TRY(read_exact(detail.data(), detail.size()));
        if (message == 0 && (header.stage != LADYBIRD_STARTUP_ENTERED || StringView { detail.bytes() } != "ImageDecoder"sv))
            return Error::from_string_literal("Negative launch bootstrap role mismatch");
        if (message == 1) {
            if (header.stage != LADYBIRD_STARTUP_FAILED)
                return Error::from_string_literal("Invalid native launch was accepted");
            failure_reason = ByteString(StringView { detail.bytes() });
        }
    }
    bool rejected = test_case == 0 ? failure_reason.contains("Native launch token mismatch"sv)
        : test_case == 1 ? failure_reason.contains("invalid role or argument list"sv)
                         : failure_reason.contains(ByteString::formatted("(errno={})", ENOTSOCK));
    auto exited = manager.wait_for_exit(child.pid, std::chrono::seconds(5));
    bool cleaned = exited.has_value() && manager.forget_exited(child.pid);
    if (!rejected || !cleaned || manager.owns(child.pid))
        return Error::from_string_literal("Native launch rejection or cleanup failed");
    terminate_on_error.disarm();
    JsonObject record;
    record.set("case"sv, test_case == 0 ? "wrong token"sv : test_case == 1 ? "wrong role"sv : "non-socket FD with matching token"sv);
    record.set("pid"sv, child.pid);
    record.set("rejected"sv, rejected);
    record.set("exitCallback"sv, exited.has_value());
    record.set("registryCleaned"sv, cleaned);
    return record;
}

static ErrorOr<unsigned int> run_checks()
{
    Core::EventLoop loop;
    auto bitmap = TRY(Gfx::Bitmap::create(Gfx::BitmapFormat::BGRA8888, Gfx::AlphaType::Unpremultiplied, { 16, 8 }));
    for (int y = 0; y < 8; ++y)
        for (int x = 0; x < 16; ++x)
            bitmap->set_pixel(x, y, x < 8 ? Gfx::Color::Red : Gfx::Color::Blue);
    auto png = TRY(Gfx::PNGWriter::encode(*bitmap));
    auto& manager = Ladybird::OHOS::ChildProcessManager::the();
    bool monitor_fired = false;
    pid_t expected_pid = -1;
    bool status_absent = false;
    WebView::ProcessManager processes;
    processes.on_process_exited = [&](WebView::Process&& process, Optional<int> status) {
        if (process.pid() == expected_pid) {
            monitor_fired = true;
            status_absent = !status.has_value();
        }
    };
    JsonArray runs;
    Vector<pid_t> used_pids;

    checkpoint("Real ImageDecoder service: shared-buffer PNG, malformed rejection, EOF, forced termination and restart");
    auto* service_library = dlopen("libImageDecoder.so", RTLD_NOW | RTLD_LOCAL);
    if (!service_library) {
        fprintf(stderr, "OHLadybird.ServiceProbe ImageDecoder dlopen failed: %s\n", dlerror());
        return 7u;
    }
    auto* service_entry = dlsym(service_library, "LadybirdServiceMain");
    fprintf(stderr, "OHLadybird.ServiceProbe packaged ImageDecoder library load=%s entry=%s\n",
        service_library ? "OK" : "FAIL", service_entry ? "OK" : "FAIL");
    dlclose(service_library);
    if (!service_entry)
        return 8u;
    for (unsigned attempt = 0; attempt < 3; ++attempt) {
        Vector<ByteString> arguments;
        Core::ProcessSpawnOptions options { .name = "ImageDecoder"sv, .executable = "ImageDecoder"sv, .arguments = arguments };
        auto helper = TRY(WebView::launch_native_helper(WebView::ProcessType::ImageDecoder, options, true));
        auto pid = helper.process.pid();
        fprintf(stderr, "OHLadybird.ServiceProbe attempt=%u childPid=%u\n", attempt, static_cast<unsigned>(pid));
        if (used_pids.contains_slow(pid))
            return 1u;
        used_pids.append(pid);
        expected_pid = pid;
        monitor_fired = false;
        status_absent = false;
        ArmedScopeGuard terminate_on_error = [&] { (void)manager.terminate(pid); };
        auto client = adopt_ref(*new ImageDecoderClient::Client(move(helper.transport)));
        processes.add_process(WebView::Process(WebView::ProcessType::ImageDecoder, client, move(helper.process)));
        auto failure = [&](unsigned code) -> unsigned {
            (void)manager.terminate(pid);
            (void)manager.wait_for_exit(pid, std::chrono::seconds(2));
            capture_stderr(*helper.output_capture.stderr_file);
            return code;
        };
        bool resolved = false;
        bool rejected = false;
        bool matched = false;
        auto promise = client->decode_image(png.bytes(),
            [&](ImageDecoderClient::DecodedImage& decoded) -> ErrorOr<void> {
                resolved = true;
                if (decoded.frames.size() != 1 || decoded.is_animated || decoded.frames[0].bitmap->size() != bitmap->size())
                    return {};
                matched = true;
                for (int y = 0; y < 8; ++y)
                    for (int x = 0; x < 16; ++x)
                        matched &= decoded.frames[0].bitmap->get_pixel(x, y) == bitmap->get_pixel(x, y);
                return {};
            },
            [&](Error& error) {
                rejected = true;
                warnln("ImageDecoder valid PNG rejected: {}", error);
            });
        if (!pump_until(loop, [&] { return resolved || rejected; }, 15) || !resolved || rejected || !matched) {
            fprintf(stderr, "OHLadybird.ServiceProbe decode failed resolved=%u rejected=%u matched=%u\n", resolved, rejected, matched);
            return failure(2u);
        }
        bool malformed_rejected = false;
        bool malformed_resolved = false;
        auto invalid = client->decode_image("definitely not an image"sv.bytes(),
            [&](ImageDecoderClient::DecodedImage&) -> ErrorOr<void> { malformed_resolved = true; return {}; },
            [&](Error&) { malformed_rejected = true; });
        if (!pump_until(loop, [&] { return malformed_resolved || malformed_rejected; }, 10)
            || !malformed_rejected || malformed_resolved)
            return failure(3u);
        if (attempt == 1)
            TRY(Core::Process::terminate_process(pid, Core::Process::TerminationMode::Forceful));
        else
            client->shutdown();
        if (!pump_until(loop, [&] { return monitor_fired; }, 15) || !status_absent || manager.owns(pid)
            || processes.find_process(pid).has_value())
            return failure(4u);
        auto record = helper.startup_information;
        // Collect only this child's captured diagnostics after its actual EOF.
        capture_stderr(*helper.output_capture.stderr_file);
        auto role = record.get_string("role"sv);
        auto recorded_pid = record.get_integer<pid_t>("pid"sv);
        auto uid = record.get_integer<u32>("uid"sv);
        if (!role.has_value() || role->bytes_as_string_view() != "ImageDecoder"sv || recorded_pid != pid
            || !uid.has_value() || uid.value() == getuid() || record.get_integer<u32>("parentUid"sv) != static_cast<u32>(getuid())
            || record.get_integer<pid_t>("parentPid"sv) != getpid() || record.get_bool("independentUid"sv) != true
            || record.get_bool("startupTokenVerified"sv) != true || record.get_bool("uiSocketTypeVerified"sv) != true
            || record.get_bool("isolationVerified"sv) != true)
            return 5u;
        record.set("pngPixelsMatch"sv, matched);
        record.set("malformedRejected"sv, malformed_rejected);
        record.set("exitMonitorFired"sv, monitor_fired);
        record.set("waitStatusAbsent"sv, status_absent);
        record.set("exitMode"sv, attempt == 1 ? "SDK forceful termination"sv : "IPC EOF"sv);
        TRY(runs.append(move(record)));
        terminate_on_error.disarm();
    }
    Vector<ByteString> forbidden_arguments { "--disable-sandbox"sv };
    Core::ProcessSpawnOptions forbidden_options { .name = "ImageDecoder"sv, .executable = "ImageDecoder"sv, .arguments = forbidden_arguments };
    bool sandbox_bypass_rejected = WebView::launch_native_helper(WebView::ProcessType::ImageDecoder, forbidden_options, false).is_error();
    bool foreign_pid_rejected = manager.terminate(getpid()) == NCP_ERR_INVALID_PID;
    JsonArray rejected_launches;
    checkpoint("Reject real native startup with wrong token, wrong role, and a regular FD containing the matching token");
    for (unsigned test_case = 0; test_case < 3; ++test_case)
        TRY(rejected_launches.append(TRY(check_rejected_launch(test_case))));
    JsonObject metrics;
#ifdef OHOS_RESOURCE_PROBE
    metrics.set("uiResourceCatalog"sv, Ladybird::OHOS::verify_packaged_resources());
#endif
    metrics.set("runs"sv, move(runs));
    metrics.set("sandboxBypassRejected"sv, sandbox_bypass_rejected);
    metrics.set("foreignPidRejected"sv, foreign_pid_rejected);
    metrics.set("rejectedLaunches"sv, move(rejected_launches));
    metrics.set("startupTamperingRejected"sv, true);
    metrics.set("roleMismatchRejected"sv, true);
    metrics.set("nonSocketRejected"sv, true);
    metrics.set("registryEmpty"sv, manager.running_count() == 0);
    s_metrics = metrics.serialized().to_byte_string();
    if (!sandbox_bypass_rejected || !foreign_pid_rejected || manager.running_count() != 0)
        return 6u;
    checkpoint("PASS real ImageDecoder: PNG IPC, malformed rejection, EOF/kill/restart, independent UID, exit monitor; wrong token/role/non-socket startup rejected");
    return 0u;
}

extern "C" unsigned int ohos_service_probe()
{
    auto result = run_checks();
    if (result.is_error()) {
        warnln("Native service probe failed: {}", result.error());
        checkpoint("Native service probe returned an error; inspect private stderr");
        return 0x80000000u;
    }
    return result.value();
}
