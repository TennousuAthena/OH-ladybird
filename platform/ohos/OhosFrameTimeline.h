// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <cstdint>

namespace Ladybird::OHOS {
// Explicit diagnostics only. CLOCK_MONOTONIC is shared across these processes.
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigureFrameTimeline(bool, uint64_t warmup_end_ns);
extern "C" __attribute__((visibility("default"))) bool LadybirdFrameTimelineEnabled();
extern "C" __attribute__((visibility("default"))) uint64_t LadybirdFrameTimelineWarmupEnd();
extern "C" __attribute__((visibility("default"))) uint64_t LadybirdFrameTimelineNow();
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineRegister(void const*, uint64_t context, int bitmap, uint64_t begin_ns);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineSubmitted(void const*);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelinePublish(void const*);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineDiscard(void const*);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineNewCompositor(int pid);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineResetReceipts();
constexpr uint64_t ohos_direct_present_bit = uint64_t { 1 } << 62;
constexpr uint64_t ohos_compositor_fling_bit = uint64_t { 1 } << 61;
constexpr uint64_t ohos_frame_flags_mask = ohos_direct_present_bit | ohos_compositor_fling_bit;
extern "C" __attribute__((visibility("default"))) uint64_t LadybirdScrollTraceStamp();
extern "C" __attribute__((visibility("default"))) uint64_t LadybirdScrollCurrentId(int bitmap);
extern "C" __attribute__((visibility("default"))) bool LadybirdScrollCurrentDirect(uint64_t page, int bitmap);
extern "C" __attribute__((visibility("default"))) bool LadybirdScrollCurrentFlingActive(uint64_t page, int bitmap);
extern "C" __attribute__((visibility("default"))) void LadybirdScrollQtReceipt(uint64_t page, int bitmap, uint64_t identity);
extern "C" __attribute__((visibility("default"))) void LadybirdScrollTrace(unsigned stage, uint64_t context, uint64_t related, uint64_t identity);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineReceipt(uint64_t context, int bitmap, uint64_t frame_id);
extern "C" __attribute__((visibility("default"))) uint64_t LadybirdFrameTimelineToken(uint64_t context, int bitmap);
// Stages: 1 receipt, 2/3 Qt paint, 4 flush request, 5 surface begin,
// 6/7 copy (aux = bytes), 8 native flush callback, 9 surface return,
// 10 paint superseded, 11 queued surface superseded, 12 surface skipped.
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineEvent(uint64_t token, int stage, uint64_t ns, uint64_t aux, int status);
extern "C" __attribute__((visibility("default"))) void LadybirdFrameTimelineIngest(int pid, char const*);
extern "C" __attribute__((visibility("default"))) char const* LadybirdFrameTimelineDump();
}
