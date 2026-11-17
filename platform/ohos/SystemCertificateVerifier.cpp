// SPDX-License-Identifier: BSD-2-Clause
#include "SystemCertificateVerifier.h"
#include <AK/ByteBuffer.h>
#include <AK/Vector.h>
#include <arpa/inet.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <network/netstack/net_ssl/net_ssl_c.h>
#include <openssl/x509v3.h>

namespace Ladybird::OHOS {
static void free_hostname(void*, void* data, CRYPTO_EX_DATA*, int, long, void*) { free(data); }
static int hostname_index()
{
    static int index = SSL_CTX_get_ex_new_index(0, nullptr, nullptr, nullptr, free_hostname);
    return index;
}

int verify_system_certificate_chain(X509_STORE_CTX* context)
{
    auto fail = [&] {
        X509_STORE_CTX_set_error(context, X509_V_ERR_APPLICATION_VERIFICATION);
        return 0;
    };
    auto* ssl = static_cast<SSL*>(X509_STORE_CTX_get_ex_data(context, SSL_get_ex_data_X509_STORE_CTX_idx()));
    auto* hostname = ssl ? static_cast<char*>(SSL_CTX_get_ex_data(SSL_get_SSL_CTX(ssl), hostname_index())) : nullptr;
    auto* leaf = X509_STORE_CTX_get0_cert(context);
    if (!hostname || !*hostname || !leaf || X509_check_purpose(leaf, X509_PURPOSE_SSL_SERVER, 0) != 1)
        return fail();
    u8 address[16];
    auto ipv4 = inet_pton(AF_INET, hostname, address) == 1;
    auto ipv6 = !ipv4 && inet_pton(AF_INET6, hostname, address) == 1;
    auto matches = ipv4 || ipv6 ? X509_check_ip(leaf, address, ipv4 ? 4 : 16, 0)
                               : X509_check_host(leaf, hostname, strlen(hostname), X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS, nullptr);
    if (matches != 1) {
        X509_STORE_CTX_set_error(context, X509_V_ERR_HOSTNAME_MISMATCH);
        return 0;
    }
    Vector<ByteBuffer> encoded;
    Vector<NetStack_CertBlob> certificates;
    size_t total = 0;
    auto append = [&](X509* certificate) -> bool {
        if (!certificate || encoded.size() >= 32) return false;
        auto size = i2d_X509(certificate, nullptr);
        if (size <= 0 || size > 1024 * 1024 || total + size > 4 * 1024 * 1024) return false;
        auto bytes = ByteBuffer::create_uninitialized(size);
        if (bytes.is_error()) return false;
        auto data = bytes.release_value();
        auto* cursor = data.data();
        if (i2d_X509(certificate, &cursor) != size) return false;
        total += size;
        encoded.append(move(data));
        return true;
    };
    if (!append(leaf)) return fail();
    auto* intermediates = X509_STORE_CTX_get0_untrusted(context);
    for (int index = 0; intermediates && index < sk_X509_num(intermediates); ++index) {
        auto* certificate = sk_X509_value(intermediates, index);
        if (X509_cmp(leaf, certificate) != 0 && !append(certificate)) return fail();
    }
    for (auto& data : encoded)
        certificates.append({ NETSTACK_CERT_TYPE_DER, static_cast<uint32_t>(data.size()), data.data() });
    size_t sorted_count = 0;
    // Native NetworkKit verifies against the platform's preset trust store.
    // No root-directory enumeration or user/private credential access occurs.
    // API 26 headers declare this API, but this installed SDK's link stub
    // does not export it. Require the real device implementation at runtime.
    static auto verify = [] {
        auto* library = dlopen("libnet_ssl.so", RTLD_NOW | RTLD_LOCAL);
        return library ? reinterpret_cast<decltype(&OH_NetStack_CreateAndVerifySortedCertChain)>(
            dlsym(library, "OH_NetStack_CreateAndVerifySortedCertChain")) : nullptr;
    }();
    if (!verify) {
        fprintf(stderr, "OHLadybird.PlatformTrust verifierUnavailable=true\n");
        return fail();
    }
    auto result = verify(certificates.data(), certificates.size(), nullptr, hostname, nullptr, &sorted_count);
    fprintf(stderr, "OHLadybird.PlatformTrust result=%u certificates=%zu\n", result, certificates.size());
    if (result != 0) {
        X509_STORE_CTX_set_error(context, result == 2305002
            ? X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT_LOCALLY : X509_V_ERR_APPLICATION_VERIFICATION);
        return 0;
    }
    X509_STORE_CTX_set_error(context, X509_V_OK);
    return 1;
}

static int verify_callback(X509_STORE_CTX* context, void*) { return verify_system_certificate_chain(context); }

CURLcode configure_system_certificate_verification(CURL* curl, SSL_CTX* context)
{
    char* effective_url = nullptr;
    if (curl_easy_getinfo(curl, CURLINFO_EFFECTIVE_URL, &effective_url) != CURLE_OK || !effective_url)
        return CURLE_SSL_CERTPROBLEM;
    auto* url = curl_url();
    if (!url) return CURLE_OUT_OF_MEMORY;
    char* host = nullptr;
    auto result = curl_url_set(url, CURLUPART_URL, effective_url, 0);
    if (result == CURLUE_OK) result = curl_url_get(url, CURLUPART_HOST, &host, 0);
    curl_url_cleanup(url);
    if (result != CURLUE_OK || !host) { curl_free(host); return CURLE_SSL_CERTPROBLEM; }
    auto length = strlen(host);
    if (length >= 2 && host[0] == '[' && host[length - 1] == ']') {
        memmove(host, host + 1, length - 2);
        host[length - 2] = '\0';
    }
    auto* owned = strdup(host);
    curl_free(host);
    if (!owned) return CURLE_OUT_OF_MEMORY;
    auto index = hostname_index();
    auto* previous = index >= 0 ? SSL_CTX_get_ex_data(context, index) : nullptr;
    if (index < 0 || SSL_CTX_set_ex_data(context, index, owned) != 1) {
        free(owned);
        return CURLE_SSL_CERTPROBLEM;
    }
    free(previous);
    SSL_CTX_set_cert_verify_callback(context, verify_callback, nullptr);
    return CURLE_OK;
}
}
