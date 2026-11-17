#include <AK/JsonObject.h>
#include <AK/JsonValue.h>
#include <AK/Platform.h>
#include <AK/Random.h>
#include <AK/StackInfo.h>
#include <AK/String.h>
#include <AK/ThreadID.h>
#include <AK/Utf16String.h>
#include <pthread.h>
#include <unistd.h>

#if !defined(AK_OS_OHOS) || defined(AK_OS_LINUX) || defined(AK_OS_ANDROID)
#    error "AK probe requires explicit OHOS platform detection"
#endif

static bool current_stack_is_valid()
{
    AK::StackInfo stack;
    auto frame = reinterpret_cast<FlatPtr>(__builtin_frame_address(0));
    return stack.size() > 0 && stack.base() <= frame && frame < stack.top();
}

struct WorkerResult {
    u64 thread_id { 0 };
    bool valid_stack { false };
};

extern "C" unsigned int ohos_ak_probe();
extern "C" unsigned int ohos_ak_probe()
{
    auto greeting = MUST(AK::String::from_utf8("鸿蒙 AK"sv));
    auto utf16 = AK::Utf16String::from_utf8(greeting.bytes_as_string_view());
    if (utf16.length_in_code_units() != 5)
        return 1;
    auto parsed = AK::JsonValue::from_string("{\"platform\":\"ohos\",\"number\":1.25}"sv);
    if (parsed.is_error() || !parsed.value().is_object())
        return 2;
    auto const& object = parsed.value().as_object();
    auto platform = object.get_string("platform"sv);
    if (!platform.has_value() || platform->bytes_as_string_view() != "ohos"sv
        || object.get_double_with_precision_loss("number"sv) != 1.25)
        return 3;
    // This reaches the OS CSPRNG; failure is fatal inside AK, with no fallback.
    auto uuid = AK::generate_random_uuid();
    if (uuid.bytes_as_string_view().length() != 36)
        return 4;
    auto current_id = AK::ThreadID::current();
    if (!current_id.is_valid() || current_id.value() != static_cast<u64>(gettid()))
        return 5;
    if (!current_stack_is_valid())
        return 6;
    WorkerResult worker;
    pthread_t thread;
    if (pthread_create(&thread, nullptr, [](void* argument) -> void* {
            auto& result = *static_cast<WorkerResult*>(argument);
            result.thread_id = AK::ThreadID::current().value();
            result.valid_stack = current_stack_is_valid();
            return nullptr;
        }, &worker) != 0)
        return 7;
    if (pthread_join(thread, nullptr) != 0 || worker.thread_id == 0
        || worker.thread_id == current_id.value() || !worker.valid_stack)
        return 8;
    return 0;
}
