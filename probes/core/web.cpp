#include <AK/IPv4Address.h>
#include <AK/MemoryStream.h>
#include <AK/ScopeGuard.h>
#include <AK/StringBuilder.h>
#include <LibCore/EventLoop.h>
#include <LibCore/SocketAddress.h>
#include <LibCore/StandardPaths.h>
#include <LibDatabase/Database.h>
#include <LibHTTP/Cookie/ParsedCookie.h>
#include <LibHTTP/HSTS/ParsedHSTSPolicy.h>
#include <LibHTTP/HSTSPreloadData.h>
#include <LibMedia/TimeRanges.h>
#include <LibTLS/TLSv12.h>
#include <LibURL/URL.h>
#include <LibURL/Parser.h>
#include <LibWasm/AbstractMachine/AbstractMachine.h>
#include <LibWasm/AbstractMachine/Validator.h>
#include <LibXML/Parser/Parser.h>
#include <SDL3/SDL.h>
#include <curl/curl.h>
#include <openssl/pem.h>
#include <openssl/ssl.h>
extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/mem.h>
}
#include "web-probe-fixtures.h"
#include <arpa/inet.h>
#include <atomic>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <thread>
#include <unistd.h>

extern "C" unsigned int ohos_web_probe();
extern "C" char const* ohos_web_probe_details();
extern "C" char const* ohos_web_probe_metrics();
static char s_details[512] = "Not run";
static char s_metrics[1024] = "{}";
extern "C" char const* ohos_web_probe_details() { return s_details; }
extern "C" char const* ohos_web_probe_metrics() { return s_metrics; }

static ErrorOr<void> check_database()
{
    auto directory = Core::StandardPaths::user_data_directory();
    auto name = ByteString::formatted("web-probe-{}", getpid());
    auto filename = ByteString::formatted("{}/{}.db", directory, name);
    ScopeGuard cleanup = [&] {
        for (auto suffix : { ""sv, "-wal"sv, "-shm"sv })
            unlink(ByteString::formatted("{}{}", filename, suffix).characters());
    };
    {
        auto db = TRY(Database::Database::create(directory, name));
        TRY(db->execute_raw("CREATE TABLE Probe(id INTEGER PRIMARY KEY, value TEXT NOT NULL)"));
        auto insert = TRY(db->prepare_statement("INSERT INTO Probe VALUES(?,?)"sv));
        TRY(db->try_execute_statement(insert, {}, 1, "持久化中文"_string));
        if (!db->transaction([&]() -> ErrorOr<void> {
                TRY(db->try_execute_statement(insert, {}, 2, "rollback"_string));
                return Error::from_string_literal("Intentional rollback");
            }).is_error())
            return Error::from_string_literal("Rollback did not report failure");
    }
    auto db = TRY(Database::Database::create(directory, name));
    auto query = TRY(db->prepare_statement("SELECT id,value FROM Probe ORDER BY id"sv));
    size_t rows = 0;
    bool valid = true;
    TRY(db->try_execute_statement(query, [&](auto statement) -> ErrorOr<void> {
        rows++;
        valid &= db->result_column<i32>(statement, 0) == 1
            && db->result_column<String>(statement, 1) == "持久化中文"_string;
        return {};
    }));
    if (rows != 1 || !valid)
        return Error::from_string_literal("Database persistence/rollback mismatch");
    return {};
}

struct XMLListener final : XML::Listener {
    size_t starts { 0 }, ends { 0 };
    StringBuilder characters;
    void element_start(Utf16FlyString const&, Vector<XML::ListenerAttribute> const&) override { ++starts; }
    void element_end(Utf16FlyString const&) override { ++ends; }
    void text(StringView text) override { characters.append(text); }
    void cdata_section(StringView text) override { characters.append(text); }
};

static unsigned check_xml_http_wasm()
{
    XML::Parser parser("<root><item>中文&amp;UTF8</item><![CDATA[<safe>]]></root>"sv);
    XMLListener listener;
    if (parser.parse_with_listener(listener).is_error() || listener.starts != 2 || listener.ends != 2
        || listener.characters.string_view() != "中文&UTF8<safe>"sv)
        return 10;
    if (XML::Parser("<root><item/></root>"sv).parse().is_error()
        || !XML::Parser("<root><item></root>"sv).parse().is_error())
        return 11;
    auto cookie_url = URL::Parser::basic_parse("https://example.com/path"sv);
    if (!cookie_url.has_value()) return 12;
    auto cookie = HTTP::Cookie::parse_cookie(cookie_url.value(),
        "name=value; Path=/; Secure; HttpOnly; SameSite=Strict"sv);
    if (!cookie.has_value() || cookie->name != "name"_string || cookie->value != "value"_string
        || !cookie->secure_attribute_present || !cookie->http_only_attribute_present
        || cookie->same_site_attribute != HTTP::Cookie::SameSite::Strict)
        return 12;
    auto hsts = HTTP::HSTS::parse_header("max-age=3600; includeSubDomains"sv);
    if (!hsts.has_value() || hsts->max_age.to_seconds() != 3600 || !hsts->include_sub_domains
        || HTTP::HSTS::parse_header("max-age=invalid"sv).has_value()
        || !HTTP::HSTSPreloadData::the().is_known_preloaded_hsts_host("github.com"sv)
        || HTTP::HSTSPreloadData::the().is_known_preloaded_hsts_host("not-preloaded.invalid"sv))
        return 13;
    static constexpr u8 module_bytes[] = { 0,97,115,109,1,0,0,0, 1,6,1,96,1,127,1,127,
        3,2,1,0, 7,7,1,3,114,117,110,0,0, 10,9,1,7,0,32,0,65,1,106,11 };
    FixedMemoryStream stream { ReadonlyBytes(module_bytes, sizeof(module_bytes)) };
    auto module = Wasm::Module::parse(stream);
    if (module.is_error())
        return 14;
    Wasm::AbstractMachine machine;
    if (machine.validate(*module.value(), {}, Wasm::CompileToNative::No).is_error())
        return 15;
    auto instance = machine.instantiate(*module.value(), {});
    if (instance.is_error() || instance.value()->exports().size() != 1)
        return 16;
    auto run = instance.value()->exports()[0].value().get<Wasm::FunctionAddress>();
    auto result = machine.invoke(run, { Wasm::Value(static_cast<i32>(41)) });
    if (result.is_trap() || result.values().size() != 1 || result.values()[0].to<i32>() != 42)
        return 17;
    static constexpr u8 invalid_module[] = {0,97,115,109,1,0,0,0,1};
    FixedMemoryStream invalid { ReadonlyBytes(invalid_module, sizeof(invalid_module)) };
    if (!Wasm::Module::parse(invalid).is_error())
        return 18;
    return 0;
}

static unsigned check_sdl_media()
{
    if (strcmp(SDL_GetPlatform(), "HarmonyOS") != 0 || !SDL_Init(SDL_INIT_JOYSTICK | SDL_INIT_EVENTS))
        return 20;
    ScopeGuard quit = [] { SDL_QuitSubSystem(SDL_INIT_JOYSTICK | SDL_INIT_EVENTS); };
    SDL_VirtualJoystickDesc description {};
    SDL_INIT_INTERFACE(&description);
    description.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    description.naxes = 2;
    description.nbuttons = 2;
    description.name = "OH-Ladybird test-only virtual joystick";
    auto id = SDL_AttachVirtualJoystick(&description);
    if (!id)
        return 21;
    ScopeGuard detach = [&] { SDL_DetachVirtualJoystick(id); };
    auto* joystick = SDL_OpenJoystick(id);
    if (!joystick)
        return 22;
    ScopeGuard close_joystick = [&] { SDL_CloseJoystick(joystick); };
    if (!SDL_SetJoystickVirtualAxis(joystick, 0, 12345))
        return 23;
    SDL_UpdateJoysticks();
    if (SDL_GetJoystickAxis(joystick, 0) != 12345)
        return 24;
    Media::TimeRanges ranges;
    ranges.add_range(AK::Duration::from_seconds(1), AK::Duration::from_seconds(3));
    ranges.add_range(AK::Duration::from_seconds(2), AK::Duration::from_seconds(5));
    if (ranges.size() != 1 || ranges.highest_end_time().to_seconds() != 5)
        return 25;
    ranges.remove_range(AK::Duration::from_seconds(2), AK::Duration::from_seconds(4));
    if (ranges.size() != 2)
        return 26;
    struct Input {
        size_t offset { 0 };
        static int read(void* opaque, uint8_t* output, int length) {
            auto& input = *static_cast<Input*>(opaque);
            size_t count = min(static_cast<size_t>(length), sizeof(pcm_wave) - input.offset);
            if (!count) return AVERROR_EOF;
            memcpy(output, pcm_wave + input.offset, count);
            input.offset += count;
            return static_cast<int>(count);
        }
        static int64_t seek(void* opaque, int64_t offset, int origin) {
            auto& input = *static_cast<Input*>(opaque);
            if (origin == AVSEEK_SIZE) return sizeof(pcm_wave);
            int64_t target = origin == SEEK_SET ? offset : origin == SEEK_CUR ? input.offset + offset : origin == SEEK_END ? sizeof(pcm_wave) + offset : -1;
            if (target < 0 || target > static_cast<int64_t>(sizeof(pcm_wave))) return AVERROR(EINVAL);
            input.offset = static_cast<size_t>(target);
            return target;
        }
    } input;
    auto* io_buffer = static_cast<unsigned char*>(av_malloc(4096));
    if (!io_buffer) return 27;
    auto* io = avio_alloc_context(io_buffer, 4096, 0, &input, Input::read, nullptr, Input::seek);
    if (!io) { av_free(io_buffer); return 27; }
    ScopeGuard free_io = [&] { av_freep(&io->buffer); avio_context_free(&io); };
    auto* format = avformat_alloc_context();
    if (!format) return 27;
    ScopeGuard free_format = [&] { avformat_close_input(&format); };
    format->pb = io;
    format->flags |= AVFMT_FLAG_CUSTOM_IO;
    if (avformat_open_input(&format, "probe.wav", nullptr, nullptr) < 0 || avformat_find_stream_info(format, nullptr) < 0)
        return 28;
    int index = av_find_best_stream(format, AVMEDIA_TYPE_AUDIO, -1, -1, nullptr, 0);
    if (index < 0) return 28;
    auto* parameters = format->streams[index]->codecpar;
    auto* decoder = avcodec_find_decoder(parameters->codec_id);
    auto* codec = avcodec_alloc_context3(decoder);
    if (!codec) return 29;
    ScopeGuard free_codec = [&] { avcodec_free_context(&codec); };
    if (!avcodec_find_decoder_by_name("libdav1d") || !avcodec_find_decoder_by_name("mp3float")
        || avcodec_parameters_to_context(codec, parameters) < 0 || avcodec_open2(codec, decoder, nullptr) < 0)
        return 29;
    auto* packet = av_packet_alloc();
    auto* frame = av_frame_alloc();
    ScopeGuard free_packet_frame = [&] { av_packet_free(&packet); av_frame_free(&frame); };
    if (!packet || !frame || av_read_frame(format, packet) < 0 || avcodec_send_packet(codec, packet) < 0
        || avcodec_receive_frame(codec, frame) < 0 || frame->nb_samples != 128 || frame->sample_rate != 48000
        || frame->ch_layout.nb_channels != 2 || frame->format != AV_SAMPLE_FMT_S16
        || reinterpret_cast<int16_t const*>(frame->data[0])[0] != -1000
        || reinterpret_cast<int16_t const*>(frame->data[0])[1] != -2000)
        return 30;
    return 0;
}

// Bounded localhost server for real trust and hostname verification tests.
// The embedded test CA is supplied explicitly to each client and never installed.
class TLSServer {
public:
    TLSServer() {
        m_context = SSL_CTX_new(TLS_server_method());
        if (!m_context) return;
        BIO* certificate_bio = BIO_new_mem_buf(server_certificate, -1);
        BIO* key_bio = BIO_new_mem_buf(server_key, -1);
        auto* certificate = PEM_read_bio_X509(certificate_bio, nullptr, nullptr, nullptr);
        auto* key = PEM_read_bio_PrivateKey(key_bio, nullptr, nullptr, nullptr);
        bool configured = certificate && key && SSL_CTX_use_certificate(m_context, certificate) == 1
            && SSL_CTX_use_PrivateKey(m_context, key) == 1 && SSL_CTX_check_private_key(m_context) == 1;
        X509_free(certificate); EVP_PKEY_free(key); BIO_free(certificate_bio); BIO_free(key_bio);
        if (!configured) return;
        m_listener = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
        sockaddr_in address {}; address.sin_family = AF_INET; address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        socklen_t length = sizeof(address);
        if (m_listener < 0 || bind(m_listener, reinterpret_cast<sockaddr*>(&address), length) != 0
            || getsockname(m_listener, reinterpret_cast<sockaddr*>(&address), &length) != 0 || listen(m_listener, 5) != 0)
            return;
        port = ntohs(address.sin_port);
        m_thread = std::thread([this] { serve(); });
    }
    ~TLSServer() {
        m_stop = true;
        if (m_thread.joinable()) m_thread.join();
        if (m_listener >= 0) close(m_listener);
        SSL_CTX_free(m_context);
    }
    unsigned short port { 0 };
    std::atomic<unsigned> successful_handshakes { 0 }, failed_handshakes { 0 }, responses { 0 };
    char protocol[32] {};
private:
    void serve() {
        sigset_t blocked_signals;
        sigemptyset(&blocked_signals);
        sigaddset(&blocked_signals, SIGPIPE);
        pthread_sigmask(SIG_BLOCK, &blocked_signals, nullptr);
        auto deadline = MonotonicTime::now() + AK::Duration::from_seconds(20);
        for (unsigned attempt = 0; attempt < 5 && !m_stop && MonotonicTime::now() < deadline;) {
            pollfd descriptor { m_listener, POLLIN, 0 };
            if (poll(&descriptor, 1, 100) <= 0) continue;
            int fd = accept4(m_listener, nullptr, nullptr, SOCK_CLOEXEC);
            if (fd < 0) continue;
            ++attempt;
            timeval timeout {3, 0};
            if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout)) != 0
                || setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout)) != 0) {
                close(fd);
                continue;
            }
            auto* ssl = SSL_new(m_context);
            if (ssl && SSL_set_fd(ssl, fd) == 1 && SSL_accept(ssl) == 1) {
                ++successful_handshakes;
                snprintf(protocol, sizeof(protocol), "%s", SSL_get_version(ssl));
                char request[2048];
                int length = SSL_read(ssl, request, sizeof(request));
                if (length > 0 && StringView(request, static_cast<size_t>(length)).starts_with("GET /probe HTTP/1.1"sv)) {
                    auto headers = ByteString::formatted("HTTP/1.1 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Encoding: gzip\r\nContent-Length: {}\r\nConnection: close\r\n\r\n", sizeof(https_gzip_body));
                    if (SSL_write(ssl, headers.characters(), headers.length()) == static_cast<int>(headers.length())
                        && SSL_write(ssl, https_gzip_body, sizeof(https_gzip_body)) == sizeof(https_gzip_body))
                        ++responses;
                }
            } else {
                ++failed_handshakes;
            }
            SSL_free(ssl); close(fd);
        }
    }
    SSL_CTX* m_context { nullptr };
    int m_listener { -1 };
    std::atomic<bool> m_stop { false };
    std::thread m_thread;
};

static unsigned check_https()
{
    if (curl_global_init(CURL_GLOBAL_DEFAULT) != CURLE_OK) return 40;
    ScopeGuard cleanup = [] { curl_global_cleanup(); };
    auto* version = curl_version_info(CURLVERSION_NOW);
    auto required = CURL_VERSION_SSL | CURL_VERSION_HTTP2 | CURL_VERSION_HTTP3 | CURL_VERSION_BROTLI | CURL_VERSION_ZSTD | CURL_VERSION_PSL;
    if (!version || version->version_num != 0x081500 || (version->features & required) != required)
        return 41;
    TLSServer server;
    if (!server.port) return 42;
    auto request = [&](bool wrong_host, bool wrong_trust, StringBuilder& body) {
        auto* easy = curl_easy_init();
        if (!easy) return CURLE_FAILED_INIT;
        ScopeGuard release = [&] { curl_easy_cleanup(easy); };
        auto url = ByteString::formatted("https://{}:{}/probe", wrong_host ? "127.0.0.1" : "localhost", server.port);
        auto resolve = ByteString::formatted("localhost:{}:127.0.0.1", server.port);
        auto* names = curl_slist_append(nullptr, resolve.characters());
        ScopeGuard free_names = [&] { curl_slist_free_all(names); };
        curl_blob trust { const_cast<char*>(wrong_trust ? untrusted_ca : test_ca), strlen(wrong_trust ? untrusted_ca : test_ca), CURL_BLOB_COPY };
        curl_easy_setopt(easy, CURLOPT_URL, url.characters());
        curl_easy_setopt(easy, CURLOPT_RESOLVE, names);
        curl_easy_setopt(easy, CURLOPT_NOPROXY, "*");
        curl_easy_setopt(easy, CURLOPT_CAINFO_BLOB, &trust);
        curl_easy_setopt(easy, CURLOPT_SSL_VERIFYPEER, 1L);
        curl_easy_setopt(easy, CURLOPT_SSL_VERIFYHOST, 2L);
        curl_easy_setopt(easy, CURLOPT_HTTP_VERSION, CURL_HTTP_VERSION_1_1);
        curl_easy_setopt(easy, CURLOPT_TIMEOUT_MS, 3000L);
        curl_easy_setopt(easy, CURLOPT_NOSIGNAL, 1L);
        curl_easy_setopt(easy, CURLOPT_ACCEPT_ENCODING, "");
        curl_easy_setopt(easy, CURLOPT_WRITEFUNCTION, +[](char* data, size_t size, size_t count, void* opaque) -> size_t {
            if (size && count > 4096 / size) return 0;
            auto& destination = *static_cast<StringBuilder*>(opaque);
            if (destination.length() + size * count > 4096) return 0;
            destination.append(StringView(data, size * count));
            return size * count;
        });
        curl_easy_setopt(easy, CURLOPT_WRITEDATA, &body);
        auto result = curl_easy_perform(easy);
        long status = 0, verification = -1;
        curl_easy_getinfo(easy, CURLINFO_RESPONSE_CODE, &status);
        curl_easy_getinfo(easy, CURLINFO_SSL_VERIFYRESULT, &verification);
        if (result == CURLE_OK && (status != 200 || verification != 0)) return CURLE_PEER_FAILED_VERIFICATION;
        return result;
    };
    StringBuilder good, bad_host, bad_trust;
    auto good_result = request(false, false, good);
    if (good_result != CURLE_OK || good.string_view() != StringView(reinterpret_cast<char const*>(https_body), sizeof(https_body))) {
        snprintf(s_details, sizeof(s_details), "curl HTTPS result=%d bodyBytes=%zu", good_result, good.length());
        return 43;
    }
    auto hostname_result = request(true, false, bad_host);
    auto trust_result = request(false, true, bad_trust);
    if (hostname_result != CURLE_PEER_FAILED_VERIFICATION || trust_result != CURLE_PEER_FAILED_VERIFICATION
        || !bad_host.is_empty() || !bad_trust.is_empty())
        return 44;
    auto ca_path = ByteString::formatted("{}/web-probe-ca-{}.pem", Core::StandardPaths::tempfile_directory(), getpid());
    int ca_fd = open(ca_path.characters(), O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (ca_fd < 0) return 45;
    ScopeGuard remove_ca = [&] { close(ca_fd); unlink(ca_path.characters()); };
    if (write(ca_fd, test_ca, strlen(test_ca)) != static_cast<ssize_t>(strlen(test_ca))) return 45;
    TLS::Options options; options.root_certificates_path = ca_path;
    Core::SocketAddress address(IPv4Address(127, 0, 0, 1), server.port);
    auto connection = TLS::TLSv12::connect(address, "localhost", options);
    if (connection.is_error()) return 46;
    auto& tls = *connection.value();
    auto written = tls.write_some("GET /probe HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"sv.bytes());
    if (written.is_error()) return 47;
    u8 response[2048];
    bool read_ok = false;
    StringBuilder received;
    auto deadline = MonotonicTime::now() + AK::Duration::from_seconds(3);
    while (MonotonicTime::now() < deadline) {
        auto bytes = tls.read_some(response);
        if (!bytes.is_error()) {
            if (bytes.value().is_empty()) break;
            received.append(StringView(reinterpret_cast<char*>(bytes.value().data()), bytes.value().size()));
            if (received.length() > 4096) break;
            if (received.string_view().ends_with(StringView(reinterpret_cast<char const*>(https_gzip_body), sizeof(https_gzip_body)))) {
                read_ok = received.string_view().starts_with("HTTP/1.1 200 OK"sv);
                break;
            }
            continue;
        }
        if (bytes.error().code() != EAGAIN) break;
        usleep(2000);
    }
    tls.close();
    if (!read_ok) return 48;
    auto invalid = TLS::TLSv12::connect(address, "wrong-host.invalid", options);
    if (!invalid.is_error()) return 49;
    deadline = MonotonicTime::now() + AK::Duration::from_milliseconds(250);
    while ((server.successful_handshakes + server.failed_handshakes != 5 || server.responses != 2)
        && MonotonicTime::now() < deadline)
        usleep(2000);
    // TLS 1.3's server may complete its handshake before seeing the client's
    // certificate alert. Rejection is asserted on each client above, while the
    // server must process all five attempts and serve only the two valid requests.
    if (server.successful_handshakes + server.failed_handshakes != 5 || server.responses != 2) {
        snprintf(s_details, sizeof(s_details), "Server counts: accepted=%u failed=%u responses=%u",
            server.successful_handshakes.load(), server.failed_handshakes.load(), server.responses.load());
        return 50;
    }
    snprintf(s_metrics, sizeof(s_metrics),
        "{\"curlVersion\":\"%s\",\"sslBackend\":\"%s\",\"features\":%d,\"verifiedHttps\":true,\"gzipUtf8\":true,\"wrongHostnameCode\":%d,\"untrustedCaCode\":%d,\"libTlsVerified\":true,\"libTlsWrongHostnameRejected\":true,\"serverResponses\":%u,\"serverHandshakesSucceeded\":%u,\"serverHandshakesFailed\":%u,\"tlsProtocol\":\"%s\",\"sqlitePersistence\":true,\"sqliteRollback\":true,\"xml\":true,\"hstsPreload\":true,\"wasmInterpreter42\":true,\"sdlVirtualJoystick\":true,\"pcmStereoFrames\":128}",
        version->version, version->ssl_version, version->features, hostname_result, trust_result,
        server.responses.load(), server.successful_handshakes.load(), server.failed_handshakes.load(), server.protocol);
    return 0;
}

extern "C" unsigned int ohos_web_probe()
{
    Core::EventLoop loop;
    snprintf(s_details, sizeof(s_details), "Database");
    if (auto database = check_database(); database.is_error()) {
        snprintf(s_details, sizeof(s_details), "Database: %s", ByteString::formatted("{}", database.error()).characters());
        return 1;
    }
    snprintf(s_details, sizeof(s_details), "XML/HTTP/Wasm");
    if (auto result = check_xml_http_wasm()) return result;
    snprintf(s_details, sizeof(s_details), "SDL/media");
    if (auto result = check_sdl_media()) return result;
    snprintf(s_details, sizeof(s_details), "Verified HTTPS");
    if (auto result = check_https()) return result;
    snprintf(s_details, sizeof(s_details), "SQLite persistence/rollback; XML/cookies/HSTS; Wasm 42; SDL virtual joystick; stereo PCM decode; verified curl and LibTLS HTTPS with hostname/CA rejection");
    return 0;
}
