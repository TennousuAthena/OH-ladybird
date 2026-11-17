// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <network/netstack/net_ssl/net_ssl_c_type.h>
#include <openssl/x509.h>
#include <stddef.h>

namespace Ladybird::OHOS {
// True only when the first certificate of a chain sorted by NetworkKit is the
// end-entity certificate the TLS peer presented. Accepts DER or PEM blobs.
bool sorted_chain_starts_with_leaf(X509* leaf, NetStack_CertBlob const* sorted, size_t count);
}
