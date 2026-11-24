// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include "ServicePolicy.h"
#include <AK/ByteString.h>
#include <time.h>
#include <cstdint>

extern "C" u64 ohos_page_paint_timestamp();
extern "C" void ohos_record_page_paint(u64 start, u64 prepared);

namespace Ladybird::OHOS {
struct PagePaintTotals {
    uint64_t start { 0 }, count { 0 }, prepare { 0 }, submit { 0 }, maximum { 0 };
    unsigned reports { 0 };
};
static inline thread_local PagePaintTotals page_paint_totals;
// CPU wall-time around the existing compositor prepare/flush calls, on both
// backends. Explicit performance runs only; aggregate instead of per-frame IO.
class PagePaintTiming {
public:
    PagePaintTiming()
    {
        m_start = begin();
    }
    static uint64_t begin() { return LadybirdPaintingMetricsEnabled() && page_paint_totals.reports < 10 ? now_us() : 0; }
    void did_prepare_frame() { if (m_start) m_prepared = now_us(); }
    void did_submit_frame()
    {
        record(m_start, m_prepared);
    }
    static void record(uint64_t start, uint64_t prepared)
    {
        if (!start || !prepared) return;
        auto& totals = page_paint_totals;
        auto end = now_us();
        if (!totals.start) totals.start = start;
        ++totals.count;
        totals.prepare += prepared - start;
        totals.submit += end - prepared;
        totals.maximum = max(totals.maximum, end - start);
        if (end - totals.start < 5000000) return;
        auto text = ByteString::formatted("PERF PagePainting gpuRequested={} count={} elapsedUs={} prepareTotalUs={} submitTotalUs={} maxTotalUs={}",
            LadybirdPageGpuPaintingEnabled() ? 1 : 0, totals.count, end - totals.start, totals.prepare, totals.submit, totals.maximum);
        LadybirdReportPaintingDiagnostic(text.characters());
        auto reports = totals.reports + 1;
        totals = {};
        totals.reports = reports;
    }
private:
    uint64_t m_start { 0 }, m_prepared { 0 };
    static uint64_t now_us()
    {
        timespec value {};
        clock_gettime(CLOCK_MONOTONIC, &value);
        return static_cast<uint64_t>(value.tv_sec) * 1000000 + value.tv_nsec / 1000;
    }
};
}
