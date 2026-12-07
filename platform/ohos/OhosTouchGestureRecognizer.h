// SPDX-License-Identifier: BSD-2-Clause
#pragma once

#include <cstdint>
#include <span>
#include <vector>

// Turns raw touch points into browser gestures. It has no Qt or Ladybird
// dependency so that its behaviour can be tested on the host. All coordinates
// are widget-local logical pixels; all times are milliseconds on one monotonic
// clock chosen by the caller.
namespace Ladybird::OHOS {

struct TouchSample {
    enum class State : uint8_t {
        Pressed,
        Moved,
        Stationary,
        Released,
    };

    int id { 0 };
    double x { 0 };
    double y { 0 };
    State state { State::Stationary };
};

struct GestureConfig {
    // Distance a finger may travel before a touch becomes a pan.
    double touch_slop { 10 };
    uint64_t long_press_ms { 500 };
    // Change of finger distance before a two-finger gesture also zooms.
    double pinch_slop { 6 };
    // Momentum (px/s).
    double min_fling_velocity { 150 };
    double max_fling_velocity { 8000 };
    double fling_time_constant_ms { 325 };
    double stop_velocity { 30 };
    // Velocity is measured over the last velocity_window_ms of a pan. A finger
    // that rests for stale_velocity_ms before lifting does not fling.
    uint64_t velocity_window_ms { 100 };
    uint64_t stale_velocity_ms { 80 };
};

struct GestureAction {
    enum class Type : uint8_t {
        // A short touch that did not move: click at (x, y).
        Tap,
        // A touch held in place: open the context menu at (x, y).
        LongPress,
        // One- or two-finger drag. dx/dy is how far the fingers moved, so the
        // page content should follow the fingers (scroll by -dx/-dy).
        ScrollUpdate,
        // Fingers lifted. If `fling` is set, MomentumUpdate actions follow.
        ScrollEnd,
        MomentumUpdate,
        MomentumEnd,
        // Two-finger zoom around (x, y); scale_delta = new / previous distance - 1.
        PinchUpdate,
    };

    Type type { Type::Tap };
    double x { 0 };
    double y { 0 };
    double dx { 0 };
    double dy { 0 };
    double scale_delta { 0 };
    bool fling { false };
};

class TouchGestureRecognizer {
public:
    explicit TouchGestureRecognizer(GestureConfig config = {});

    // `samples` holds the touch points that changed in this event.
    void handle_touch(uint64_t now_ms, std::span<TouchSample const> samples, std::vector<GestureAction>& actions);

    // Drives time-based gestures: long press and momentum.
    void poll(uint64_t now_ms, std::vector<GestureAction>& actions);
    // Microsecond-precision variant avoids 1 ms quantization jitter on 120 Hz (8.333 ms) displays.
    void poll_us(uint64_t now_us, std::vector<GestureAction>& actions);

    // Milliseconds remaining until long press triggers, or 0 if not waiting for a long press.
    uint64_t long_press_remaining_ms(uint64_t now_ms) const;

    // The system took the touch sequence away.
    void cancel(std::vector<GestureAction>& actions);

    // True while poll() has work to do; the caller runs a timer meanwhile.
    bool needs_polling() const;

    // True while the page moves on after the fingers left it; a touch now only stops it.
    bool is_flinging() const { return m_mode == Mode::Momentum; }

    void stop_momentum();
    void suppress_tap() { m_suppress_tap = true; }

private:
    enum class Mode : uint8_t {
        Idle,
        Pending,
        Panning,
        LongPressed,
        Pinching,
        Momentum,
        // Wait for every finger to lift, producing nothing.
        Ignoring,
    };

    struct Finger {
        int id { 0 };
        double x { 0 };
        double y { 0 };
    };

    struct VelocitySample {
        uint64_t time { 0 };
        double x { 0 };
        double y { 0 };
    };

    Finger* find_finger(int id);
    void on_press(uint64_t now, TouchSample const&, std::vector<GestureAction>&);
    void on_move(uint64_t now, std::vector<GestureAction>&);
    void on_release(uint64_t now, int id, std::vector<GestureAction>&);
    void add_velocity_sample(uint64_t now, double x, double y);
    void begin_pinch();
    void reset();

    GestureConfig m_config;
    Mode m_mode { Mode::Idle };
    std::vector<Finger> m_fingers;
    // A touch that only stopped a momentum scroll must not click.
    bool m_suppress_tap { false };

    // One-finger state.
    double m_start_x { 0 };
    double m_start_y { 0 };
    double m_last_x { 0 };
    double m_last_y { 0 };
    uint64_t m_press_time { 0 };
    std::vector<VelocitySample> m_velocity_samples;

    // Two-finger state.
    double m_pinch_start_distance { 0 };
    double m_pinch_previous_distance { 0 };
    double m_pan_start_x { 0 };
    double m_pan_start_y { 0 };
    double m_pan_last_x { 0 };
    double m_pan_last_y { 0 };
    bool m_pinch_active { false };
    bool m_pan_active { false };

    // Momentum state.
    double m_fling_vx { 0 };
    double m_fling_vy { 0 };
    uint64_t m_momentum_start_us { 0 };
    double m_momentum_last_t { 0 };
    double m_momentum_x { 0 };
    double m_momentum_y { 0 };
};

}
