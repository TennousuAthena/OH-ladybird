// SPDX-License-Identifier: BSD-2-Clause
#include "OhosFrameTimeline.h"
#include "ServicePolicy.h"
#include <atomic>
#include <hitrace/trace.h>
#include <cstdio>
#include <map>
#include <mutex>
#include <string>
#include <time.h>
#include <unistd.h>
#include <vector>

namespace Ladybird::OHOS {
namespace {
constexpr uint64_t trace_bit = uint64_t { 1 } << 63;
struct CurrentFrame { uint64_t context, identity; int bitmap; };
thread_local CurrentFrame current_frame {};
constexpr unsigned sample_stride = 30;
constexpr unsigned sample_limit = 24;
std::atomic<int> configured { -1 };
std::atomic<uint64_t> warmup_end { 0 };
using Key = std::pair<uint64_t, int>;
struct Frame {
    uint64_t context { 0 }, occurrence { 0 }, begin { 0 }, prepared { 0 }, submitted { 0 }, published { 0 };
    int bitmap { -1 }, pid { 0 };
};
struct Receipt {
    uint64_t token, context, occurrence, ns;
    int bitmap, compositor;
};
struct Event { uint64_t token, ns, aux; int stage, status; };
struct State {
    std::mutex mutex;
    std::map<void const*, Frame> pending;
    std::map<Key, uint64_t> publish_counts, receipt_counts;
    std::map<uint64_t, std::pair<int, uint64_t>> latest_receipts;
    std::vector<Frame> compositor_frames;
    std::vector<Receipt> receipts;
    std::map<uint64_t, uint64_t> sampled_trace_ids;
    std::vector<Event> events;
    unsigned published_samples { 0 }, capacity_drops { 0 };
    int compositor { 0 };
    uint64_t next_token { 0 };
    std::string dump;
};
State& state() { static State value; return value; }
uint64_t monotonic_ns()
{
    timespec time {};
    clock_gettime(CLOCK_MONOTONIC, &time);
    return static_cast<uint64_t>(time.tv_sec) * 1000000000 + time.tv_nsec;
}
}

uint64_t LadybirdScrollTraceStamp()
{
    if (!OH_HiTrace_IsTraceEnabled()) return 0;
    static std::atomic<uint64_t> previous { 0 };
    uint64_t stamp = monotonic_ns();
    auto last = previous.load(std::memory_order_relaxed);
    do {
        if (stamp <= last) stamp = last + 1;
    } while (!previous.compare_exchange_weak(last, stamp, std::memory_order_relaxed));
    return stamp;
}
void LadybirdScrollTrace(unsigned stage, uint64_t context, uint64_t related, uint64_t identity)
{
    identity &= ~ohos_frame_flags_mask;
    if (!identity || !OH_HiTrace_IsTraceEnabled()) return;
    char name[112];
    snprintf(name, sizeof(name), "LB12/%u/%llu/%llu", stage,
        static_cast<unsigned long long>(context), static_cast<unsigned long long>(related));
    OH_HiTrace_CountTrace(name, static_cast<int64_t>(identity));
}

bool LadybirdConfigureFrameTimeline(bool enabled, uint64_t start)
{
    if ((enabled && (!start || !LadybirdPaintingMetricsEnabled())) || (!enabled && start)) return false;
    int expected = -1;
    if (!configured.compare_exchange_strong(expected, enabled ? 1 : 0))
        return expected == (enabled ? 1 : 0) && warmup_end.load() == start;
    warmup_end.store(start);
    return true;
}
bool LadybirdFrameTimelineEnabled() { return configured.load() == 1; }
uint64_t LadybirdFrameTimelineWarmupEnd() { return warmup_end.load(); }
uint64_t LadybirdFrameTimelineNow() { return LadybirdFrameTimelineEnabled() ? monotonic_ns() : 0; }

void LadybirdFrameTimelineRegister(void const* identity, uint64_t context, int bitmap, uint64_t begin)
{
    if (!LadybirdFrameTimelineEnabled() || !begin) return;
    auto& s = state();
    std::lock_guard lock(s.mutex);
    if (s.pending.size() >= 512) { ++s.capacity_drops; return; }
    s.pending[identity] = Frame { context, 0, begin, monotonic_ns(), 0, 0, bitmap, getpid() };
}
void LadybirdFrameTimelineSubmitted(void const* identity)
{
    if (!LadybirdFrameTimelineEnabled()) return;
    auto& s = state(); std::lock_guard lock(s.mutex);
    if (auto frame = s.pending.find(identity); frame != s.pending.end()) frame->second.submitted = monotonic_ns();
}
void LadybirdFrameTimelineDiscard(void const* identity)
{
    if (!LadybirdFrameTimelineEnabled()) return;
    auto& s = state(); std::lock_guard lock(s.mutex); s.pending.erase(identity);
}
void LadybirdFrameTimelinePublish(void const* identity)
{
    if (!LadybirdFrameTimelineEnabled()) return;
    Frame frame;
    {
        auto& s = state(); std::lock_guard lock(s.mutex);
        auto found = s.pending.find(identity);
        if (found == s.pending.end()) return;
        frame = found->second; s.pending.erase(found);
        Key key { frame.context, frame.bitmap };
        if (!s.publish_counts.contains(key) && s.publish_counts.size() >= 2048) { ++s.capacity_drops; return; }
        frame.occurrence = ++s.publish_counts[key];
        frame.published = monotonic_ns();
        if (frame.published < warmup_end.load() || frame.occurrence % sample_stride || s.published_samples >= sample_limit) return;
        ++s.published_samples;
    }
    char text[512] {};
    snprintf(text, sizeof(text), "FrameTimeline context=%llu bitmap=%d occurrence=%llu beginNs=%llu preparedNs=%llu submittedNs=%llu publishNs=%llu",
        static_cast<unsigned long long>(frame.context), frame.bitmap, static_cast<unsigned long long>(frame.occurrence),
        static_cast<unsigned long long>(frame.begin), static_cast<unsigned long long>(frame.prepared),
        static_cast<unsigned long long>(frame.submitted), static_cast<unsigned long long>(frame.published));
    LadybirdReportPaintingDiagnostic(text);
}
void LadybirdFrameTimelineNewCompositor(int pid)
{
    if (!LadybirdFrameTimelineEnabled()) return;
    auto& s = state(); std::lock_guard lock(s.mutex);
    s.compositor = pid; s.receipt_counts.clear(); s.latest_receipts.clear();
}
void LadybirdFrameTimelineResetReceipts()
{
    if (!LadybirdFrameTimelineEnabled()) return;
    auto& s = state(); std::lock_guard lock(s.mutex); s.receipt_counts.clear(); s.latest_receipts.clear();
}
void LadybirdFrameTimelineReceipt(uint64_t context, int bitmap, uint64_t frame_id)
{
    current_frame = { context, frame_id, bitmap };
    LadybirdScrollTrace(1, context, static_cast<uint64_t>(bitmap), frame_id);
    if (!LadybirdFrameTimelineEnabled()) return;
    auto& s = state(); std::lock_guard lock(s.mutex);
    Key key { context, bitmap };
    if (!s.receipt_counts.contains(key) && s.receipt_counts.size() >= 2048) { ++s.capacity_drops; return; }
    auto occurrence = ++s.receipt_counts[key];
    uint64_t token = 0, ns = monotonic_ns();
    if (ns >= warmup_end.load() && occurrence % sample_stride == 0 && s.receipts.size() < sample_limit) {
        token = ++s.next_token;
        if (auto clean_id = frame_id & ~ohos_frame_flags_mask) s.sampled_trace_ids.emplace(token, clean_id);
        s.receipts.push_back({ token, context, occurrence, ns, bitmap, s.compositor });
        s.events.push_back({ token, ns, 0, 1, 0 });
    }
    s.latest_receipts[context] = { bitmap, token };
}
uint64_t LadybirdScrollCurrentId(int bitmap)
{
    return current_frame.bitmap == bitmap ? current_frame.identity : 0;
}
bool LadybirdScrollCurrentDirect(uint64_t page, int bitmap)
{
    return current_frame.context == page && current_frame.bitmap == bitmap
        && (current_frame.identity & ohos_direct_present_bit) != 0;
}
bool LadybirdScrollCurrentFlingActive(uint64_t page, int bitmap)
{
    return current_frame.context == page && current_frame.bitmap == bitmap
        && (current_frame.identity & ohos_compositor_fling_bit) != 0;
}
void LadybirdScrollQtReceipt(uint64_t page, int bitmap, uint64_t identity)
{
    current_frame = { page, identity, bitmap };
    LadybirdScrollTrace(29, page, static_cast<uint64_t>(bitmap), identity);
}
uint64_t LadybirdFrameTimelineToken(uint64_t context, int bitmap)
{
    if (LadybirdFrameTimelineEnabled()) {
        auto& s = state(); std::lock_guard lock(s.mutex);
        auto found = s.latest_receipts.find(context);
        if (found != s.latest_receipts.end() && found->second.first == bitmap && found->second.second)
            return found->second.second;
    }
    auto clean_id = current_frame.identity & ~ohos_frame_flags_mask;
    return current_frame.context == context && current_frame.bitmap == bitmap && clean_id
        ? trace_bit | clean_id : 0;
}
void LadybirdFrameTimelineEvent(uint64_t token, int stage, uint64_t ns, uint64_t aux, int status)
{
    if (token & trace_bit) {
        LadybirdScrollTrace(stage, status, aux, token & ~trace_bit);
        return;
    }
    if (!LadybirdFrameTimelineEnabled() || !token || !ns || stage < 2 || stage > 14) return;
    auto& s = state(); std::lock_guard lock(s.mutex);
    if (auto found = s.sampled_trace_ids.find(token); found != s.sampled_trace_ids.end())
        LadybirdScrollTrace(stage, status, aux, found->second);
    if (stage > 12) return;
    if (s.events.size() >= 4096) { ++s.capacity_drops; return; }
    if (token > s.next_token) { ++s.capacity_drops; return; }
    s.events.push_back({ token, ns, aux, stage, status });
}
void LadybirdFrameTimelineIngest(int pid, char const* text)
{
    if (!LadybirdFrameTimelineEnabled() || !text) return;
    unsigned long long context, occurrence, begin, prepared, submitted, published;
    int bitmap = -1, consumed = 0;
    if (sscanf(text, "FrameTimeline context=%llu bitmap=%d occurrence=%llu beginNs=%llu preparedNs=%llu submittedNs=%llu publishNs=%llu%n",
            &context, &bitmap, &occurrence, &begin, &prepared, &submitted, &published, &consumed) != 7 || text[consumed] != '\0') return;
    if (bitmap < 0 || !occurrence || !begin || prepared < begin || submitted < prepared || published < submitted) return;
    auto& s = state(); std::lock_guard lock(s.mutex);
    if (s.compositor_frames.size() >= 256) { ++s.capacity_drops; return; }
    s.compositor_frames.push_back(Frame { context, occurrence, begin, prepared, submitted, published, bitmap, pid });
}
char const* LadybirdFrameTimelineDump()
{
    if (!LadybirdFrameTimelineEnabled()) return nullptr;
    auto& s = state(); std::lock_guard lock(s.mutex);
    std::string out;
    char text[768] {};
    snprintf(text, sizeof(text), "{\"schemaVersion\":1,\"pid\":%d,\"enabled\":true,\"clock\":\"CLOCK_MONOTONIC\",\"warmupEndNs\":%llu,\"sampleStride\":%u,\"sampleLimit\":%u,\"capacityDrops\":%u,\"compositorFrames\":[",
        getpid(), static_cast<unsigned long long>(warmup_end.load()), sample_stride, sample_limit, s.capacity_drops);
    out += text;
    bool first = true;
    for (auto const& f : s.compositor_frames) {
        if (!first) out += ','; first = false;
        snprintf(text, sizeof(text), "{\"context\":%llu,\"bitmap\":%d,\"occurrence\":%llu,\"beginNs\":%llu,\"preparedNs\":%llu,\"submittedNs\":%llu,\"publishNs\":%llu,\"compositorPid\":%d}",
            static_cast<unsigned long long>(f.context), f.bitmap, static_cast<unsigned long long>(f.occurrence),
            static_cast<unsigned long long>(f.begin), static_cast<unsigned long long>(f.prepared), static_cast<unsigned long long>(f.submitted), static_cast<unsigned long long>(f.published), f.pid);
        out += text;
    }
    out += "],\"receipts\":["; first = true;
    for (auto const& f : s.receipts) {
        if (!first) out += ','; first = false;
        snprintf(text, sizeof(text), "{\"token\":%llu,\"context\":%llu,\"bitmap\":%d,\"occurrence\":%llu,\"receiptNs\":%llu,\"compositorPid\":%d}",
            static_cast<unsigned long long>(f.token), static_cast<unsigned long long>(f.context), f.bitmap, static_cast<unsigned long long>(f.occurrence), static_cast<unsigned long long>(f.ns), f.compositor);
        out += text;
    }
    out += "],\"events\":["; first = true;
    for (auto const& f : s.events) {
        if (!first) out += ','; first = false;
        snprintf(text, sizeof(text), "{\"token\":%llu,\"stage\":%d,\"ns\":%llu,\"aux\":%llu,\"status\":%d}",
            static_cast<unsigned long long>(f.token), f.stage, static_cast<unsigned long long>(f.ns), static_cast<unsigned long long>(f.aux), f.status);
        out += text;
    }
    out += "]}"; s.dump = std::move(out); return s.dump.c_str();
}
}
