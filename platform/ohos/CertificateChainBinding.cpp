// SPDX-License-Identifier: BSD-2-Clause
#include "CertificateChainBinding.h"
#include <openssl/pem.h>

namespace Ladybird::OHOS {
static X509* parse_certificate_blob(NetStack_CertBlob const& blob)
{
    if (!blob.data || blob.size == 0 || blob.size > 1024 * 1024)
        return nullptr;
    if (blob.type == NETSTACK_CERT_TYPE_DER) {
        auto const* cursor = static_cast<unsigned char const*>(blob.data);
        auto* certificate = d2i_X509(nullptr, &cursor, static_cast<long>(blob.size));
        if (certificate && cursor != static_cast<unsigned char const*>(blob.data) + blob.size) {
            X509_free(certificate);
            return nullptr;
        }
        return certificate;
    }
    if (blob.type == NETSTACK_CERT_TYPE_PEM) {
        auto* bio = BIO_new_mem_buf(blob.data, static_cast<int>(blob.size));
        if (!bio) return nullptr;
        auto* certificate = PEM_read_bio_X509(bio, nullptr, nullptr, nullptr);
        BIO_free(bio);
        return certificate;
    }
    return nullptr;
}

// The platform API sorts and builds the chain itself, so a successful result
// alone does not prove that the chain was built from the certificate the
// server actually presented. Require the sorted end-entity to be that leaf.
bool sorted_chain_starts_with_leaf(X509* leaf, NetStack_CertBlob const* sorted, size_t count)
{
    if (!leaf || !sorted || count == 0)
        return false;
    auto* first = parse_certificate_blob(sorted[0]);
    if (!first)
        return false;
    auto same = X509_cmp(leaf, first) == 0;
    X509_free(first);
    return same;
}
}
