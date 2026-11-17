#include <AK/ScopeGuard.h>
#include <AK/Utf16String.h>
#include <LibCore/EventLoop.h>
#include <LibCrypto/Hash/SHA2.h>
#include <LibGC/Root.h>
#include <LibJS/Runtime/Realm.h>
#include <LibJS/Runtime/VM.h>
#include <LibJS/Script.h>
#include <openssl/crypto.h>
#include <openssl/rand.h>
#include <openssl/ssl.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>

extern "C" unsigned int ohos_js_probe();
extern "C" char const* ohos_js_probe_details();
static char s_details[512] = "Not run";
extern "C" char const* ohos_js_probe_details() { return s_details; }

static void checkpoint(char const* message)
{
    snprintf(s_details, sizeof(s_details), "%s", message);
    fprintf(stderr, "OHLadybird.JSProbe %s\n", message);
}

static unsigned int run_runtime_checks()
{
    checkpoint("OpenSSL 3.6.3 / SHA256 / random / TLS context");
    constexpr char openssl_prefix[] = "OpenSSL 3.6.3 ";
    if (strncmp(OpenSSL_version(OPENSSL_VERSION), openssl_prefix, sizeof(openssl_prefix) - 1) != 0)
        return 1;
    auto digest = Crypto::Hash::SHA256::hash("abc"sv);
    constexpr u8 expected[] = { 0xba, 0x78, 0x16, 0xbf, 0x8f, 0x01, 0xcf, 0xea,
        0x41, 0x41, 0x40, 0xde, 0x5d, 0xae, 0x22, 0x23, 0xb0, 0x03, 0x61, 0xa3,
        0x96, 0x17, 0x7a, 0x9c, 0xb4, 0x10, 0xff, 0x61, 0xf2, 0x00, 0x15, 0xad };
    if (memcmp(digest.data, expected, sizeof(expected)) != 0)
        return 2;
    unsigned char random_bytes[32] {};
    if (RAND_bytes(random_bytes, sizeof(random_bytes)) != 1)
        return 3;
    auto* ssl_context = SSL_CTX_new(TLS_method());
    if (!ssl_context)
        return 4;
    SSL_CTX_free(ssl_context);

    Core::EventLoop loop;
    struct rlimit address_limit {};
    if (getrlimit(RLIMIT_AS, &address_limit) == 0)
        fprintf(stderr, "OHLadybird.JSProbe RLIMIT_AS soft=%llu hard=%llu\n",
            static_cast<unsigned long long>(address_limit.rlim_cur), static_cast<unsigned long long>(address_limit.rlim_max));
    checkpoint("Create actual LibJS VM and global realm");
    auto vm = JS::VM::create();
    auto context_or_error = JS::Realm::initialize_host_defined_realm(*vm, nullptr, nullptr);
    if (context_or_error.is_error())
        return 5;
    auto context = context_or_error.release_value();
    ScopeGuard pop_context = [&] { vm->pop_execution_context(); };
    auto& realm = *context->realm;
    auto evaluate_number = [&](StringView source, double expected_value) {
        auto utf16 = Utf16String::from_utf8(source);
        auto parsed = JS::Script::parse(utf16.utf16_view(), realm, "ohos-basic-test.js"sv);
        if (parsed.is_error())
            return false;
        auto script = GC::make_root(parsed.release_value());
        auto result = vm->run(*script);
        return !result.is_error() && result.value().is_number() && result.value().as_double() == expected_value;
    };

    checkpoint("ARM64 bytecode: closures / classes / exceptions / BigInt / JSON / RegExp / Intl");
    struct Case { StringView source; double expected_value; };
    Case const cases[] = {
        { "(() => { let n = 0; for (let i = 0; i < 10; ++i) n += i; const f = x => x + n; return f(-3); })()"sv, 42 },
        { "(() => { class C { #x = 21; twice() { return this.#x * 2; } } return new C().twice(); })()"sv, 42 },
        { "(() => { let x = 0; try { throw new Error('中文'); } catch (e) { x = e.message.length; } finally { x += 40; } return x; })()"sv, 42 },
        { "BigInt(9007199254740991) === 9007199254740991n && (9007199254740991n * 3n + 126n) % 3n === 0n ? Number(1n << 5n) + 10 : 0"sv, 42 },
        { "JSON.parse(JSON.stringify({中文: [6, 7]})).中文.reduce((a, b) => a * b)"sv, 42 },
        { "(/^\\p{Script=Han}+$/u.test('中文') && '中文'.normalize('NFC') === '中文') ? 42 : 0"sv, 42 },
        { "new Intl.NumberFormat('zh-CN').format(12345) === '12,345' ? 42 : 0"sv, 42 },
        { "(() => { const a = new Uint32Array([6, 7]); return a[0] * a[1]; })()"sv, 42 },
    };
    for (size_t index = 0; index < sizeof(cases) / sizeof(cases[0]); ++index) {
        if (!evaluate_number(cases[index].source, cases[index].expected_value)) {
            snprintf(s_details, sizeof(s_details), "JavaScript case %zu failed", index);
            return 10 + index;
        }
    }
    checkpoint("Promise job queue");
    if (!evaluate_number("globalThis.ohosPromiseValue = 0; Promise.resolve(6).then(x => { globalThis.ohosPromiseValue = x * 7; }); 42"sv, 42))
        return 20;
    vm->run_queued_promise_jobs();
    if (!evaluate_number("globalThis.ohosPromiseValue"sv, 42))
        return 21;
    checkpoint("GC collection and retained global object");
    if (!evaluate_number("globalThis.ohosRetained = { label: '中文', data: Array.from({length: 1000}, (_, i) => ({i})) }; ohosRetained.data.length"sv, 1000))
        return 22;
    vm->heap().collect_garbage();
    if (!evaluate_number("ohosRetained.label === '中文' ? ohosRetained.data[999].i : 0"sv, 999))
        return 23;
    auto invalid_source = Utf16String::from_utf8("const = ;"sv);
    if (!JS::Script::parse(invalid_source.utf16_view(), realm, "syntax-error.js"sv).is_error())
        return 24;
    checkpoint("JS checks completed; destroying VM and GC heap");
    return 0;
}

extern "C" unsigned int ohos_js_probe()
{
    auto result = run_runtime_checks();
    if (result == 0)
        checkpoint("PASS: OpenSSL/SHA256/random/TLS context, Rust parser, ARM64 interpreter, 8 JS cases, Promise jobs, GC retention, syntax rejection, VM/heap teardown");
    return result;
}
