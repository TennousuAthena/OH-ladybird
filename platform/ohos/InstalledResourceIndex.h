// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <AK/Optional.h>
#include <AK/String.h>
#include <AK/Vector.h>
namespace Ladybird::OHOS {
// Present only for known directories of the signed installed resource tree.
Optional<Vector<String>> installed_resource_children(StringView absolute_path);
}
