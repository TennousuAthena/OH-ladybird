// SPDX-License-Identifier: BSD-2-Clause
// Host regression for the touch gesture recognizer used by the OHOS browser.
#undef NDEBUG
#include "OhosTouchGestureRecognizer.h"
#include <cassert>
#include <cmath>
#include <cstdio>

using namespace Ladybird::OHOS;
using Type = GestureAction::Type;
using State = TouchSample::State;

namespace {

struct Harness {
    TouchGestureRecognizer recognizer;
    std::vector<GestureAction> actions;
    uint64_t now { 1000 };

    void touch(uint64_t at, std::initializer_list<TouchSample> samples)
    {
        now = at;
        std::vector<TouchSample> list(samples);
        recognizer.handle_touch(at, list, actions);
    }
    void poll(uint64_t at)
    {
        now = at;
        recognizer.poll(at, actions);
    }
    size_t count(Type type) const
    {
        size_t n = 0;
        for (auto const& action : actions)
            n += action.type == type;
        return n;
    }
    GestureAction const* first(Type type) const
    {
        for (auto const& action : actions) {
            if (action.type == type)
                return &action;
        }
        return nullptr;
    }
    void clear() { actions.clear(); }
};

bool near(double a, double b, double epsilon = 1e-6) { return std::fabs(a - b) <= epsilon; }

int checks = 0;
#define CHECK(condition)                                                           \
    do {                                                                           \
        ++checks;                                                                  \
        if (!(condition)) {                                                        \
            std::printf("FAILED %s:%d: %s\n", __FILE__, __LINE__, #condition);     \
            std::abort();                                                          \
        }                                                                          \
    } while (0)

void test_tap()
{
    Harness h;
    h.touch(1000, { { 1, 100, 200, State::Pressed } });
    CHECK(h.recognizer.needs_polling());
    h.touch(1080, { { 1, 103, 201, State::Moved } }); // jitter inside the slop
    h.touch(1100, { { 1, 103, 201, State::Released } });
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::Tap);
    CHECK(near(h.actions[0].x, 100) && near(h.actions[0].y, 200)); // press position, not drifted
    CHECK(!h.recognizer.needs_polling());
    h.poll(2000);
    CHECK(h.actions.size() == 1);
}

void test_long_press()
{
    Harness h;
    h.touch(1000, { { 1, 50, 60, State::Pressed } });
    h.poll(1499);
    CHECK(h.actions.empty());
    h.poll(1500);
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::LongPress);
    CHECK(near(h.actions[0].x, 50) && near(h.actions[0].y, 60));
    h.poll(1700);
    CHECK(h.count(Type::LongPress) == 1); // fires once
    h.touch(1800, { { 1, 50, 60, State::Released } });
    CHECK(h.count(Type::Tap) == 0); // releasing a long press is not a tap
    CHECK(!h.recognizer.needs_polling());
}

void test_pan_without_fling()
{
    Harness h;
    h.touch(1000, { { 1, 100, 100, State::Pressed } });
    h.touch(1016, { { 1, 100, 95, State::Moved } });
    CHECK(h.actions.empty()); // still inside the 10 px slop
    h.touch(1032, { { 1, 100, 80, State::Moved } });
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::ScrollUpdate);
    CHECK(near(h.actions[0].dy, -20) && near(h.actions[0].dx, 0)); // includes the slop distance
    h.touch(1048, { { 1, 100, 70, State::Moved } });
    CHECK(near(h.actions.back().dy, -10));
    // The finger rests before it lifts: no fling.
    h.touch(1300, { { 1, 100, 70, State::Stationary } });
    h.touch(1400, { { 1, 100, 70, State::Released } });
    CHECK(h.actions.back().type == Type::ScrollEnd && !h.actions.back().fling);
    CHECK(h.count(Type::Tap) == 0);
    CHECK(!h.recognizer.needs_polling());
}

void test_fling_momentum()
{
    Harness h;
    h.touch(1000, { { 1, 200, 500, State::Pressed } });
    double y = 500;
    uint64_t t = 1000;
    for (int i = 0; i < 6; ++i) {
        t += 16;
        y -= 24; // 1500 px/s upwards
        h.touch(t, { { 1, 200, y, State::Moved } });
    }
    h.clear();
    h.touch(t + 8, { { 1, 200, y, State::Released } });
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::ScrollEnd && h.actions[0].fling);
    CHECK(h.recognizer.needs_polling());

    double total = 0;
    double previous_step = 1e9;
    uint64_t poll_time = t + 8;
    bool ended = false;
    h.clear();
    for (int i = 0; i < 400 && !ended; ++i) {
        poll_time += 16;
        h.poll(poll_time);
        for (auto const& action : h.actions) {
            if (action.type == Type::MomentumUpdate) {
                CHECK(action.dy < 0 && near(action.dx, 0)); // same direction as the finger
                CHECK(std::fabs(action.dy) <= previous_step + 1e-9); // decelerating
                previous_step = std::fabs(action.dy);
                total += action.dy;
            }
            ended |= action.type == Type::MomentumEnd;
        }
        h.clear();
    }
    CHECK(ended);
    CHECK(!h.recognizer.needs_polling());
    // Distance is about v0 * tau, with v0 ~ 1500 px/s and tau 0.325 s.
    CHECK(total < -400 && total > -560);
    h.poll(poll_time + 1000);
    CHECK(h.actions.empty());
}

void test_diagonal_fling_keeps_direction()
{
    Harness h;
    h.touch(1000, { { 1, 100, 100, State::Pressed } });
    for (int i = 1; i <= 6; ++i)
        h.touch(1000 + i * 16, { { 1, 100 + i * 30.0, 100 + i * 15.0, State::Moved } }); // right and down, 2:1
    h.touch(1104, { { 1, 280, 190, State::Released } });
    CHECK(h.first(Type::ScrollEnd) && h.first(Type::ScrollEnd)->fling);
    h.clear();
    double total_x = 0, total_y = 0;
    for (uint64_t at = 1120; at < 5000; at += 16) {
        h.poll(at);
        for (auto const& action : h.actions) {
            if (action.type == Type::MomentumUpdate) {
                total_x += action.dx;
                total_y += action.dy;
            }
        }
        h.clear();
    }
    CHECK(total_x > 0 && total_y > 0);
    CHECK(near(total_x / total_y, 2.0, 0.05)); // the direction of the fling is preserved
}

void test_late_polls_do_not_change_total()
{
    auto run = [](uint64_t step) {
        Harness h;
        h.touch(1000, { { 1, 0, 500, State::Pressed } });
        for (int i = 1; i <= 6; ++i)
            h.touch(1000 + i * 16, { { 1, 0, 500 - i * 24.0, State::Moved } });
        h.touch(1104, { { 1, 0, 500 - 144.0, State::Released } });
        h.clear();
        double total = 0;
        for (uint64_t at = 1104 + step; at < 1104 + 6000; at += step) {
            h.poll(at);
            for (auto const& action : h.actions)
                total += action.type == Type::MomentumUpdate ? action.dy : 0;
            h.clear();
        }
        return total;
    };
    // Each poll covers the exact integral, so the poll rate does not matter. The
    // only difference is that a coarse poll notices the stop threshold up to one
    // period late: at most ~v_stop * tau * (1 - exp(-0.12 / tau)), about 3 px.
    CHECK(near(run(16), run(120), 5.0));
}

void test_pinch()
{
    Harness h;
    h.touch(1000, { { 1, 100, 300, State::Pressed } });
    h.touch(1010, { { 2, 300, 300, State::Pressed } }); // 200 px apart
    CHECK(h.actions.empty());
    h.touch(1020, { { 1, 95, 300, State::Moved }, { 2, 305, 300, State::Moved } }); // 210: inside the pinch slop of 6? no, 10 > 6
    CHECK(h.count(Type::PinchUpdate) == 1);
    h.touch(1030, { { 1, 50, 300, State::Moved }, { 2, 350, 300, State::Moved } }); // 300 apart
    double scale = 1;
    for (auto const& action : h.actions) {
        if (action.type == Type::PinchUpdate) {
            scale *= 1 + action.scale_delta;
            CHECK(near(action.x, 200) && near(action.y, 300)); // anchored at the centre of the fingers
        }
    }
    CHECK(near(scale, 1.5, 1e-9)); // 200 -> 300 overall
    CHECK(h.count(Type::ScrollUpdate) == 0); // the centre did not move
    h.touch(1040, { { 1, 50, 300, State::Released } });
    h.touch(1050, { { 2, 350, 300, State::Released } });
    CHECK(h.count(Type::Tap) == 0);
    CHECK(!h.recognizer.needs_polling());
}

void test_pinch_shrinks()
{
    Harness h;
    h.touch(1000, { { 1, 100, 300, State::Pressed } });
    h.touch(1010, { { 2, 500, 300, State::Pressed } }); // 400 apart
    h.touch(1020, { { 1, 200, 300, State::Moved }, { 2, 400, 300, State::Moved } }); // 200 apart
    double scale = 1;
    for (auto const& action : h.actions)
        scale *= action.type == Type::PinchUpdate ? 1 + action.scale_delta : 1;
    CHECK(near(scale, 0.5, 1e-9));
}

void test_two_finger_pan()
{
    Harness h;
    h.touch(1000, { { 1, 100, 300, State::Pressed } });
    h.touch(1010, { { 2, 200, 300, State::Pressed } });
    h.touch(1020, { { 1, 100, 250, State::Moved }, { 2, 200, 250, State::Moved } }); // both up by 50, distance unchanged
    CHECK(h.count(Type::PinchUpdate) == 0);
    CHECK(h.count(Type::ScrollUpdate) == 1);
    CHECK(near(h.actions[0].dy, -50) && near(h.actions[0].dx, 0));
}

void test_pan_becomes_pinch()
{
    Harness h;
    h.touch(1000, { { 1, 100, 400, State::Pressed } });
    h.touch(1016, { { 1, 100, 350, State::Moved } });
    h.touch(1032, { { 1, 100, 300, State::Moved } });
    CHECK(h.count(Type::ScrollUpdate) == 2);
    h.clear();
    h.touch(1040, { { 2, 300, 300, State::Pressed } });
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::ScrollEnd && !h.actions[0].fling); // the pan ends first
    h.clear();
    // The remaining finger after the pinch must not scroll or tap.
    h.touch(1100, { { 2, 300, 300, State::Released } });
    h.touch(1120, { { 1, 100, 200, State::Moved } });
    h.touch(1140, { { 1, 100, 200, State::Released } });
    CHECK(h.actions.empty());
    // A new touch works again.
    h.touch(1500, { { 3, 10, 10, State::Pressed } });
    h.touch(1520, { { 3, 10, 10, State::Released } });
    CHECK(h.count(Type::Tap) == 1);
}

void test_touch_stops_momentum_without_click()
{
    Harness h;
    h.touch(1000, { { 1, 0, 500, State::Pressed } });
    for (int i = 1; i <= 6; ++i)
        h.touch(1000 + i * 16, { { 1, 0, 500 - i * 30.0, State::Moved } });
    h.touch(1104, { { 1, 0, 320, State::Released } });
    h.poll(1120);
    h.clear();
    h.touch(1200, { { 2, 40, 40, State::Pressed } });
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::MomentumEnd);
    CHECK(!h.recognizer.needs_polling()); // no long press for the touch that stopped the fling
    h.poll(2000);
    h.touch(2010, { { 2, 40, 40, State::Released } });
    CHECK(h.count(Type::Tap) == 0 && h.count(Type::LongPress) == 0);
    // The following touch behaves normally.
    h.touch(3000, { { 3, 5, 5, State::Pressed } });
    h.touch(3050, { { 3, 5, 5, State::Released } });
    CHECK(h.count(Type::Tap) == 1);
}

void test_cancel()
{
    Harness h;
    h.touch(1000, { { 1, 100, 100, State::Pressed } });
    h.touch(1016, { { 1, 100, 60, State::Moved } });
    h.clear();
    h.recognizer.cancel(h.actions);
    CHECK(h.actions.size() == 1 && h.actions[0].type == Type::ScrollEnd && !h.actions[0].fling);
    h.clear();
    h.touch(1100, { { 1, 100, 60, State::Released } }); // late release after cancel
    CHECK(h.actions.empty());

    // Cancelling a momentum scroll ends it.
    Harness m;
    m.touch(1000, { { 1, 0, 500, State::Pressed } });
    for (int i = 1; i <= 6; ++i)
        m.touch(1000 + i * 16, { { 1, 0, 500 - i * 30.0, State::Moved } });
    m.touch(1104, { { 1, 0, 320, State::Released } });
    m.clear();
    m.recognizer.cancel(m.actions);
    CHECK(m.actions.size() == 1 && m.actions[0].type == Type::MomentumEnd);
    CHECK(!m.recognizer.needs_polling());
}

void test_third_finger_is_ignored()
{
    Harness h;
    h.touch(1000, { { 1, 100, 300, State::Pressed } });
    h.touch(1010, { { 2, 300, 300, State::Pressed } });
    h.touch(1020, { { 3, 500, 500, State::Pressed } });
    h.touch(1030, { { 1, 50, 300, State::Moved }, { 2, 350, 300, State::Moved }, { 3, 900, 900, State::Moved } });
    CHECK(h.count(Type::PinchUpdate) == 1);
    h.touch(1040, { { 3, 900, 900, State::Released } });
    h.touch(1050, { { 1, 50, 300, State::Released } });
    h.touch(1060, { { 2, 350, 300, State::Released } });
    CHECK(h.count(Type::Tap) == 0 && !h.recognizer.needs_polling());
}

void test_pan_stays_a_pan_after_slop()
{
    Harness h;
    h.touch(1000, { { 1, 100, 100, State::Pressed } });
    h.touch(1016, { { 1, 100, 60, State::Moved } });
    h.touch(1032, { { 1, 100, 100, State::Moved } }); // back at the start: still a pan, not a tap
    h.touch(1048, { { 1, 100, 100, State::Released } });
    CHECK(h.count(Type::Tap) == 0 && h.count(Type::ScrollEnd) == 1);
}

void test_duplicate_press_and_unknown_release()
{
    Harness h;
    h.touch(1000, { { 1, 10, 10, State::Pressed } });
    h.touch(1001, { { 1, 10, 10, State::Pressed } });
    h.touch(1002, { { 9, 10, 10, State::Released } });
    h.touch(1003, { { 1, 10, 10, State::Released } });
    CHECK(h.count(Type::Tap) == 1);
}

}

int main()
{
    test_tap();
    test_long_press();
    test_pan_without_fling();
    test_fling_momentum();
    test_diagonal_fling_keeps_direction();
    test_late_polls_do_not_change_total();
    test_pinch();
    test_pinch_shrinks();
    test_two_finger_pan();
    test_pan_becomes_pinch();
    test_touch_stops_momentum_without_click();
    test_cancel();
    test_third_finger_is_ignored();
    test_pan_stays_a_pan_after_slop();
    test_duplicate_press_and_unknown_release();
    std::printf("touch-gestures: %d checks passed\n", checks);
    return 0;
}
