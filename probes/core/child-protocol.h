// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <cstdint>

namespace ChildProbe {
constexpr char marker_path[] = "/data/storage/el2/base/files/child-probe-private-marker";
constexpr char liveness_path[] = "/data/storage/el2/base/files/child-liveness.json";
constexpr uint32_t hello = 1;
constexpr uint32_t pixels = 2;
constexpr uint32_t reply = 3;
constexpr uint32_t finish = 4;
constexpr uint32_t crash = 5;
}
