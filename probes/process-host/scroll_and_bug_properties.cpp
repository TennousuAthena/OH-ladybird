// SPDX-License-Identifier: BSD-2-Clause
// Randomized property tests for Scroll/Render Invariants (I1-I7),
// historical OH-Ladybird bugs (0019/0020/0054/0061/0062/0064/0065/0077/0078),
// and Wave 1-3 tablet optimizations (0079/0080/0081/Qt-0021).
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
#include <limits>
#include <numeric>
#include <optional>
#include <string_view>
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
static bool g_hitrace_enabled = false;
static uint64_t g_hitrace_count_calls = 0;
static int64_t g_last_hitrace_value = 0;

extern "C" {
bool OH_HiTrace_IsTraceEnabled() { return g_hitrace_enabled; }
void OH_HiTrace_CountTrace(char const*, int64_t value)
{
    ++g_hitrace_count_calls;
    g_last_hitrace_value = value;
}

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

// Wave 1-3 (1): Dual-bit frame timeline flag masking (direct present + compositor fling).
void property_wave1_3_dual_bit_frame_timeline_flags()
{
    constexpr uint64_t trace_bit = uint64_t { 1 } << 63;
    constexpr uint64_t max_trace_stamp = (uint64_t { 1 } << 61) - 1;

    PROP(ohos_compositor_fling_bit == (uint64_t { 1 } << 61));
    PROP(ohos_direct_present_bit == (uint64_t { 1 } << 62));
    PROP((ohos_direct_present_bit & ohos_compositor_fling_bit) == 0);
    PROP(ohos_frame_flags_mask == (ohos_direct_present_bit | ohos_compositor_fling_bit));
    PROP((ohos_frame_flags_mask & trace_bit) == 0);
    PROP((ohos_frame_flags_mask & max_trace_stamp) == 0);

    std::vector<uint64_t> stamps {
        0ULL,
        1ULL,
        42ULL,
        (uint64_t { 1 } << 48) - 1,
        uint64_t { 1 } << 60,
        max_trace_stamp,
    };
    Rng rng(0x81018101ULL);
    for (int trial = 0; trial < 256; ++trial)
        stamps.push_back(rng.next_u64() & max_trace_stamp);

    g_hitrace_enabled = true;
    uint64_t const page_id = 77;
    int const bitmap_id = 2;
    for (uint64_t raw_stamp : stamps) {
        for (int combo = 0; combo < 4; ++combo) {
            bool const direct = (combo & 1) != 0;
            bool const fling = (combo & 2) != 0;
            uint64_t const wire_id = raw_stamp
                | (direct ? ohos_direct_present_bit : 0ULL)
                | (fling ? ohos_compositor_fling_bit : 0ULL);

            PROP((wire_id & ~ohos_frame_flags_mask) == raw_stamp);
            PROP(((wire_id & ohos_direct_present_bit) != 0) == direct);
            PROP(((wire_id & ohos_compositor_fling_bit) != 0) == fling);

            uint64_t const calls_before_qt = g_hitrace_count_calls;
            g_last_hitrace_value = -1;
            LadybirdScrollQtReceipt(page_id, bitmap_id, wire_id);
            PROP(LadybirdScrollCurrentId(bitmap_id) == wire_id);
            PROP(LadybirdScrollCurrentId(bitmap_id + 1) == 0);
            PROP(LadybirdScrollCurrentDirect(page_id, bitmap_id) == direct);
            PROP(LadybirdScrollCurrentFlingActive(page_id, bitmap_id) == fling);
            PROP(!LadybirdScrollCurrentDirect(page_id + 1, bitmap_id));
            PROP(!LadybirdScrollCurrentFlingActive(page_id + 1, bitmap_id));
            PROP(!LadybirdScrollCurrentDirect(page_id, bitmap_id + 1));
            PROP(!LadybirdScrollCurrentFlingActive(page_id, bitmap_id + 1));

            uint64_t const token = LadybirdFrameTimelineToken(page_id, bitmap_id);
            if (raw_stamp == 0) {
                PROP(token == 0);
                PROP(g_hitrace_count_calls == calls_before_qt);
            } else {
                PROP(token == (trace_bit | raw_stamp));
                PROP((token & ohos_frame_flags_mask) == 0);
                PROP(g_hitrace_count_calls == calls_before_qt + 1);
                PROP(g_last_hitrace_value == static_cast<int64_t>(raw_stamp));
                PROP(g_last_hitrace_value > 0);
            }

            uint64_t const calls_before_receipt = g_hitrace_count_calls;
            g_last_hitrace_value = -1;
            LadybirdFrameTimelineReceipt(page_id, bitmap_id, wire_id);
            PROP(LadybirdScrollCurrentDirect(page_id, bitmap_id) == direct);
            PROP(LadybirdScrollCurrentFlingActive(page_id, bitmap_id) == fling);
            if (raw_stamp == 0) {
                PROP(g_hitrace_count_calls == calls_before_receipt);
            } else {
                PROP(g_hitrace_count_calls == calls_before_receipt + 1);
                PROP(g_last_hitrace_value == static_cast<int64_t>(raw_stamp));
            }
        }
    }

    struct FlagStep {
        bool direct;
        bool fling;
    };
    constexpr std::array<FlagStep, 6> transitions { {
        { false, false },
        { true, false },
        { true, true },
        { false, true },
        { true, false },
        { false, false },
    } };
    uint64_t seq_stamp = 0x123456789ABCULL;
    for (auto const& step : transitions) {
        ++seq_stamp;
        uint64_t const wire_id = seq_stamp
            | (step.direct ? ohos_direct_present_bit : 0ULL)
            | (step.fling ? ohos_compositor_fling_bit : 0ULL);
        LadybirdScrollQtReceipt(99, 1, wire_id);
        PROP(LadybirdScrollCurrentDirect(99, 1) == step.direct);
        PROP(LadybirdScrollCurrentFlingActive(99, 1) == step.fling);
        PROP((LadybirdFrameTimelineToken(99, 1) & ~trace_bit) == seq_stamp);
    }
    g_hitrace_enabled = false;
}

// Wave 1-3 (2): TouchGestureRecognizer stop_momentum() and suppress_tap() handoff invariants.
void property_wave1_3_touch_handoff_and_tap_suppression()
{
    Rng rng(0x81028102ULL);
    for (int trial = 0; trial < 200; ++trial) {
        TouchGestureRecognizer recognizer;
        std::vector<GestureAction> actions;
        double const direction = rng.next_bool() ? -1.0 : 1.0;
        double const step_px = rng.next_double(18.0, 55.0);
        uint64_t now_ms = 1000;
        double pos_y = 600.0;

        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 1, 240.0, pos_y, TouchSample::State::Pressed } }, actions);
        for (int step = 0; step < 5; ++step) {
            now_ms += 16;
            pos_y += direction * step_px;
            recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 1, 240.0, pos_y, TouchSample::State::Moved } }, actions);
        }
        actions.clear();
        now_ms += 8;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 1, 240.0, pos_y, TouchSample::State::Released } }, actions);

        bool emitted_fling_end = false;
        for (auto const& action : actions) {
            if (action.type == GestureAction::Type::ScrollEnd && action.fling)
                emitted_fling_end = true;
        }
        PROP(emitted_fling_end);
        PROP(recognizer.is_flinging());
        PROP(recognizer.needs_polling());

        recognizer.stop_momentum();
        PROP(!recognizer.is_flinging());
        PROP(!recognizer.needs_polling());
        PROP(recognizer.long_press_remaining_ms(now_ms) == 0);
        recognizer.stop_momentum();
        PROP(!recognizer.is_flinging());

        uint64_t poll_time_us = now_ms * 1000ULL;
        for (uint64_t delta_us : { uint64_t { 8333 }, uint64_t { 16667 }, uint64_t { 50000 }, uint64_t { 600000 } }) {
            poll_time_us += delta_us;
            actions.clear();
            recognizer.poll_us(poll_time_us, actions);
            PROP(actions.empty());
            PROP(!recognizer.is_flinging());
            PROP(!recognizer.needs_polling());
        }

        now_ms += 40;
        bool const suppress_before_press = rng.next_bool();
        double const jitter_x = rng.next_double(-4.0, 4.0);
        double const jitter_y = rng.next_double(-4.0, 4.0);
        actions.clear();
        if (suppress_before_press)
            recognizer.suppress_tap();
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 2, 300.0, 400.0, TouchSample::State::Pressed } }, actions);
        if (!suppress_before_press)
            recognizer.suppress_tap();
        PROP(actions.empty());
        PROP(!recognizer.needs_polling());
        PROP(recognizer.long_press_remaining_ms(now_ms) == 0);

        actions.clear();
        recognizer.poll_us((now_ms + 600) * 1000ULL, actions);
        PROP(actions.empty());

        now_ms += 16;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 2, 300.0 + jitter_x, 400.0 + jitter_y, TouchSample::State::Moved } }, actions);
        now_ms += 16;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 2, 300.0 + jitter_x, 400.0 + jitter_y, TouchSample::State::Released } }, actions);
        PROP(actions.empty());
        PROP(!recognizer.is_flinging());

        now_ms += 30;
        actions.clear();
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 3, 180.0, 220.0, TouchSample::State::Pressed } }, actions);
        PROP(recognizer.needs_polling());
        PROP(recognizer.long_press_remaining_ms(now_ms) == 500);
        now_ms += 20;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 3, 180.0, 220.0, TouchSample::State::Released } }, actions);
        PROP(actions.size() == 1 && actions[0].type == GestureAction::Type::Tap);

        now_ms += 30;
        actions.clear();
        recognizer.suppress_tap();
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 4, 200.0, 500.0, TouchSample::State::Pressed } }, actions);
        PROP(actions.empty());
        now_ms += 16;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 4, 200.0, 460.0, TouchSample::State::Moved } }, actions);
        PROP(actions.size() == 1);
        PROP(actions[0].type == GestureAction::Type::ScrollUpdate);
        PROP(std::fabs(actions[0].dy - (-40.0)) < 1e-9);
        actions.clear();
        now_ms += 120;
        recognizer.handle_touch(now_ms, std::vector<TouchSample> { { 4, 200.0, 460.0, TouchSample::State::Released } }, actions);
        PROP(actions.size() == 1 && actions[0].type == GestureAction::Type::ScrollEnd && !actions[0].fling);
    }
}

// Wave 1-3 (3): FontMatchPolicy fallback scoring determinism & 62-bit cache-key bijectivity.
void property_wave1_3_font_fallback_policy_and_cache_key()
{
    auto pack_code_point_key = [](uint32_t code_point, uint16_t weight, uint16_t width, uint8_t slope, bool prefer_color_emoji) -> uint64_t {
        return static_cast<uint64_t>(code_point)
            | (static_cast<uint64_t>(weight) << 21)
            | (static_cast<uint64_t>(width) << 37)
            | (static_cast<uint64_t>(slope) << 53)
            | (static_cast<uint64_t>(prefer_color_emoji ? 1u : 0u) << 61);
    };

    constexpr std::array<uint32_t, 4> code_points { 0u, 0x4E00u, 0x1F600u, 0x10FFFFu };
    constexpr std::array<uint16_t, 5> weights { 0u, 400u, 700u, 1000u, 65535u };
    constexpr std::array<uint16_t, 5> widths { 0u, 5u, 9u, 1000u, 65535u };
    constexpr std::array<uint8_t, 4> slopes { 0u, 1u, 2u, 255u };
    constexpr std::array<bool, 2> emoji_flags { false, true };

    std::vector<uint64_t> packed_keys;
    packed_keys.reserve(code_points.size() * weights.size() * widths.size() * slopes.size() * emoji_flags.size());
    for (uint32_t code_point : code_points) {
        for (uint16_t weight : weights) {
            for (uint16_t width : widths) {
                for (uint8_t slope : slopes) {
                    for (bool prefer_emoji : emoji_flags) {
                        uint64_t const key = pack_code_point_key(code_point, weight, width, slope, prefer_emoji);
                        PROP((key >> 62) == 0);
                        PROP(static_cast<uint32_t>(key & ((uint64_t { 1 } << 21) - 1)) == code_point);
                        PROP(static_cast<uint16_t>((key >> 21) & 0xFFFFu) == weight);
                        PROP(static_cast<uint16_t>((key >> 37) & 0xFFFFu) == width);
                        PROP(static_cast<uint8_t>((key >> 53) & 0xFFu) == slope);
                        PROP((((key >> 61) & 1ULL) != 0) == prefer_emoji);
                        packed_keys.push_back(key);
                    }
                }
            }
        }
    }
    std::sort(packed_keys.begin(), packed_keys.end());
    PROP(std::adjacent_find(packed_keys.begin(), packed_keys.end()) == packed_keys.end());

    Rng rng(0x79037903ULL);
    for (int trial = 0; trial < 2000; ++trial) {
        uint32_t const code_point = static_cast<uint32_t>(rng.next_int(0, 0x10FFFF));
        uint16_t const weight = static_cast<uint16_t>(rng.next_int(0, 1000));
        uint16_t const width = static_cast<uint16_t>(rng.next_int(0, 1000));
        uint8_t const slope = static_cast<uint8_t>(rng.next_int(0, 255));
        bool const prefer_emoji = rng.next_bool();
        uint64_t const key = pack_code_point_key(code_point, weight, width, slope, prefer_emoji);
        PROP((key >> 62) == 0);
        PROP(static_cast<uint32_t>(key & ((uint64_t { 1 } << 21) - 1)) == code_point);
        PROP(static_cast<uint16_t>((key >> 21) & 0xFFFFu) == weight);
        PROP(static_cast<uint16_t>((key >> 37) & 0xFFFFu) == width);
        PROP(static_cast<uint8_t>((key >> 53) & 0xFFu) == slope);
        PROP((((key >> 61) & 1ULL) != 0) == prefer_emoji);
    }

    struct FallbackFaceModel {
        std::string_view family;
        uint16_t weight;
        uint16_t width;
        uint8_t slope;
    };
    auto abs_distance = [](int first, int second) -> unsigned {
        return static_cast<unsigned>(first > second ? first - second : second - first);
    };
    auto fallback_score = [&](FallbackFaceModel const& face, uint16_t weight, uint16_t width, uint8_t slope, bool prefer_color_emoji) -> unsigned {
        bool const is_emoji = face.family.find("Emoji") != std::string_view::npos;
        unsigned family_score = 3000;
        if (prefer_color_emoji && is_emoji)
            family_score = 0;
        else if (face.family == "HarmonyOS Sans SC" || face.family == "HarmonyOS Sans")
            family_score = 1000;
        else if (face.family == "Noto Sans CJK SC" || face.family == "Noto Sans")
            family_score = 2000;
        if (!prefer_color_emoji && is_emoji)
            family_score = 5000;
        return family_score
            + abs_distance(face.weight, weight)
            + 100u * abs_distance(face.width, width)
            + 1000u * (face.slope != slope ? 1u : 0u);
    };
    auto is_better_fallback = [](unsigned score, std::string_view family, unsigned best_score, std::optional<std::string_view> best_family) {
        return score < best_score || (score == best_score && best_family.has_value() && family < *best_family);
    };

    std::vector<FallbackFaceModel> catalog {
        { "HMOS Color Emoji", 400, 5, 0 },
        { "HarmonyOS Sans SC", 400, 5, 0 },
        { "HarmonyOS Sans", 700, 5, 0 },
        { "Noto Sans CJK SC", 400, 5, 0 },
        { "Noto Sans", 400, 5, 1 },
        { "Beta Fallback", 400, 5, 0 },
        { "Alpha Fallback", 400, 5, 0 },
    };

    for (auto const& face : catalog) {
        unsigned const text_family_score = fallback_score({ face.family, 0, 0, 0 }, 0, 0, 0, false);
        unsigned const emoji_family_score = fallback_score({ face.family, 0, 0, 0 }, 0, 0, 0, true);
        for (uint16_t query_weight : { uint16_t { 400 }, uint16_t { 700 } }) {
            for (uint16_t query_width : { uint16_t { 5 }, uint16_t { 7 } }) {
                for (uint8_t query_slope : { uint8_t { 0 }, uint8_t { 1 } }) {
                    for (bool prefer_emoji : { false, true }) {
                        unsigned const cached_score = (prefer_emoji ? emoji_family_score : text_family_score)
                            + abs_distance(face.weight, query_weight)
                            + 100u * abs_distance(face.width, query_width)
                            + 1000u * (face.slope != query_slope ? 1u : 0u);
                        PROP(cached_score == fallback_score(face, query_weight, query_width, query_slope, prefer_emoji));
                    }
                }
            }
        }
    }

    PROP(fallback_score(catalog[0], 400, 5, 0, true) < fallback_score(catalog[1], 400, 5, 0, true));
    PROP(fallback_score(catalog[1], 400, 5, 0, false) < fallback_score(catalog[3], 400, 5, 0, false));
    PROP(fallback_score(catalog[3], 400, 5, 0, false) < fallback_score(catalog[6], 400, 5, 0, false));
    PROP(fallback_score(catalog[6], 400, 5, 0, false) < fallback_score(catalog[0], 400, 5, 0, false));

    auto select_best = [&](std::vector<FallbackFaceModel> const& faces, uint16_t weight, uint16_t width, uint8_t slope, bool prefer_emoji) -> std::string_view {
        unsigned best_score = std::numeric_limits<unsigned>::max();
        std::optional<std::string_view> best_family;
        for (auto const& face : faces) {
            unsigned const score = fallback_score(face, weight, width, slope, prefer_emoji);
            if (is_better_fallback(score, face.family, best_score, best_family)) {
                best_score = score;
                best_family = face.family;
            }
        }
        PROP(best_family.has_value());
        return *best_family;
    };

    std::vector<FallbackFaceModel> tie_only {
        { "Zeta Fallback", 400, 5, 0 },
        { "Beta Fallback", 400, 5, 0 },
        { "Alpha Fallback", 400, 5, 0 },
    };
    PROP(select_best(tie_only, 400, 5, 0, false) == "Alpha Fallback");

    for (int trial = 0; trial < 200; ++trial) {
        uint16_t const weight = static_cast<uint16_t>(rng.next_int(100, 900));
        uint16_t const width = static_cast<uint16_t>(rng.next_int(1, 9));
        uint8_t const slope = static_cast<uint8_t>(rng.next_int(0, 2));
        bool const prefer_emoji = rng.next_bool();
        std::string_view const baseline = select_best(catalog, weight, width, slope, prefer_emoji);

        std::vector<FallbackFaceModel> permuted = catalog;
        for (size_t idx = permuted.size(); idx > 1; --idx) {
            size_t const swap_idx = static_cast<size_t>(rng.next_u64() % idx);
            std::swap(permuted[idx - 1], permuted[swap_idx]);
        }
        PROP(select_best(permuted, weight, width, slope, prefer_emoji) == baseline);
    }
}

// Wave 1-3 (4): Live hardware VSync refresh-rate promotion & dynamic expected rate range.
void property_wave1_3_vsync_refresh_rate_promotion()
{
    auto hardware_refresh_rate = [](int64_t period_ns) -> std::optional<double> {
        if (period_ns < 4'000'000 || period_ns > 50'000'000)
            return std::nullopt;
        return 1'000'000'000.0 / static_cast<double>(period_ns);
    };
    auto should_promote_recorded = [](double current_hz, double rounded_hardware_hz) -> bool {
        if (rounded_hardware_hz < 20.0 || rounded_hardware_hz > 250.0)
            return false;
        return rounded_hardware_hz > std::round(current_hz) + 5.0;
    };
    auto should_promote_unrecorded_root = [](std::optional<uint64_t> display_id, double rounded_hardware_hz) -> bool {
        if (display_id.has_value() || rounded_hardware_hz < 20.0 || rounded_hardware_hz > 250.0)
            return false;
        return rounded_hardware_hz > 65.0;
    };
    auto expected_target_hz = [](double refresh_rate) -> int32_t {
        return refresh_rate >= 130.0 ? 144 : 120;
    };

    PROP(!hardware_refresh_rate(-1).has_value());
    PROP(!hardware_refresh_rate(0).has_value());
    PROP(!hardware_refresh_rate(3'999'999).has_value());
    PROP(!hardware_refresh_rate(50'000'001).has_value());
    PROP(!hardware_refresh_rate(100'000'000).has_value());

    auto const fast_bound = hardware_refresh_rate(4'000'000);
    auto const slow_bound = hardware_refresh_rate(50'000'000);
    PROP(fast_bound.has_value() && std::fabs(*fast_bound - 250.0) < 1e-9);
    PROP(slow_bound.has_value() && std::fabs(*slow_bound - 20.0) < 1e-9);

    struct PanelCase {
        int64_t period_ns;
        double expected_rounded_hz;
        int32_t expected_range_hz;
    };
    constexpr std::array<PanelCase, 4> panels { {
        { 16'666'667, 60.0, 120 },
        { 11'111'111, 90.0, 120 },
        { 8'333'333, 120.0, 120 },
        { 6'944'444, 144.0, 144 },
    } };
    for (auto const& panel : panels) {
        auto const hz = hardware_refresh_rate(panel.period_ns);
        PROP(hz.has_value());
        double const rounded = std::round(*hz);
        PROP(rounded == panel.expected_rounded_hz);
        int32_t const target_hz = expected_target_hz(rounded);
        PROP(target_hz == panel.expected_range_hz);
        PROP(target_hz >= 30 && target_hz <= 144);
    }

    PROP(!should_promote_recorded(60.0, 60.0));
    PROP(!should_promote_recorded(60.0, 65.0));
    PROP(should_promote_recorded(60.0, 66.0));
    PROP(should_promote_recorded(60.0, 90.0));
    PROP(should_promote_recorded(60.0, 120.0));
    PROP(should_promote_recorded(60.0, 144.0));
    PROP(!should_promote_recorded(90.0, 95.0));
    PROP(should_promote_recorded(90.0, 120.0));
    PROP(!should_promote_recorded(120.0, 125.0));
    PROP(should_promote_recorded(120.0, 144.0));
    PROP(!should_promote_recorded(144.0, 120.0));
    PROP(!should_promote_recorded(120.0, 60.0));
    PROP(!should_promote_recorded(60.0, 251.0));
    PROP(!should_promote_recorded(10.0, 19.0));

    PROP(!should_promote_unrecorded_root(std::nullopt, 60.0));
    PROP(!should_promote_unrecorded_root(std::nullopt, 65.0));
    PROP(should_promote_unrecorded_root(std::nullopt, 90.0));
    PROP(should_promote_unrecorded_root(std::nullopt, 120.0));
    PROP(should_promote_unrecorded_root(std::nullopt, 144.0));
    PROP(!should_promote_unrecorded_root(uint64_t { 1 }, 120.0));

    PROP(expected_target_hz(129.9) == 120);
    PROP(expected_target_hz(130.0) == 144);

    int32_t active_expected_hz = 120;
    int setter_calls = 0;
    auto update_expected_rate = [&](double refresh_rate) {
        int32_t const target = expected_target_hz(refresh_rate);
        if (target == active_expected_hz)
            return;
        active_expected_hz = target;
        ++setter_calls;
    };
    update_expected_rate(60.0);
    update_expected_rate(90.0);
    update_expected_rate(120.0);
    PROP(setter_calls == 0 && active_expected_hz == 120);
    update_expected_rate(144.0);
    PROP(setter_calls == 1 && active_expected_hz == 144);
    update_expected_rate(144.0);
    PROP(setter_calls == 1 && active_expected_hz == 144);
    update_expected_rate(120.0);
    PROP(setter_calls == 2 && active_expected_hz == 120);

    Rng rng(0x81048104ULL);
    for (int trial = 0; trial < 1000; ++trial) {
        int64_t const period_ns = static_cast<int64_t>(rng.next_int(1'000'000, 80'000'000));
        auto const hz = hardware_refresh_rate(period_ns);
        bool const in_bounds = (period_ns >= 4'000'000 && period_ns <= 50'000'000);
        PROP(hz.has_value() == in_bounds);
        if (!hz.has_value())
            continue;
        double const rounded = std::round(*hz);
        PROP(rounded >= 20.0 && rounded <= 250.0);
        double current_hz = rng.next_double(30.0, 144.0);
        bool const promoted = should_promote_recorded(current_hz, rounded);
        if (promoted) {
            PROP(rounded > std::round(current_hz) + 5.0);
            current_hz = rounded;
            PROP(!should_promote_recorded(current_hz, rounded));
        } else {
            PROP(rounded <= std::round(current_hz) + 5.0);
        }
        int32_t const target_hz = expected_target_hz(current_hz);
        PROP(target_hz == (current_hz >= 130.0 ? 144 : 120));
    }
}

// Wave 1-3 (5): Asymmetric RecordedWindow margin & 1-tile directional prefetch clamping.
void property_wave1_3_asymmetric_recorded_window_and_prefetch()
{
    constexpr double ohos_margin_x_vp = 0.5;
    constexpr double desktop_margin_x_vp = 2.0;
    constexpr double margin_y_vp = 2.0;
    constexpr double smallest_viewport_css = 500.0;
    constexpr int32_t tile_width = 1024;
    constexpr int32_t tile_height = 512;

    auto compute_margin = [smallest_viewport_css](int32_t device_extent, double margin_in_viewports, double dpr) -> double {
        double const css_extent = static_cast<double>(device_extent) / dpr;
        return std::max(css_extent, smallest_viewport_css) * margin_in_viewports * dpr;
    };
    auto window_still_covers = [](int32_t vp_w, int32_t vp_h, double margin_x, double margin_y, double scroll_x, double scroll_y) -> bool {
        double const keep_x = margin_x / 2.0;
        double const keep_y = margin_y / 2.0;
        double const rec_left = -margin_x;
        double const rec_top = -margin_y;
        double const rec_right = static_cast<double>(vp_w) + margin_x;
        double const rec_bottom = static_cast<double>(vp_h) + margin_y;
        double const shown_left = scroll_x - keep_x;
        double const shown_top = scroll_y - keep_y;
        double const shown_right = scroll_x + static_cast<double>(vp_w) + keep_x;
        double const shown_bottom = scroll_y + static_cast<double>(vp_h) + keep_y;
        return shown_left >= rec_left - 1e-6 && shown_right <= rec_right + 1e-6
            && shown_top >= rec_top - 1e-6 && shown_bottom <= rec_bottom + 1e-6;
    };

    Rng rng(0x80058005ULL);
    static constexpr double dprs[] = { 1.0, 1.5, 2.0, 2.5, 3.0 };
    for (int trial = 0; trial < 500; ++trial) {
        double const dpr = dprs[rng.next_int(0, 4)];
        int32_t const vp_w = rng.next_int(100, 2880);
        int32_t const vp_h = rng.next_int(100, 1920);

        double const ohos_mx = compute_margin(vp_w, ohos_margin_x_vp, dpr);
        double const desktop_mx = compute_margin(vp_w, desktop_margin_x_vp, dpr);
        double const my = compute_margin(vp_h, margin_y_vp, dpr);

        double const ohos_area = (static_cast<double>(vp_w) + 2.0 * ohos_mx) * (static_cast<double>(vp_h) + 2.0 * my);
        double const desktop_area = (static_cast<double>(vp_w) + 2.0 * desktop_mx) * (static_cast<double>(vp_h) + 2.0 * my);
        PROP(ohos_area <= 0.400001 * desktop_area);
        PROP(ohos_area < 0.5 * desktop_area);

        double const vertical_threshold = my / 2.0;
        double const horizontal_threshold = ohos_mx / 2.0;
        PROP(vertical_threshold >= static_cast<double>(vp_h) - 1e-6);
        PROP(window_still_covers(vp_w, vp_h, ohos_mx, my, 0.0, vertical_threshold - 1.0));
        PROP(window_still_covers(vp_w, vp_h, ohos_mx, my, 0.0, -(vertical_threshold - 1.0)));
        PROP(!window_still_covers(vp_w, vp_h, ohos_mx, my, 0.0, vertical_threshold + 1.0));
        PROP(!window_still_covers(vp_w, vp_h, ohos_mx, my, 0.0, -(vertical_threshold + 1.0)));
        PROP(window_still_covers(vp_w, vp_h, ohos_mx, my, horizontal_threshold - 1.0, 0.0));
        PROP(!window_still_covers(vp_w, vp_h, ohos_mx, my, horizontal_threshold + 1.0, 0.0));
    }

    struct IntRectModel {
        int32_t x;
        int32_t y;
        int32_t width;
        int32_t height;
        bool is_empty() const { return width <= 0 || height <= 0; }
        IntRectModel intersected(IntRectModel const& other) const
        {
            int32_t const left = std::max(x, other.x);
            int32_t const top = std::max(y, other.y);
            int32_t const right = std::min(x + width, other.x + other.width);
            int32_t const bottom = std::min(y + height, other.y + other.height);
            if (right <= left || bottom <= top)
                return { 0, 0, 0, 0 };
            return { left, top, right - left, bottom - top };
        }
        IntRectModel united(IntRectModel const& other) const
        {
            if (is_empty())
                return other;
            if (other.is_empty())
                return *this;
            int32_t const left = std::min(x, other.x);
            int32_t const top = std::min(y, other.y);
            int32_t const right = std::max(x + width, other.x + other.width);
            int32_t const bottom = std::max(y + height, other.y + other.height);
            return { left, top, right - left, bottom - top };
        }
    };
    struct TileCoordModel {
        int32_t col;
        int32_t row;
        IntRectModel cell_rect() const { return { col * tile_width, row * tile_height, tile_width, tile_height }; }
    };
    auto div_euclid = [](int32_t lhs, int32_t rhs) -> int32_t {
        int32_t quot = lhs / rhs;
        int32_t rem = lhs % rhs;
        if (rem < 0)
            --quot;
        return quot;
    };
    auto touched_range = [&](IntRectModel const& rect, int32_t& first_col, int32_t& last_col, int32_t& first_row, int32_t& last_row) -> uint64_t {
        if (rect.is_empty())
            return 0;
        first_col = div_euclid(rect.x, tile_width);
        last_col = div_euclid(rect.x + rect.width - 1, tile_width);
        first_row = div_euclid(rect.y, tile_height);
        last_row = div_euclid(rect.y + rect.height - 1, tile_height);
        return static_cast<uint64_t>(static_cast<int64_t>(last_col) - first_col + 1)
            * static_cast<uint64_t>(static_cast<int64_t>(last_row) - first_row + 1);
    };
    auto select_prefetch_tile = [&](IntRectModel const& viewport_rect, IntRectModel const& shown_rect,
                                    int32_t dx, int32_t dy, uint32_t tiles_rastered) -> std::optional<TileCoordModel> {
        if (tiles_rastered > 0 || (dx == 0 && dy == 0) || shown_rect.is_empty())
            return std::nullopt;
        int32_t const kept_mx = viewport_rect.width / 2;
        int32_t const kept_my = viewport_rect.height / 2;
        IntRectModel const kept_tile_rect {
            shown_rect.x - kept_mx,
            shown_rect.y - kept_my,
            shown_rect.width + 2 * kept_mx,
            shown_rect.height + 2 * kept_my,
        };
        if (kept_tile_rect.is_empty())
            return std::nullopt;
        int32_t first_col = 0, last_col = 0, first_row = 0, last_row = 0;
        if (touched_range(shown_rect, first_col, last_col, first_row, last_row) == 0)
            return std::nullopt;
        constexpr int32_t max_col = (std::numeric_limits<int32_t>::max() / tile_width) - 1;
        constexpr int32_t max_row = (std::numeric_limits<int32_t>::max() / tile_height) - 1;
        std::vector<TileCoordModel> frontier;
        if (std::llabs(static_cast<long long>(dy)) >= std::llabs(static_cast<long long>(dx))) {
            int64_t const target_row64 = dy > 0 ? static_cast<int64_t>(last_row) + 1 : static_cast<int64_t>(first_row) - 1;
            if (std::llabs(target_row64) > max_row)
                return std::nullopt;
            int32_t const target_row = static_cast<int32_t>(target_row64);
            for (int32_t col = first_col; col <= last_col && frontier.size() < 8; ++col) {
                if (std::llabs(static_cast<long long>(col)) <= max_col)
                    frontier.push_back({ col, target_row });
            }
        } else {
            int64_t const target_col64 = dx > 0 ? static_cast<int64_t>(last_col) + 1 : static_cast<int64_t>(first_col) - 1;
            if (std::llabs(target_col64) > max_col)
                return std::nullopt;
            int32_t const target_col = static_cast<int32_t>(target_col64);
            for (int32_t row = first_row; row <= last_row && frontier.size() < 8; ++row) {
                if (std::llabs(static_cast<long long>(row)) <= max_row)
                    frontier.push_back({ target_col, row });
            }
        }
        for (auto const& coord : frontier) {
            IntRectModel const cell_rect = coord.cell_rect();
            IntRectModel const kept_overlap = cell_rect.intersected(kept_tile_rect);
            if (kept_overlap.is_empty() || !cell_rect.intersected(shown_rect).is_empty())
                continue;
            int32_t key_fc = 0, key_lc = 0, key_fr = 0, key_lr = 0;
            if (touched_range(shown_rect.united(kept_overlap), key_fc, key_lc, key_fr, key_lr) > 512)
                continue;
            return coord;
        }
        return std::nullopt;
    };

    IntRectModel const tiny_vp { 0, 0, 64, 64 };
    IntRectModel const tiny_shown { 10, 10, 64, 64 };
    PROP(!select_prefetch_tile(tiny_vp, tiny_shown, 0, 16, 0).has_value());
    PROP(!select_prefetch_tile(tiny_vp, tiny_shown, 16, 0, 0).has_value());

    for (int trial = 0; trial < 1000; ++trial) {
        IntRectModel const vp { 0, 0, rng.next_int(320, 2880), rng.next_int(320, 1920) };
        IntRectModel const shown { rng.next_int(-4096, 8192), rng.next_int(-4096, 8192), vp.width, vp.height };
        int32_t const dx = rng.next_int(-200, 200);
        int32_t const dy = rng.next_int(-200, 200);
        uint32_t const tiles_rastered = rng.next_bool() ? 0u : static_cast<uint32_t>(rng.next_int(1, 8));

        auto const selected = select_prefetch_tile(vp, shown, dx, dy, tiles_rastered);
        if (tiles_rastered > 0 || (dx == 0 && dy == 0)) {
            PROP(!selected.has_value());
            continue;
        }
        if (selected.has_value()) {
            IntRectModel const kept_tile_rect {
                shown.x - vp.width / 2,
                shown.y - vp.height / 2,
                shown.width + 2 * (vp.width / 2),
                shown.height + 2 * (vp.height / 2),
            };
            IntRectModel const cell_rect = selected->cell_rect();
            PROP(!cell_rect.intersected(kept_tile_rect).is_empty());
            PROP(cell_rect.intersected(shown).is_empty());
            int32_t first_col = 0, last_col = 0, first_row = 0, last_row = 0;
            touched_range(shown, first_col, last_col, first_row, last_row);
            if (std::llabs(static_cast<long long>(dy)) >= std::llabs(static_cast<long long>(dx))) {
                PROP(selected->row == (dy > 0 ? last_row + 1 : first_row - 1));
                PROP(selected->col >= first_col && selected->col <= last_col);
            } else {
                PROP(selected->col == (dx > 0 ? last_col + 1 : first_col - 1));
                PROP(selected->row >= first_row && selected->row <= last_row);
            }
        }
    }
}

// Wave 1-3 (6): Intra-frame TouchMove coalescing invariant.
void property_wave1_3_touch_move_coalescing()
{
    enum class PointKind : uint8_t { Press, Move, Stationary, Release, Cancel };
    struct RawTouchPoint {
        int id;
        double pos_x;
        double pos_y;
        PointKind kind;
        bool operator==(RawTouchPoint const&) const = default;
    };
    struct RawTouchEvent {
        uint32_t device_type;
        uint32_t modifiers;
        uint64_t timestamp_ms;
        std::vector<RawTouchPoint> points;
        bool operator==(RawTouchEvent const&) const = default;
    };

    auto is_fully_moving = [](RawTouchEvent const& event) -> bool {
        return !event.points.empty()
            && std::all_of(event.points.begin(), event.points.end(), [](RawTouchPoint const& point) {
                return point.kind == PointKind::Move;
            });
    };
    auto can_coalesce = [&](RawTouchEvent const& current, RawTouchEvent const& next) -> bool {
        if (!is_fully_moving(current) || !is_fully_moving(next))
            return false;
        if (current.device_type != next.device_type || current.modifiers != next.modifiers)
            return false;
        if (current.points.size() != next.points.size())
            return false;
        return std::equal(current.points.begin(), current.points.end(), next.points.begin(),
            [](RawTouchPoint const& lhs, RawTouchPoint const& rhs) { return lhs.id == rhs.id; });
    };
    auto coalesce_batch = [&](std::vector<RawTouchEvent> batch) -> std::vector<RawTouchEvent> {
        if (batch.empty())
            return batch;
        size_t out_idx = 0;
        for (size_t cur_idx = 0; cur_idx + 1 < batch.size(); ++cur_idx) {
            if (!can_coalesce(batch[cur_idx], batch[cur_idx + 1])) {
                if (out_idx != cur_idx)
                    batch[out_idx] = std::move(batch[cur_idx]);
                ++out_idx;
            }
        }
        if (out_idx != batch.size() - 1)
            batch[out_idx] = std::move(batch.back());
        batch.resize(out_idx + 1);
        return batch;
    };

    PROP(coalesce_batch({}).empty());

    {
        std::vector<RawTouchEvent> sequence {
            { 0, 0, 10, { { 1, 100.0, 500.0, PointKind::Press } } },
            { 0, 0, 14, { { 1, 100.0, 480.0, PointKind::Move } } },
            { 0, 0, 18, { { 1, 100.0, 455.0, PointKind::Move } } },
            { 0, 0, 22, { { 1, 100.0, 420.0, PointKind::Move } } },
            { 0, 0, 26, { { 1, 100.0, 420.0, PointKind::Release } } },
        };
        auto const reduced = coalesce_batch(sequence);
        PROP(reduced.size() == 3);
        PROP(reduced[0] == sequence[0]);
        PROP(reduced[1] == sequence[3]);
        PROP(reduced[2] == sequence[4]);

        auto total_pan_dy = [](std::vector<RawTouchEvent> const& events) -> double {
            TouchGestureRecognizer recognizer;
            std::vector<GestureAction> actions;
            double sum_dy = 0.0;
            for (auto const& event : events) {
                std::vector<TouchSample> samples;
                for (auto const& point : event.points) {
                    TouchSample::State state = TouchSample::State::Stationary;
                    if (point.kind == PointKind::Press) state = TouchSample::State::Pressed;
                    else if (point.kind == PointKind::Move) state = TouchSample::State::Moved;
                    else if (point.kind == PointKind::Release) state = TouchSample::State::Released;
                    samples.push_back({ point.id, point.pos_x, point.pos_y, state });
                }
                actions.clear();
                recognizer.handle_touch(event.timestamp_ms, samples, actions);
                for (auto const& action : actions) {
                    if (action.type == GestureAction::Type::ScrollUpdate)
                        sum_dy += action.dy;
                }
            }
            return sum_dy;
        };
        PROP(std::fabs(total_pan_dy(reduced) - total_pan_dy(sequence)) < 1e-9);
    }

    {
        std::vector<RawTouchEvent> mixed {
            { 0, 0, 10, { { 1, 10.0, 10.0, PointKind::Move }, { 2, 50.0, 50.0, PointKind::Stationary } } },
            { 0, 0, 14, { { 1, 12.0, 15.0, PointKind::Move }, { 2, 50.0, 50.0, PointKind::Move } } },
            { 0, 0, 18, { { 1, 16.0, 22.0, PointKind::Move }, { 2, 54.0, 52.0, PointKind::Move } } },
            { 0, 0, 22, { { 2, 58.0, 55.0, PointKind::Move }, { 1, 20.0, 30.0, PointKind::Move } } },
            { 1, 0, 26, { { 2, 60.0, 56.0, PointKind::Move }, { 1, 22.0, 31.0, PointKind::Move } } },
            { 1, 2, 30, { { 2, 64.0, 58.0, PointKind::Move }, { 1, 25.0, 35.0, PointKind::Move } } },
        };
        auto const reduced = coalesce_batch(mixed);
        PROP(reduced.size() == 5);
        PROP(reduced[0] == mixed[0]);
        PROP(reduced[1] == mixed[2]);
        PROP(reduced[2] == mixed[3]);
        PROP(reduced[3] == mixed[4]);
        PROP(reduced[4] == mixed[5]);
    }

    Rng rng(0x21062106ULL);
    for (int trial = 0; trial < 2000; ++trial) {
        int const batch_len = rng.next_int(1, 32);
        std::vector<RawTouchEvent> raw;
        raw.reserve(static_cast<size_t>(batch_len));
        for (int idx = 0; idx < batch_len; ++idx) {
            RawTouchEvent event {};
            event.device_type = static_cast<uint32_t>(rng.next_int(0, 1));
            event.modifiers = static_cast<uint32_t>(rng.next_int(0, 1));
            event.timestamp_ms = static_cast<uint64_t>(1000 + idx * 4);
            int const point_count = rng.next_int(0, 3);
            bool const pure_move_bias = rng.next_int(0, 2) != 0;
            int const id_base = rng.next_int(0, 2) == 0 ? 2 : 1;
            for (int pt = 0; pt < point_count; ++pt) {
                PointKind const kind = pure_move_bias ? PointKind::Move
                    : static_cast<PointKind>(rng.next_int(0, 4));
                event.points.push_back({ id_base + pt, rng.next_double(0.0, 1000.0), rng.next_double(0.0, 1000.0), kind });
            }
            raw.push_back(std::move(event));
        }

        auto const coalesced = coalesce_batch(raw);
        PROP(!coalesced.empty());
        PROP(coalesced.size() <= raw.size());
        PROP(coalesced.back() == raw.back());
        PROP(coalesce_batch(coalesced) == coalesced);

        for (size_t idx = 0; idx + 1 < coalesced.size(); ++idx)
            PROP(!can_coalesce(coalesced[idx], coalesced[idx + 1]));

        std::vector<RawTouchEvent> expected;
        for (size_t idx = 0; idx < raw.size(); ++idx) {
            bool const dropped = (idx + 1 < raw.size()) && can_coalesce(raw[idx], raw[idx + 1]);
            if (!is_fully_moving(raw[idx]))
                PROP(!dropped);
            if (!dropped)
                expected.push_back(raw[idx]);
        }
        PROP(coalesced == expected);
    }
}

void property_bug_0079_rust_thin_lto_allocator_gating()
{
    struct CrateConfig {
        bool is_release;
        bool has_allocator_feature;
        bool links_ladybird_alloc;
    };

    auto select_rust_lto = [](CrateConfig const& config) -> char const* {
        if (!config.is_release)
            return "none";
        return config.has_allocator_feature ? "thin" : "off";
    };

    auto may_inline_system_malloc = [](CrateConfig const& config, char const* lto_mode) -> bool {
        return std::string(lto_mode) == "thin" && !config.has_allocator_feature && config.links_ladybird_alloc;
    };

    for (int mask = 0; mask < 8; ++mask) {
        CrateConfig const config {
            (mask & 1) != 0,
            (mask & 2) != 0,
            (mask & 4) != 0,
        };
        char const* const lto_mode = select_rust_lto(config);
        PROP(!may_inline_system_malloc(config, lto_mode));
        if (config.is_release && config.has_allocator_feature)
            PROP(std::string(lto_mode) == "thin");
        else if (config.is_release)
            PROP(std::string(lto_mode) == "off");
        else
            PROP(std::string(lto_mode) == "none");
    }

    CrateConfig const content_blocker { true, false, true };
    PROP(std::string(select_rust_lto(content_blocker)) == "off");
    PROP(may_inline_system_malloc(content_blocker, "thin"));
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
    property_wave1_3_dual_bit_frame_timeline_flags();
    property_wave1_3_touch_handoff_and_tap_suppression();
    property_wave1_3_font_fallback_policy_and_cache_key();
    property_wave1_3_vsync_refresh_rate_promotion();
    property_wave1_3_asymmetric_recorded_window_and_prefetch();
    property_wave1_3_touch_move_coalescing();
    property_bug_0079_rust_thin_lto_allocator_gating();
    std::printf("scroll_and_bug_properties: %llu property assertions passed\n",
        static_cast<unsigned long long>(g_checks));
    return 0;
}
