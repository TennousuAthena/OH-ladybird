// SPDX-License-Identifier: BSD-2-Clause
// Host regression for the NetworkKit sorted-chain binding check.
#undef NDEBUG
#include "CertificateChainBinding.h"
#include <cassert>
#include <cstdio>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/x509.h>
#include <string>
#include <vector>

using Ladybird::OHOS::sorted_chain_starts_with_leaf;

static X509* make_certificate(char const* common_name)
{
    auto* key = EVP_PKEY_Q_keygen(nullptr, nullptr, "EC", "P-256");
    assert(key);
    auto* certificate = X509_new();
    X509_set_version(certificate, 2);
    ASN1_INTEGER_set(X509_get_serialNumber(certificate), 1);
    X509_gmtime_adj(X509_getm_notBefore(certificate), 0);
    X509_gmtime_adj(X509_getm_notAfter(certificate), 3600);
    X509_set_pubkey(certificate, key);
    auto* name = X509_NAME_new();
    assert(name);
    assert(X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC, reinterpret_cast<unsigned char const*>(common_name), -1, -1, 0) == 1);
    assert(X509_set_subject_name(certificate, name) == 1);
    assert(X509_set_issuer_name(certificate, name) == 1);
    X509_NAME_free(name);
    assert(X509_sign(certificate, key, EVP_sha256()) > 0);
    EVP_PKEY_free(key);
    return certificate;
}

static std::vector<unsigned char> der(X509* certificate)
{
    auto size = i2d_X509(certificate, nullptr);
    std::vector<unsigned char> bytes(size);
    auto* cursor = bytes.data();
    assert(i2d_X509(certificate, &cursor) == size);
    return bytes;
}

static std::string pem(X509* certificate)
{
    auto* bio = BIO_new(BIO_s_mem());
    assert(PEM_write_bio_X509(bio, certificate) == 1);
    char* data = nullptr;
    auto size = BIO_get_mem_data(bio, &data);
    std::string text(data, size);
    BIO_free(bio);
    return text;
}

static NetStack_CertBlob blob(NetStack_CertType type, void const* data, size_t size)
{
    return { type, static_cast<uint32_t>(size), static_cast<uint8_t*>(const_cast<void*>(data)) };
}

int main()
{
    auto* leaf = make_certificate("victim.example");
    auto* other = make_certificate("victim.example"); // Same subject, different key.
    auto leaf_der = der(leaf), other_der = der(other);
    auto leaf_pem = pem(leaf);

    NetStack_CertBlob good[] = { blob(NETSTACK_CERT_TYPE_DER, leaf_der.data(), leaf_der.size()),
        blob(NETSTACK_CERT_TYPE_DER, other_der.data(), other_der.size()) };
    assert(sorted_chain_starts_with_leaf(leaf, good, 2));

    // A platform that picked another certificate as end-entity must be rejected,
    // even though the presented leaf still appears later in the chain.
    NetStack_CertBlob swapped[] = { good[1], good[0] };
    assert(!sorted_chain_starts_with_leaf(leaf, swapped, 2));

    auto pem_blob = blob(NETSTACK_CERT_TYPE_PEM, leaf_pem.data(), leaf_pem.size());
    assert(sorted_chain_starts_with_leaf(leaf, &pem_blob, 1));

    auto padded = leaf_der;
    padded.push_back(0);
    auto padded_blob = blob(NETSTACK_CERT_TYPE_DER, padded.data(), padded.size());
    assert(!sorted_chain_starts_with_leaf(leaf, &padded_blob, 1));

    auto truncated_blob = blob(NETSTACK_CERT_TYPE_DER, leaf_der.data(), leaf_der.size() - 1);
    assert(!sorted_chain_starts_with_leaf(leaf, &truncated_blob, 1));

    auto invalid_type = blob(NETSTACK_CERT_TYPE_INVALID, leaf_der.data(), leaf_der.size());
    assert(!sorted_chain_starts_with_leaf(leaf, &invalid_type, 1));
    assert(!sorted_chain_starts_with_leaf(leaf, good, 0));
    assert(!sorted_chain_starts_with_leaf(leaf, nullptr, 1));
    assert(!sorted_chain_starts_with_leaf(nullptr, good, 2));

    X509_free(leaf);
    X509_free(other);
    puts("certificate-binding: 9 checks passed");
    return 0;
}
