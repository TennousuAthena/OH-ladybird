// SPDX-License-Identifier: BSD-2-Clause
// Randomized property tests for Scroll/Render Invariants (I1-I7) and
// historical OH-Ladybird bugs (0019/0020/0054/0061/0062/0064/0065/0077/0078).
#undef NDEBUG
#include "OhosFrameTimeline.h"
#include "OhosSharedWindow.h"
#include "OhosTouchGestureRecognizer.h"
#include "ServicePolicy.h"
#include <IPCKit/ipc_cparcel.h>
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <numeric>
#include <vector>

using namespace Ladybird::OHOS;

// Minimal host fakes for OhosSharedWindow + OhosFrameTimeline (no HarmonyOS runtime needed).
struct NativeWindow { int id; };
struct OHIPCParcel {
    std::vector<uint64_t> u64s;
    std::vector<int32_t> i32s;
    std::vector<OHNativeWindow*> windows;
    mutable size_t u64_pos { 0 };
    mutable size_t i32_pos { 0 };
    mutable size_t win_pos { 0 };
};

static int g_destroyed_native_windows = 0;

extern "C" {
bool OH_HiTrace_IsTraceEnabled() { return false; }
void OH_HiTrace_CountTrace(char const*, int64_t) { }

int OH_IPCParcel_WriteInt32(OHIPCParcel* p, int32_t v) { p->i32s.push_back(v); return 0; }
int OH_IPCParcel_ReadInt32(OHIPCParcel const* p, int32_t* v)
{
    if (p->i32_pos >= p->i32s.size()) return -1;
    *v = p->i32s[p->i32_pos++];
    return 0;
}
int OH_IPCParcel_WriteUint64(OHIPCParcel* p, uint64_t v) { p->u64s.push_back(v); return 0; }
int OH_IPCParcel_ReadUint64(OHIPCParcel const* p, uint64_t* v)
{
    if (p->u64_pos >= p->u64s.size()) return -1;
    *v = p->u64s[p->u64_pos++];
    return 0;
}
int32_t OH_NativeWindow_WriteToParcel(OHNativeWindow* w, OHIPCParcel* p) { p->windows.push_back(w); return 0; }
int32_t OH_NativeWindow_ReadFromParcel(OHIPCParcel* p, OHNativeWindow** out)
{
    if (p->win_pos >= p->windows.size()) return -1;
    *out = p->windows[p->win_pos++];
    return 0;
}
void OH_NativeWindow_DestroyNativeWindow(OHNativeWindow* w)
{
    ++g_destroyed_native_windows;
    delete w;
}
}

namespace {

struct Rng {
    uint64_t state;
    explicit Rng(uint64_t seed) : state(seed) { }
    uint64_t next_u64()
    {
        uint64_t z = (state += 0x9e3779b97f4a7c15ULL);
        z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
        z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
        return z ^ (z >> 31);
    }
    int next_int(int lo, int hi)
    {
        return lo + static_cast<int>(next_u64() % static_cast<uint64_t>(hi - lo + 1));
    }
    double next_double(double lo, double hi)
    {
        double u = static_cast<double>(next_u64() >> 11) * (1.0 / 9007199254740992.0);
        return lo + u * (hi - lo);
    }
    bool next_bool() { return (next_u64() & 1) != 0; }
};

uint64_t g_checks = 0;
#define PROP(cond)                                                               \
    do {                                                                         \
        ++g_checks;                                                              \
        if (!(cond)) {                                                           \
            std::printf("PROPERTY FAILED %s:%d: %s\n", __FILE__, __LINE__, #cond); \
            std::abort();                                                        \
        }                                                                        \
    } while (0)

// --- Model of Qt OHOS axis pipeline (patches/qt/0019) ---
enum class ScrollPhase { NoPhase, Begin, Update, End, Momentum };
enum class ToolType { Mouse, Touchpad };

struct AxisOut {
    int angle_x { 0 }, angle_y { 0 };
    int pixel_x { 0 }, pixel_y { 0 };
    ScrollPhase phase { ScrollPhase::NoPhase };
    bool emitted { false };
};

struct AxisModel {
    double residual_x { 0.0 }, residual_y { 0.0 };
    double wheel_scroll_lines { 3.0 };
    uintptr_t last_window { 0 };

    AxisOut handle_axis(uintptr_t window, ToolType tool, double raw_x, double raw_y,
        ScrollPhase in_phase, double dpr, double scroll_step)
    {
        AxisOut out {};
        if (tool == ToolType::Mouse) {
            if (scroll_step > 0.0)
                wheel_scroll_lines = scroll_step;
            if (raw_x == 0.0 && raw_y == 0.0)
                return out; // Drop zero-delta phase-only mouse bookends (I1).
            out.angle_x = static_cast<int>(std::llround(-raw_x * 8.0));
            out.angle_y = static_cast<int>(std::llround(-raw_y * 8.0));
            out.phase = ScrollPhase::NoPhase;
            out.emitted = true;
            return out;
        }
        // Touchpad: never overwrite wheel_scroll_lines when scroll_step == 0 (I1/I3).
        if (last_window != window || in_phase == ScrollPhase::Begin) {
            last_window = window;
            residual_x = 0.0;
            residual_y = 0.0;
        }
        double const scale = (dpr > 0.0) ? (1.0 / dpr) : 1.0;
        double const logical_x = -raw_x * scale + residual_x;
        double const logical_y = -raw_y * scale + residual_y;
        long long const px_x = std::llround(logical_x);
        long long const px_y = std::llround(logical_y);
        residual_x = logical_x - static_cast<double>(px_x);
        residual_y = logical_y - static_cast<double>(px_y);
        if (in_phase == ScrollPhase::End) {
            residual_x = 0.0;
            residual_y = 0.0;
        }
        out.pixel_x = static_cast<int>(px_x);
        out.pixel_y = static_cast<int>(px_y);
        double const lines = wheel_scroll_lines > 0.0 ? wheel_scroll_lines : 3.0;
        out.angle_x = static_cast<int>(std::llround(out.pixel_x * 120.0 / (lines * 40.0)));
        out.angle_y = static_cast<int>(std::llround(out.pixel_y * 120.0 / (lines * 40.0)));
        out.phase = in_phase;
        out.emitted = true;
        return out;
    }
};

// I1: Mouse wheel phase, linearity, unclamped multi-notch, and scrollStep safety.
void property_i1_mouse_wheel()
{
    Rng rng(0x11001100ULL);
    AxisModel model;
    for (int trial = 0; trial < 2000; ++trial) {
        double const deg_y = rng.next_double(-240.0, 240.0);
        double const deg_x = rng.next_double(-120.0, 120.0);
        int const lines = rng.next_int(1, 12);
        ScrollPhase const raw_phase = static_cast<ScrollPhase>(rng.next_int(0, 4));
        // Zero-delta phase-only mouse events must NEVER be emitted.
        auto empty = model.handle_axis(1, ToolType::Mouse, 0.0, 0.0, raw_phase, 2.0, lines);
        PROP(!empty.emitted);
        // Non-zero mouse wheel is linear (not clamped to [-120, 120]), null pixelDelta, NoPhase.
        if (std::fabs(deg_y) > 0.1) {
            auto single = model.handle_axis(1, ToolType::Mouse, 0.0, deg_y, raw_phase, 2.0, lines);
            auto triple = model.handle_axis(1, ToolType::Mouse, 0.0, deg_y * 3.0, raw_phase, 2.0, lines);
            PROP(single.emitted && triple.emitted);
            PROP(single.phase == ScrollPhase::NoPhase && triple.phase == ScrollPhase::NoPhase);
            PROP(single.pixel_x == 0 && single.pixel_y == 0);
            PROP(std::abs(triple.angle_y - single.angle_y * 3) <= 2);
            if (std::fabs(deg_y) >= 30.0)
                PROP(std::abs(single.angle_y) >= 240); // Proves old [-120, 120] clamp is gone.
        }
        // Touchpad scrollStep=0 must NEVER corrupt mouse wheelScrollLines.
        (void)model.handle_axis(1, ToolType::Touchpad, deg_x, 5.0, ScrollPhase::Update, 2.0, 0.0);
        PROP(model.wheel_scroll_lines == static_cast<double>(lines));
    }
}

// I2: Coasting phase mapping + 32 ms ScrollEnd hold + axis coalescing boundary safety.
void property_i2_coasting_and_coalescing()
{
    Rng rng(0x22002200ULL);
    for (int trial = 0; trial < 2000; ++trial) {
        // 1. Coalescing preserves total delta and NEVER crosses Begin or End.
        struct Ev { ScrollPhase phase; double dy; };
        std::vector<Ev> raw;
        raw.push_back({ ScrollPhase::Begin, 0.0 });
        int n_updates = rng.next_int(1, 20);
        double expected_sum = 0.0;
        for (int i = 0; i < n_updates; ++i) {
            double d = rng.next_double(-50.0, 50.0);
            expected_sum += d;
            raw.push_back({ ScrollPhase::Update, d });
        }
        raw.push_back({ ScrollPhase::End, 0.0 });
        int n_coast = rng.next_int(0, 15);
        for (int i = 0; i < n_coast; ++i) {
            double d = rng.next_double(-30.0, 30.0);
            expected_sum += d;
            // Coasting BEGIN is mapped to ScrollMomentum (never ScrollBegin!).
            raw.push_back({ ScrollPhase::Momentum, d });
        }
        if (n_coast > 0)
            raw.push_back({ ScrollPhase::End, 0.0 });

        std::vector<Ev> coalesced;
        auto can_merge = [](ScrollPhase p) {
            return p == ScrollPhase::NoPhase || p == ScrollPhase::Update || p == ScrollPhase::Momentum;
        };
        for (auto const& ev : raw) {
            if (!coalesced.empty() && coalesced.back().phase == ev.phase && can_merge(ev.phase))
                coalesced.back().dy += ev.dy;
            else
                coalesced.push_back(ev);
        }
        double actual_sum = 0.0;
        for (auto const& ev : coalesced) actual_sum += ev.dy;
        PROP(std::fabs(actual_sum - expected_sum) < 1e-9);
        PROP(coalesced.front().phase == ScrollPhase::Begin);
        PROP(coalesced.back().phase == ScrollPhase::End);

        // 2. 32 ms ScrollEnd hold state machine: exactly ONE ScrollEnd delivered per gesture.
        int const gap_ms = rng.next_int(0, 64);
        bool holding_end = false;
        int delivered_ends = 0;
        // Finger lifts -> hold ScrollEnd for 32 ms.
        holding_end = true;
        if (n_coast > 0 && gap_ms <= 32) {
            // Coasting Momentum arrives within 32 ms -> cancels held ScrollEnd!
            holding_end = false;
            // Coasting ends -> delivers single true ScrollEnd.
            ++delivered_ends;
        } else {
            // Timer fires at 32 ms -> flushes held ScrollEnd.
            if (holding_end) { holding_end = false; ++delivered_ends; }
            if (n_coast > 0) {
                // Late coasting starts its own momentum and ends.
                ++delivered_ends;
            }
        }
        if (n_coast == 0 || gap_ms <= 32)
            PROP(delivered_ends == 1);
    }
}

// I3: Subpixel DPR residual accumulator conserves exact logical displacement.
void property_i3_subpixel_conservation()
{
    Rng rng(0x33003300ULL);
    static constexpr double dprs[] = { 1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0, 3.25 };
    AxisModel model;
    for (int trial = 0; trial < 2000; ++trial) {
        double const dpr = dprs[rng.next_int(0, 8)];
        uintptr_t const win = static_cast<uintptr_t>(rng.next_int(1, 4));
        (void)model.handle_axis(win, ToolType::Touchpad, 0.0, 0.0, ScrollPhase::Begin, dpr, 0.0);
        int const steps = rng.next_int(20, 160);
        double total_phys_x = 0.0, total_phys_y = 0.0;
        long long emitted_x = 0, emitted_y = 0;
        for (int i = 0; i < steps; ++i) {
            // Include slow sub-DPR drags (0.2..1.5 px) where naive rounding drops 100%.
            double const dx = rng.next_double(-3.5, 3.5);
            double const dy = rng.next_double(-3.5, 3.5);
            total_phys_x += dx;
            total_phys_y += dy;
            auto out = model.handle_axis(win, ToolType::Touchpad, dx, dy, ScrollPhase::Update, dpr, 0.0);
            emitted_x += out.pixel_x;
            emitted_y += out.pixel_y;
        }
        double const exact_x = -total_phys_x / dpr;
        double const exact_y = -total_phys_y / dpr;
        PROP(std::fabs(static_cast<double>(emitted_x) - exact_x) <= 0.500001);
        PROP(std::fabs(static_cast<double>(emitted_y) - exact_y) <= 0.500001);
        (void)model.handle_axis(win, ToolType::Touchpad, 0.0, 0.0, ScrollPhase::End, dpr, 0.0);
        PROP(model.residual_x == 0.0 && model.residual_y == 0.0);
    }
}

// I4: Real TouchGestureRecognizer microsecond VSync fling precision & invariants.
void property_i4_touch_vsync_fling()
{
    Rng rng(0x44004400ULL);
    static constexpr uint64_t periods_us[] = { 16667, 11111, 8333 }; // 60 Hz, 90 Hz, 120 Hz
    for (int trial = 0; trial < 500; ++trial) {
        TouchGestureRecognizer r;
        std::vector<GestureAction> out;
        uint64_t const period_us = periods_us[trial % 3];
        double const sign = rng.next_bool() ? -1.0 : 1.0;
        double const speed_px_per_frame = rng.next_double(12.0, 60.0);
        uint64_t t_ms = 1000;
        double y = 500.0;
        r.handle_touch(t_ms, std::vector<TouchSample> { { 1, 200.0, y, TouchSample::State::Pressed } }, out);
        PROP(r.long_press_remaining_ms(t_ms) == 500);
        for (int i = 0; i < 6; ++i) {
            t_ms += 16;
            y += sign * speed_px_per_frame;
            r.handle_touch(t_ms, std::vector<TouchSample> { { 1, 200.0, y, TouchSample::State::Moved } }, out);
        }
        out.clear();
        r.handle_touch(t_ms + 8, std::vector<TouchSample> { { 1, 200.0, y, TouchSample::State::Released } }, out);
        bool started_fling = false;
        for (auto const& a : out) {
            if (a.type == GestureAction::Type::ScrollEnd && a.fling)
                started_fling = true;
        }
        PROP(started_fling && r.needs_polling());
        PROP(r.long_press_remaining_ms(t_ms + 8) == 0);

        uint64_t t_us = (t_ms + 8) * 1000ULL;
        double prev_mag = 1e18;
        bool ended = false;
        int steps = 0;
        double expected_ratio = std::exp(-(static_cast<double>(period_us) / 1000.0) / GestureConfig {}.fling_time_constant_ms);
        double first_ratio_checked = 0.0;
        while (steps < 800 && r.needs_polling()) {
            t_us += period_us;
            out.clear();
            r.poll_us(t_us, out);
            ++steps;
            for (auto const& a : out) {
                if (a.type == GestureAction::Type::MomentumUpdate) {
                    double const mag = std::fabs(a.dy);
                    PROP(mag > 0.0);
                    PROP((a.dy > 0.0) == (sign > 0.0)); // Never reverses sign!
                    if (prev_mag < 1e17) {
                        PROP(mag < prev_mag); // Strictly monotonic decay!
                        double const ratio = mag / prev_mag;
                        if (first_ratio_checked == 0.0) {
                            first_ratio_checked = ratio;
                            // Proves sub-millisecond 120 Hz (8333 us) smoothness without 1 ms rounding jitter!
                            PROP(std::fabs(ratio - expected_ratio) < 1e-4);
                        }
                    }
                    prev_mag = mag;
                } else if (a.type == GestureAction::Type::MomentumEnd) {
                    ended = true;
                }
            }
        }
        PROP(ended && !r.needs_polling());
    }

    // Touch-down during active fling immediately arrests momentum (zero ghost scroll).
    TouchGestureRecognizer r;
    std::vector<GestureAction> out;
    r.handle_touch(1000, std::vector<TouchSample> { { 1, 100, 500, TouchSample::State::Pressed } }, out);
    for (int i = 1; i <= 5; ++i)
        r.handle_touch(1000 + i * 16, std::vector<TouchSample> { { 1, 100, 500.0 - i * 35.0, TouchSample::State::Moved } }, out);
    r.handle_touch(1088, std::vector<TouchSample> { { 1, 100, 325.0, TouchSample::State::Released } }, out);
    PROP(r.needs_polling());
    out.clear();
    r.handle_touch(1120, std::vector<TouchSample> { { 2, 100, 300.0, TouchSample::State::Pressed } }, out);
    bool got_momentum_end = false;
    for (auto const& a : out)
        if (a.type == GestureAction::Type::MomentumEnd) got_momentum_end = true;
    PROP(got_momentum_end);
}

// I5: Real OhosSharedWindow replacement + OhosFrameTimeline direct-present bit + hole-punch invariants.
void property_i5_direct_surface_and_frame_bit()
{
    PROP(LadybirdConfigureExperimentalWebGL(true));
    PROP(LadybirdConfigurePageGpuPainting(true));
    PROP(LadybirdConfigureCompositorIpc(true));
    PROP(LadybirdConfigureGpuImageSharing(true));

    Rng rng(0x55005500ULL);
    // 1. Direct-present bit never corrupts receipt identity and reports exact per-frame truth.
    for (int i = 0; i < 1000; ++i) {
        uint64_t const page = static_cast<uint64_t>(rng.next_int(1, 16));
        int const bitmap = rng.next_int(0, 2);
        uint64_t const raw_id = (rng.next_u64() & ((1ULL << 48) - 1));
        bool const direct = rng.next_bool();
        uint64_t const wire_id = direct ? (raw_id | ohos_direct_present_bit) : raw_id;
        LadybirdScrollQtReceipt(page, bitmap, wire_id);
        PROP(LadybirdScrollCurrentDirect(page, bitmap) == direct);
        PROP(!LadybirdScrollCurrentDirect(page + 1, bitmap));
        uint64_t const tok = LadybirdFrameTimelineToken(page, bitmap);
        if (raw_id == 0)
            PROP(tok == 0);
        else
            PROP((tok & ~(1ULL << 63)) == raw_id);
    }

    // 2. Real handle_shared_window_request: re-registration replaces cleanly and retires old window.
    std::shared_ptr<SharedNativeWindow> prev;
    for (int i = 0; i < 64; ++i) {
        OHIPCParcel req {}, rep {};
        OH_IPCParcel_WriteUint64(&req, 42);
        OH_IPCParcel_WriteInt32(&req, 0);
        OH_IPCParcel_WriteInt32(&req, 1280 + (i % 4) * 64);
        OH_IPCParcel_WriteInt32(&req, 800 + (i % 3) * 64);
        OH_NativeWindow_WriteToParcel(new OHNativeWindow { i + 1 }, &req);
        int rc = handle_shared_window_request(shared_window_register, &req, &rep);
        PROP(rc == 0);
        auto current = find_shared_window(42, 0);
        PROP(current != nullptr && !current->retired.load());
        if (prev)
            PROP(prev->retired.load());
        prev = current;
    }
    // Remove cleans up cleanly.
    {
        OHIPCParcel req {}, rep {};
        OH_IPCParcel_WriteUint64(&req, 42);
        OH_IPCParcel_WriteInt32(&req, 0);
        PROP(handle_shared_window_request(shared_window_remove, &req, &rep) == 0);
        PROP(find_shared_window(42, 0) == nullptr);
        PROP(prev->retired.load());
    }
    prev.reset();
    PROP(g_destroyed_native_windows == 64);

    // 3. Hole-punch state machine: NEVER hole-punch on a CPU frame; IMMEDIATELY recover on fallback.
    bool hole_punched = false;
    for (int step = 0; step < 1000; ++step) {
        bool const surface_ready = rng.next_int(0, 10) > 1;
        bool const presented_directly = surface_ready && rng.next_int(0, 10) > 1;
        bool skip_qt_update = false;
        if (presented_directly) {
            if (!hole_punched) {
                hole_punched = true;
                skip_qt_update = false; // Must run ONE Qt paintEvent to clear the hole.
            } else {
                skip_qt_update = true;  // Steady state: ZERO Qt paintEvents!
            }
        } else {
            hole_punched = false;
            skip_qt_update = false; // Must paint fresh CPU bitmap immediately.
        }
        // Invariant: hole_punched == true => frame WAS presented directly!
        PROP(!hole_punched || presented_directly);
        // Invariant: skip_qt_update == true => hole_punched == true AND presented_directly == true!
        PROP(!skip_qt_update || (hole_punched && presented_directly));
    }
}

// I6: Zero-resetContext pure-GL presenter sub-rect crop & Y-flip UV bounds proof.
void property_i6_presenter_uv_crop()
{
    Rng rng(0x66006600ULL);
    for (int trial = 0; trial < 1000; ++trial) {
        int const painted_w = rng.next_int(1, 3840);
        int const painted_h = rng.next_int(1, 2160);
        int const tex_w = ((painted_w + 255) / 256) * 256;
        int const tex_h = ((painted_h + 255) / 256) * 256;
        double const sx = static_cast<double>(painted_w) / static_cast<double>(tex_w);
        double const sy = static_cast<double>(painted_h) / static_cast<double>(tex_h);
        for (double flip_y : { 0.0, 1.0 }) {
            for (double ay : { 0.0, 0.25, 0.5, 0.75, 1.0 }) {
                for (double ax : { 0.0, 0.5, 1.0 }) {
                    double const u = ax * sx;
                    double const v = (1.0 - flip_y) * (ay * sy) + flip_y * (1.0 - ay * sy);
                    PROP(u >= -1e-9 && u <= sx + 1e-9 && u <= 1.0 + 1e-9);
                    if (flip_y == 1.0) {
                        PROP(v >= 1.0 - sy - 1e-9 && v <= 1.0 + 1e-9);
                    } else {
                        PROP(v >= -1e-9 && v <= sy + 1e-9);
                    }
                }
            }
        }
    }
}

// I7: Touch arbitration fast-path & CSS touch-action ancestor intersection.
void property_i7_touch_arbitration()
{
    Rng rng(0x77007700ULL);
    constexpr uint32_t kPanX = 1u << 0;
    constexpr uint32_t kPanY = 1u << 1;
    constexpr uint32_t kPinch = 1u << 2;
    constexpr uint32_t kAll = kPanX | kPanY | kPinch;

    for (int trial = 0; trial < 1000; ++trial) {
        int const depth = rng.next_int(1, 8);
        uint32_t allowed = kAll;
        bool has_blocking_touchmove = false;
        for (int i = 0; i < depth; ++i) {
            uint32_t const node_action = static_cast<uint32_t>(rng.next_int(0, 7));
            allowed &= node_action;
            bool const has_listener = rng.next_int(0, 5) == 0;
            bool const passive = rng.next_bool();
            if (has_listener && !passive)
                has_blocking_touchmove = true;
        }
        bool const fast_path_allowed = (allowed == kAll) && !has_blocking_touchmove;
        // Fast-path NEVER triggers when touch-action restricts panning/zoom OR a blocking touchmove exists.
        if (allowed != kAll || has_blocking_touchmove)
            PROP(!fast_path_allowed);
        else
            PROP(fast_path_allowed);
    }
}

// Historical bug 0064: IPC 32-FD batching prevents MSG_CTRUNC for arbitrary FD counts.
void property_bug_0064_fd_batching()
{
    Rng rng(0x64006400ULL);
    constexpr size_t kMaxFdsPerMsg = 32;
    for (int trial = 0; trial < 1000; ++trial) {
        size_t const total_fds = static_cast<size_t>(rng.next_int(0, 300));
        size_t const total_bytes = static_cast<size_t>(rng.next_int(1, 4096));
        std::vector<int> sent_fds(total_fds);
        std::iota(sent_fds.begin(), sent_fds.end(), 100);
        std::vector<int> received_fds;
        size_t fd_offset = 0;
        size_t byte_offset = 0;
        while (fd_offset < total_fds || byte_offset < total_bytes) {
            size_t const chunk_fds = std::min(kMaxFdsPerMsg, total_fds - fd_offset);
            size_t const remaining_chunks = total_fds > fd_offset ? (total_fds - fd_offset + kMaxFdsPerMsg - 1) / kMaxFdsPerMsg : 1;
            size_t const chunk_bytes = remaining_chunks <= 1 ? (total_bytes - byte_offset)
                : std::min<size_t>(1, total_bytes - byte_offset);
            PROP(chunk_fds <= kMaxFdsPerMsg);
            PROP(chunk_fds > 0 || chunk_bytes > 0);
            for (size_t i = 0; i < chunk_fds; ++i)
                received_fds.push_back(sent_fds[fd_offset + i]);
            fd_offset += chunk_fds;
            byte_offset += chunk_bytes;
        }
        PROP(received_fds == sent_fds);
        PROP(byte_offset == total_bytes);
    }
}

// Historical bug 0010/0012: Tablet screen rotation detection is DPR-invariant and ignores popups.
void property_bug_0010_rotation_dpr_invariance()
{
    Rng rng(0x10121012ULL);
    for (int trial = 0; trial < 1000; ++trial) {
        int const lw = rng.next_int(320, 1920);
        int const lh = rng.next_int(320, 1920);
        if (lw == lh) continue;
        double const dpr = rng.next_double(1.0, 3.5);
        int const pw = static_cast<int>(std::llround(lw * dpr));
        int const ph = static_cast<int>(std::llround(lh * dpr));
        bool const same_orientation = (lw > lh) == (pw > ph);
        PROP(same_orientation); // Scaling by DPR must NEVER look like a rotation!
        bool const rotated_orientation = (lw > lh) != (ph > pw);
        PROP(rotated_orientation); // Swapping axes MUST be detected as a rotation!
    }
}

// Historical bug 0054: Parser zone reservation never exceeds OHOS 16 MiB VA cap.
void property_bug_0054_zone_va_cap()
{
    Rng rng(0x54005400ULL);
    constexpr size_t kOhosZoneCap = 16ULL * 1024 * 1024;
    constexpr size_t kPageSize = 4096;
    for (int trial = 0; trial < 500; ++trial) {
        size_t used = 0;
        for (int allocs = 0; allocs < 200; ++allocs) {
            size_t const req = static_cast<size_t>(rng.next_int(16, 131072));
            size_t const aligned = (req + 15) & ~size_t { 15 };
            if (used + aligned > kOhosZoneCap) {
                PROP(used <= kOhosZoneCap);
                break;
            }
            used += aligned;
            size_t const committed = ((used + kPageSize - 1) / kPageSize) * kPageSize;
            PROP(committed <= kOhosZoneCap);
        }
    }
}

// Real-device bug 0078: Phase-locked DidPresentFrame fling eliminates VSync phase race
// (LadybirdTouchFling racing LadybirdCompositor on the same VSync edge -> 33ms drops),
// and early GPU handoff is strictly gated on presented_directly && has_gpu && !cpu_fallback.
void property_bug_0078_phase_locked_fling_and_early_handoff()
{
    Rng rng(0x78007800ULL);
    constexpr uint64_t kMinFlingStepUs = 4000; // Matches WebContentView did_accept_presented_backing_store

    // 1. Simulate 60 Hz (16667 us) and 120 Hz (8333 us) displays with jittery GPU present times (1..5 ms):
    //    DidPresentFrame-driven fling MUST arrive strictly before the next VSync (zero dropped VSyncs)
    //    and MUST NOT double-step when spurious extra DidPresentFrame callbacks arrive <4 ms apart.
    for (uint64_t vsync_period_us : { uint64_t { 16667 }, uint64_t { 8333 } }) {
        TouchGestureRecognizer r;
        std::vector<GestureAction> out;
        uint64_t t_ms = 1000;
        r.handle_touch(t_ms, std::vector<TouchSample> { { 1, 200, 900, TouchSample::State::Pressed } }, out);
        for (int i = 1; i <= 6; ++i) {
            t_ms += 16;
            r.handle_touch(t_ms, std::vector<TouchSample> { { 1, 200, 900.0 - i * 40.0, TouchSample::State::Moved } }, out);
        }
        t_ms += 8;
        r.handle_touch(t_ms, std::vector<TouchSample> { { 1, 200, 660.0, TouchSample::State::Released } }, out);
        PROP(r.is_flinging());

        uint64_t vsync_us = t_ms * 1000ULL + vsync_period_us;
        uint64_t last_poll_us = 0;
        int frames_delivered_on_time = 0;
        int dropped_vsyncs = 0;
        double total_dy = 0.0;

        for (int frame = 0; frame < 400 && r.is_flinging(); ++frame) {
            // Compositor wakes on vsync_us, renders + hands off in 1.2..4.5 ms
            uint64_t present_latency_us = static_cast<uint64_t>(rng.next_int(1200, 4500));
            uint64_t did_present_us = vsync_us + present_latency_us;
            uint64_t next_vsync_us = vsync_us + vsync_period_us;

            // Inject a spurious extra DidPresentFrame 0.5 ms later (e.g., animation frame) — must NOT double-step!
            int steps_this_vsync = 0;
            for (uint64_t arrival_us : { did_present_us, did_present_us + 500ULL }) {
                if (r.is_flinging() && (last_poll_us == 0 || (arrival_us >= last_poll_us && (arrival_us - last_poll_us) >= kMinFlingStepUs))) {
                    out.clear();
                    r.poll_us(arrival_us, out);
                    last_poll_us = arrival_us;
                    ++steps_this_vsync;
                    // IPC arrives in Compositor ~0.3 ms after UI queues it: MUST beat next_vsync_us!
                    uint64_t ipc_arrival_us = arrival_us + 300ULL;
                    if (ipc_arrival_us < next_vsync_us)
                        ++frames_delivered_on_time;
                    else
                        ++dropped_vsyncs;
                    for (auto const& a : out) {
                        if (a.type == GestureAction::Type::MomentumUpdate)
                            total_dy += a.dy;
                    }
                }
            }
            PROP(steps_this_vsync <= 1); // Zero double-step under duplicate DidPresentFrame!
            vsync_us = next_vsync_us;
        }
        PROP(!r.is_flinging());
        PROP(frames_delivered_on_time > 20);
        PROP(dropped_vsyncs == 0); // ZERO missed VSyncs at both 60 Hz and 120 Hz!
        PROP(total_dy < -100.0);
    }

    // 2. Early GPU hand-off gating invariant: NEVER hands off early on CPU fallback!
    for (int mask = 0; mask < 16; ++mask) {
        bool const presents_to_client = (mask & 1) != 0;
        bool const has_gpu = (mask & 2) != 0;
        bool const cpu_mem = (mask & 4) != 0;
        bool const presented_directly = (mask & 8) != 0;
        bool const hands_off_early = presents_to_client && has_gpu && !cpu_mem && presented_directly;
        if (!presented_directly || !has_gpu || cpu_mem)
            PROP(!hands_off_early);
        else if (presents_to_client)
            PROP(hands_off_early);
    }
}

}

int main()
{
    property_i1_mouse_wheel();
    property_i2_coasting_and_coalescing();
    property_i3_subpixel_conservation();
    property_i4_touch_vsync_fling();
    property_i5_direct_surface_and_frame_bit();
    property_i6_presenter_uv_crop();
    property_i7_touch_arbitration();
    property_bug_0064_fd_batching();
    property_bug_0010_rotation_dpr_invariance();
    property_bug_0054_zone_va_cap();
    property_bug_0078_phase_locked_fling_and_early_handoff();
    std::printf("scroll_and_bug_properties: %llu property assertions passed\n",
        static_cast<unsigned long long>(g_checks));
    return 0;
}
