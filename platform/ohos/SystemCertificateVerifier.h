// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <curl/curl.h>
#include <openssl/ssl.h>
namespace Ladybird::OHOS {
CURLcode configure_system_certificate_verification(CURL*, SSL_CTX*);
int verify_system_certificate_chain(X509_STORE_CTX*);
}
