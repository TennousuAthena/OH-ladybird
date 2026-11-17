#include <AK/ByteString.h>
#include <AK/ScopeGuard.h>
#include <AK/String.h>
#include <AK/Try.h>
#include <LibCore/AnonymousBuffer.h>
#include <LibCore/EventLoop.h>
#include <LibCore/Environment.h>
#include <LibCore/File.h>
#include <LibCore/Futex.h>
#include <LibCore/StandardPaths.h>
#include <LibTextCodec/Decoder.h>
#include <LibUnicode/Normalize.h>
#include <fcntl.h>
#include <atomic>
#include <pthread.h>
#include <stdio.h>
#include <unicode/uversion.h>
#include <unistd.h>

extern "C" unsigned int ohos_core_probe();
extern "C" char const* ohos_core_probe_details();
static char s_details[512] = "Not run";
extern "C" char const* ohos_core_probe_details() { return s_details; }
extern "C" unsigned int ohos_core_probe()
{
    snprintf(s_details, sizeof(s_details), "Started");
    UVersionInfo version;
    u_getVersion(version);
    if (version[0] != 78 || version[1] != 3)
        return 1;
    if (Unicode::normalize("e\xcc\x81"sv, Unicode::NormalizationForm::NFC) != "é"_string)
        return 2;
    auto decoder = TextCodec::decoder_for("gb18030"sv);
    if (!decoder.has_value())
        return 3;
    auto decoded = decoder->to_utf8("\xd6\xd0\xce\xc4"sv, TextCodec::IgnoreBOM::Yes, TextCodec::ErrorMode::Fatal);
    if (decoded.is_error() || decoded.value() != "中文"_string)
        return 4;
    auto files = Core::StandardPaths::user_data_directory();
    auto cache = Core::StandardPaths::cache_directory();
    auto temp = Core::StandardPaths::tempfile_directory();
    if (!files.starts_with("/data/storage/"sv) || !cache.starts_with("/data/storage/"sv)
        || !temp.starts_with("/data/storage/"sv))
        return 5;
    auto runtime = Core::StandardPaths::runtime_directory();
    if (runtime.is_error() || !runtime.value().starts_with(temp))
        return 6;
    auto buffer_or_error = Core::AnonymousBuffer::create_with_size(4096, Core::AnonymousBuffer::Sealability::Sealable);
    if (buffer_or_error.is_error())
        return 7;
    auto buffer = buffer_or_error.release_value();
    auto backing = buffer.validate_backing_size();
    if (backing.is_error()) {
        struct stat status {};
        errno = 0;
        auto rc = fstat(buffer.fd(), &status);
        snprintf(s_details, sizeof(s_details), "validate_backing_size: %s; fstat rc=%d errno=%d size=%lld claimed=%zu structStat=%zu",
            backing.error().string_literal().characters_without_null_termination(), rc, errno,
            static_cast<long long>(status.st_size), buffer.size(), sizeof(status));
        return 8;
    }
    buffer.data<u8>()[0] = 42;
    auto copy = buffer.snapshot();
    if (copy.is_error() || copy.value().data<u8>()[0] != 42)
        return 9;
    errno = 0;
    if (ftruncate(buffer.fd(), 1) != -1 || errno != EPERM)
        return 10;
    Core::EventLoop loop;
    bool dispatched = false;
    loop.deferred_invoke([&] { dispatched = true; loop.quit(0); });
    if (loop.exec() != 0 || !dispatched)
        return 11;
    auto filename = ByteString::formatted("{}/oh-ladybird-core-{}.txt", temp, getpid());
    auto file = Core::File::open(filename, Core::File::OpenMode::ReadWrite | Core::File::OpenMode::MustBeNew, 0600);
    if (file.is_error())
        return 12;
    ScopeGuard cleanup = [&] { unlink(filename.characters()); };
    auto payload = "OHOS Core 中文"sv;
    if (file.value()->write_until_depleted(payload.bytes()).is_error()
        || file.value()->seek(0, SeekMode::SetPosition).is_error())
        return 13;
    auto contents = file.value()->read_until_eof();
    if (contents.is_error() || contents.value().bytes() != payload.bytes())
        return 14;
    struct Waiter {
        u32 word { 0 };
        std::atomic<bool> started { false };
        Core::AtomicWaitResult result { Core::AtomicWaitResult::TimedOut };
    } waiter;
    if (Core::atomic_wait(&waiter.word, 1, 4, AK::Duration::from_milliseconds(1)) != Core::AtomicWaitResult::NotEqual)
        return 15;
    if (Core::atomic_wait(&waiter.word, 0, 4, AK::Duration::from_milliseconds(1)) != Core::AtomicWaitResult::TimedOut)
        return 16;
    pthread_t thread;
    if (pthread_create(&thread, nullptr, [](void* argument) -> void* {
            auto& state = *static_cast<Waiter*>(argument);
            state.started.store(true);
            state.result = Core::atomic_wait(&state.word, 0, 4, AK::Duration::from_milliseconds(500));
            return nullptr;
        }, &waiter) != 0)
        return 17;
    size_t woken = 0;
    for (int attempt = 0; attempt < 250 && woken == 0; ++attempt) {
        if (waiter.started.load())
            woken = Core::atomic_notify(&waiter.word, 4, 1);
        if (woken == 0)
            usleep(1000);
    }
    if (pthread_join(thread, nullptr) != 0 || woken != 1 || waiter.result != Core::AtomicWaitResult::Woken)
        return 18;
    auto duplicate = dup(buffer.fd());
    if (duplicate < 0)
        return 19;
    auto oversized = Core::AnonymousBuffer::create_from_anon_fd(duplicate, 8192);
    if (oversized.is_error() || !oversized.value().validate_backing_size().is_error())
        return 20;
    if (Core::Environment::set("OH_LADYBIRD_CORE_ENV_CHECK"sv, "probe"sv, Core::Environment::Overwrite::Yes).is_error())
        return 21;
    ScopeGuard clear_environment = [] { (void)Core::Environment::unset("OH_LADYBIRD_CORE_ENV_CHECK"sv); };
    auto environment = Core::Environment::get("OH_LADYBIRD_CORE_ENV_CHECK"sv, Core::Environment::SecureOnly::Yes);
    if (!environment.has_value() || environment.value() != "probe"sv)
        return 22;
    snprintf(s_details, sizeof(s_details), "All core checks passed");
    return 0;
}
