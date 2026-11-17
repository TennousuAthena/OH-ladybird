// SPDX-License-Identifier: BSD-2-Clause
#include "InstalledResourceIndex.h"
#include <AK/ByteString.h>
#include <cstring>
#include "ResourceExpected.inc"

namespace Ladybird::OHOS {
Optional<Vector<String>> installed_resource_children(StringView absolute_path)
{
    constexpr auto root = "/data/storage/el1/bundle/entry/resources/resfile/Lagom"sv;
    StringView relative;
    if (absolute_path == root) {
        relative = ""sv;
    } else if (absolute_path.starts_with(root) && absolute_path.length() > root.length()
        && absolute_path[root.length()] == '/') {
        relative = absolute_path.substring_view(root.length() + 1);
    } else {
        return {};
    }
    auto prefix = relative.is_empty() ? ByteString {} : ByteString::formatted("{}/", relative);
    Vector<String> children;
    for (auto const& expected : resource_expected) {
        StringView path { expected.path, strlen(expected.path) };
        if (!path.starts_with(prefix)) continue;
        auto rest = path.substring_view(prefix.length());
        if (rest.is_empty()) continue;
        auto slash = rest.find('/');
        auto name = MUST(String::from_utf8(slash.has_value() ? rest.substring_view(0, slash.value()) : rest));
        if (!children.contains_slow(name)) children.append(move(name));
    }
    if (children.is_empty()) return {};
    return children;
}
}
