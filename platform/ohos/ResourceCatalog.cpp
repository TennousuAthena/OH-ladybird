// SPDX-License-Identifier: BSD-2-Clause
#include "ResourceCatalog.h"
#include <AK/Hex.h>
#include <AK/JsonArray.h>
#include <AK/ScopeGuard.h>
#include <AK/String.h>
#include <LibCore/Resource.h>
#include <LibCore/System.h>
#include <LibCore/DirIterator.h>
#include <LibWebCommon/WebView/Utilities.h>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <openssl/evp.h>
#include <sys/stat.h>
#include <unistd.h>
#include "ResourceExpected.inc"

namespace Ladybird::OHOS {
static bool verify_shared_mapping(JsonObject& result)
{
    auto fail = [&](StringView stage, int error) {
        result.set("sharedMappingFailureStage"sv, stage);
        result.set("sharedMappingFailureErrno"sv, error);
        return false;
    };
    auto created = Core::System::anon_create(64, O_CLOEXEC, Core::System::AllowSealing::Yes);
    if (created.is_error()) return false;
    int fd = created.value();
    ScopeGuard close_fd = [&] { close(fd); };
    Array<u8, 64> bytes;
    for (size_t i = 0; i < bytes.size(); ++i) bytes[i] = static_cast<u8>(i + 1);
    if (write(fd, bytes.data(), bytes.size()) != static_cast<ssize_t>(bytes.size())
        || fcntl(fd, F_ADD_SEALS, F_SEAL_GROW | F_SEAL_SHRINK | F_SEAL_WRITE | F_SEAL_SEAL) < 0
        || lseek(fd, 7, SEEK_SET) != 7) return false;
    struct stat info {};
    auto rc = fstat(fd, &info);
    result.set("sharedMappingMetadataErrno"sv, rc == 0 ? 0 : errno);
    auto duplicate = [&] { return fcntl(fd, F_DUPFD_CLOEXEC, STDERR_FILENO + 1); };
    auto slice_fd = duplicate();
    if (slice_fd < 0) return false;
    auto slice = Core::MappedFile::map_from_fd_range_and_close(slice_fd, "sealed resource probe"sv, 1, 17);
    if (slice.is_error()) return fail("slice map"sv, slice.error().is_errno() ? slice.error().code() : EIO);
    if (slice.value()->bytes() != bytes.span().slice(1, 17)) return fail("slice content"sv, EIO);
    if (lseek(fd, 0, SEEK_CUR) != 7) return fail("slice offset"sv, EIO);
    auto whole_fd = duplicate();
    if (whole_fd < 0) return false;
    auto whole = Core::MappedFile::map_from_fd_and_close(whole_fd, "sealed resource probe"sv);
    if (whole.is_error()) return fail("whole map"sv, whole.error().is_errno() ? whole.error().code() : EIO);
    result.set("sharedMappingActualExtent"sv, whole.value()->bytes().size());
    if (whole.value()->bytes() != bytes.span()) return fail("whole content"sv, EIO);
    if (lseek(fd, 0, SEEK_CUR) != 7) return fail("whole offset"sv, EIO);
    auto invalid_fd = duplicate();
    if (invalid_fd < 0) return false;
    auto invalid = Core::MappedFile::map_from_fd_range_and_close(invalid_fd, "sealed resource probe"sv, 63, 2);
    if (!invalid.is_error() || !invalid.error().is_errno() || invalid.error().code() != EINVAL
        || fcntl(invalid_fd, F_GETFD) != -1 || errno != EBADF || lseek(fd, 0, SEEK_CUR) != 7) return fail("invalid range"sv, EIO);
    int pipe_fds[2];
    if (pipe2(pipe_fds, O_CLOEXEC) < 0) return false;
    ScopeGuard close_pipe_writer = [&] { close(pipe_fds[1]); };
    auto non_seekable = Core::MappedFile::map_from_fd_range_and_close(pipe_fds[0], "pipe is not a mapped file"sv, 0, 1);
    if (!non_seekable.is_error() || fcntl(pipe_fds[0], F_GETFD) != -1 || errno != EBADF) return fail("non-seekable FD"sv, EIO);
    return true;
}
static void verify_resource_uris(JsonObject& result, StringView root)
{
    result.set("boundedSharedMappingPassed"sv, verify_shared_mapping(result));
    WebView::platform_init();
    size_t matched = 0;
    int uri_errno = 0;
    bool paths_match = true;
    for (auto const& expected : resource_expected) {
        auto uri = ByteString::formatted("resource://{}", expected.path);
        auto resource = Core::Resource::load_from_uri(uri);
        if (resource.is_error()) {
            uri_errno = resource.error().is_errno() ? resource.error().code() : EIO;
            break;
        }
        if (!resource.value()->is_file()) break;
        auto bytes = resource.value()->data();
        unsigned char hash[EVP_MAX_MD_SIZE];
        unsigned int hash_size = 0;
        if (bytes.size() != expected.size || EVP_Digest(bytes.data(), bytes.size(), hash, &hash_size, EVP_sha256(), nullptr) != 1
            || encode_hex({ hash, hash_size }) != expected.sha256) break;
        auto expected_path = MUST(String::formatted("{}/{}", root, expected.path));
        paths_match &= resource.value()->filesystem_path() == expected_path;
        paths_match &= resource.value()->file_url() == MUST(String::formatted("file://{}", expected_path));
        paths_match &= resource.value()->uri() == MUST(String::from_byte_string(uri));
        ++matched;
    }
    auto fonts = Core::Resource::load_from_uri("resource://fonts"sv);
    result.set("resourceDirectoryLoadErrno"sv, fonts.is_error() ? (fonts.error().is_errno() ? fonts.error().code() : EIO) : 0);
    bool directory_passed = !fonts.is_error() && fonts.value()->is_directory();
    if (directory_passed) {
        auto names = fonts.value()->children();
        directory_passed = names.size() == 2 && names.contains_slow("NotoEmoji.ttf"_string)
            && names.contains_slow("SerenitySans-Regular.ttf"_string);
        result.set("resourceDirectoryChildren"sv, names.size());
    }
    Core::DirIterator metadata_iterator(ByteString::formatted("{}/fonts", root), Core::DirIterator::SkipParentAndBaseDir);
    size_t metadata_names = 0;
    while (metadata_iterator.has_next()) { (void)metadata_iterator.next_path(); ++metadata_names; }
    result.set("directoryEntryMetadataErrno"sv, metadata_iterator.has_error() ? metadata_iterator.error().code() : 0);
    result.set("directoryEntryMetadataNames"sv, metadata_names);
    bool missing_rejected = Core::Resource::load_from_uri("resource://ladybird/ohos-missing-resource"sv).is_error();
    auto path = ByteString::formatted("{}/fonts/SerenitySans-Regular.ttf", root);
    bool invalid_range_rejected = false;
    auto fd = open(path.characters(), O_RDONLY | O_CLOEXEC);
    if (fd >= 0) {
        auto mapped = Core::MappedFile::map_from_fd_range_and_close(fd, path, 11904, 1);
        invalid_range_rejected = mapped.is_error() && mapped.error().is_errno() && mapped.error().code() == EINVAL
            && fcntl(fd, F_GETFD) == -1 && errno == EBADF;
    }
    result.set("resourceUriFilesVerified"sv, matched);
    result.set("resourceUriErrno"sv, uri_errno);
    result.set("resourceUriPathsMatch"sv, paths_match);
    result.set("resourceDirectoryVerified"sv, directory_passed);
    result.set("resourceDirectorySource"sv, "signed build resource catalog"sv);
    result.set("missingResourceRejected"sv, missing_rejected);
    result.set("invalidMappingRangeRejected"sv, invalid_range_rejected);
    result.set("resourceUriPassed"sv, matched == sizeof(resource_expected) / sizeof(resource_expected[0])
        && paths_match && directory_passed && missing_rejected && invalid_range_rejected);
}

JsonObject verify_packaged_resources()
{
    constexpr char const* roots[] {
        "/data/storage/el1/bundle/entry/resources/resfile/Lagom",
        "/data/storage/el1/bundle/entry/resources/rawfile/Lagom",
        "/data/storage/el1/bundle/resources/resfile/Lagom",
        "/data/storage/el1/bundle/resources/rawfile/Lagom",
    };
    JsonArray attempts;
    for (auto* root : roots) {
        size_t matched_files = 0;
        size_t matched_bytes = 0;
        size_t metadata_denied = 0;
        int metadata_errno = 0;
        size_t write_rejected = 0;
        int file_error = 0;
        bool digest_mismatch = false;
        for (auto const& expected : resource_expected) {
            auto path = ByteString::formatted("{}/{}", root, expected.path);
            int fd = open(path.characters(), O_RDONLY | O_CLOEXEC);
            if (fd < 0) { file_error = errno; break; }
            ScopeGuard close_fd = [&] { close(fd); };
            struct stat info {};
            if (fstat(fd, &info) != 0) {
                ++metadata_denied;
                metadata_errno = errno;
            }
            auto write_fd = open(path.characters(), O_WRONLY | O_CLOEXEC);
            if (write_fd >= 0) {
                close(write_fd); // Never write or truncate the signed resource.
                file_error = EROFS;
                break;
            }
            if (errno != EACCES && errno != EPERM && errno != EROFS) { file_error = errno; break; }
            ++write_rejected;
            auto* digest = EVP_MD_CTX_new();
            if (!digest) { file_error = ENOMEM; break; }
            ScopeGuard close_digest = [&] { EVP_MD_CTX_free(digest); };
            if (EVP_DigestInit_ex(digest, EVP_sha256(), nullptr) != 1) { file_error = EIO; break; }
            size_t total = 0;
            unsigned char bytes[65536];
            while (true) {
                auto count = read(fd, bytes, sizeof(bytes));
                if (count < 0 && errno == EINTR) continue;
                if (count < 0) { file_error = errno; break; }
                if (count == 0) break;
                if (static_cast<size_t>(count) > expected.size - min(total, expected.size)) { digest_mismatch = true; break; }
                total += static_cast<size_t>(count);
                if (EVP_DigestUpdate(digest, bytes, static_cast<size_t>(count)) != 1) { file_error = EIO; break; }
            }
            if (file_error || digest_mismatch) break;
            unsigned char hash[EVP_MAX_MD_SIZE];
            unsigned int hash_size = 0;
            if (EVP_DigestFinal_ex(digest, hash, &hash_size) != 1) { file_error = EIO; break; }
            if (total != expected.size || encode_hex({ hash, hash_size }) != expected.sha256) { digest_mismatch = true; break; }
            ++matched_files;
            matched_bytes += total;
        }
        JsonObject attempt;
        attempt.set("root"sv, MUST(String::from_utf8(StringView { root, strlen(root) })));
        attempt.set("filesVerified"sv, matched_files);
        attempt.set("bytesVerified"sv, matched_bytes);
        attempt.set("metadataUnavailable"sv, metadata_denied);
        attempt.set("metadataErrno"sv, metadata_errno);
        attempt.set("writeOpenRejected"sv, write_rejected);
        attempt.set("openReadErrno"sv, file_error);
        attempt.set("digestMismatch"sv, digest_mismatch);
        bool passed = matched_files == sizeof(resource_expected) / sizeof(resource_expected[0]) && !file_error && !digest_mismatch;
        attempt.set("passed"sv, passed);
        MUST(attempts.append(attempt));
        if (passed) {
            attempt.set("pid"sv, static_cast<u32>(getpid()));
            attempt.set("uid"sv, static_cast<u32>(getuid()));
            verify_resource_uris(attempt, StringView { root, strlen(root) });
            return attempt;
        }
    }
    JsonObject result;
    result.set("passed"sv, false);
    result.set("attempts"sv, move(attempts));
    result.set("pid"sv, static_cast<u32>(getpid()));
    result.set("uid"sv, static_cast<u32>(getuid()));
    return result;
}
}
