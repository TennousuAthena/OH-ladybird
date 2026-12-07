// SPDX-License-Identifier: BSD-2-Clause
#include "OhosTouchGestureRecognizer.h"

#include <algorithm>
#include <cmath>
#include <cstddef>

namespace Ladybird::OHOS {

namespace {

double distance_between(double x1, double y1, double x2, double y2)
{
    return std::hypot(x2 - x1, y2 - y1);
}

}

TouchGestureRecognizer::TouchGestureRecognizer(GestureConfig config)
    : m_config(config)
{
}

TouchGestureRecognizer::Finger* TouchGestureRecognizer::find_finger(int id)
{
    for (auto& finger : m_fingers) {
        if (finger.id == id)
            return &finger;
    }
    return nullptr;
}

void TouchGestureRecognizer::reset()
{
    m_mode = Mode::Idle;
    m_fingers.clear();
    m_suppress_tap = false;
    m_velocity_samples.clear();
    m_pinch_active = false;
    m_pan_active = false;
}

bool TouchGestureRecognizer::needs_polling() const
{
    if (m_mode == Mode::Momentum)
        return true;
    return m_mode == Mode::Pending && !m_suppress_tap;
}

void TouchGestureRecognizer::handle_touch(uint64_t now_ms, std::span<TouchSample const> samples, std::vector<GestureAction>& actions)
{
    for (auto const& sample : samples) {
        if (sample.state == TouchSample::State::Pressed)
            on_press(now_ms, sample, actions);
    }

    bool moved = false;
    for (auto const& sample : samples) {
        if (sample.state == TouchSample::State::Pressed)
            continue;
        if (auto* finger = find_finger(sample.id)) {
            if (finger->x != sample.x || finger->y != sample.y)
                moved = true;
            finger->x = sample.x;
            finger->y = sample.y;
        }
    }
    if (moved)
        on_move(now_ms, actions);

    for (auto const& sample : samples) {
        if (sample.state == TouchSample::State::Released)
            on_release(now_ms, sample.id, actions);
    }
}

void TouchGestureRecognizer::on_press(uint64_t now, TouchSample const& sample, std::vector<GestureAction>& actions)
{
    if (m_mode == Mode::Momentum) {
        // Touching a flinging page stops it and nothing else.
        actions.push_back({ .type = GestureAction::Type::MomentumEnd, .x = m_momentum_x, .y = m_momentum_y });
        m_mode = Mode::Idle;
        m_suppress_tap = true;
    }

    if (find_finger(sample.id))
        return;
    m_fingers.push_back({ sample.id, sample.x, sample.y });

    if (m_fingers.size() == 1) {
        m_mode = Mode::Pending;
        m_start_x = m_last_x = sample.x;
        m_start_y = m_last_y = sample.y;
        m_press_time = now;
        m_velocity_samples.clear();
        add_velocity_sample(now, sample.x, sample.y);
        return;
    }

    if (m_fingers.size() == 2) {
        switch (m_mode) {
        case Mode::Panning:
            actions.push_back({ .type = GestureAction::Type::ScrollEnd, .x = m_last_x, .y = m_last_y });
            [[fallthrough]];
        case Mode::Pending:
            begin_pinch();
            m_mode = Mode::Pinching;
            break;
        case Mode::LongPressed:
            // The context menu is already open.
            m_mode = Mode::Ignoring;
            break;
        default:
            break;
        }
    }
    // Further fingers do not take part in any gesture.
}

void TouchGestureRecognizer::begin_pinch()
{
    auto const& a = m_fingers[0];
    auto const& b = m_fingers[1];
    m_pinch_start_distance = m_pinch_previous_distance = distance_between(a.x, a.y, b.x, b.y);
    m_pan_start_x = m_pan_last_x = (a.x + b.x) / 2;
    m_pan_start_y = m_pan_last_y = (a.y + b.y) / 2;
    m_pinch_active = false;
    m_pan_active = false;
}

void TouchGestureRecognizer::add_velocity_sample(uint64_t now, double x, double y)
{
    m_velocity_samples.push_back({ now, x, y });
    // Keep the history bounded; only the last velocity_window_ms matter.
    while (m_velocity_samples.size() > 1 && now - m_velocity_samples.front().time > m_config.velocity_window_ms * 2)
        m_velocity_samples.erase(m_velocity_samples.begin());
}

void TouchGestureRecognizer::on_move(uint64_t now, std::vector<GestureAction>& actions)
{
    switch (m_mode) {
    case Mode::Pending: {
        auto const& finger = m_fingers[0];
        add_velocity_sample(now, finger.x, finger.y);
        if (distance_between(m_start_x, m_start_y, finger.x, finger.y) <= m_config.touch_slop)
            break;
        // The distance travelled inside the slop is included in the first
        // update, so the page does not lag behind the finger.
        m_mode = Mode::Panning;
        actions.push_back({ .type = GestureAction::Type::ScrollUpdate, .x = finger.x, .y = finger.y, .dx = finger.x - m_last_x, .dy = finger.y - m_last_y });
        m_last_x = finger.x;
        m_last_y = finger.y;
        break;
    }
    case Mode::Panning: {
        auto const& finger = m_fingers[0];
        add_velocity_sample(now, finger.x, finger.y);
        auto dx = finger.x - m_last_x;
        auto dy = finger.y - m_last_y;
        if (dx != 0 || dy != 0)
            actions.push_back({ .type = GestureAction::Type::ScrollUpdate, .x = finger.x, .y = finger.y, .dx = dx, .dy = dy });
        m_last_x = finger.x;
        m_last_y = finger.y;
        break;
    }
    case Mode::Pinching: {
        if (m_fingers.size() < 2)
            break;
        auto const& a = m_fingers[0];
        auto const& b = m_fingers[1];
        auto distance = distance_between(a.x, a.y, b.x, b.y);
        auto center_x = (a.x + b.x) / 2;
        auto center_y = (a.y + b.y) / 2;

        if (!m_pan_active && distance_between(m_pan_start_x, m_pan_start_y, center_x, center_y) > m_config.touch_slop)
            m_pan_active = true;
        if (!m_pinch_active && std::abs(distance - m_pinch_start_distance) > m_config.pinch_slop)
            m_pinch_active = true;

        if (m_pinch_active && m_pinch_previous_distance > 0 && distance != m_pinch_previous_distance) {
            actions.push_back({ .type = GestureAction::Type::PinchUpdate, .x = center_x, .y = center_y, .scale_delta = distance / m_pinch_previous_distance - 1 });
            m_pinch_previous_distance = distance;
        }
        if (m_pan_active) {
            auto dx = center_x - m_pan_last_x;
            auto dy = center_y - m_pan_last_y;
            if (dx != 0 || dy != 0)
                actions.push_back({ .type = GestureAction::Type::ScrollUpdate, .x = center_x, .y = center_y, .dx = dx, .dy = dy });
            m_pan_last_x = center_x;
            m_pan_last_y = center_y;
        }
        break;
    }
    default:
        break;
    }
}

void TouchGestureRecognizer::on_release(uint64_t now, int id, std::vector<GestureAction>& actions)
{
    size_t index = 0;
    while (index < m_fingers.size() && m_fingers[index].id != id)
        ++index;
    if (index == m_fingers.size())
        return;

    switch (m_mode) {
    case Mode::Pending:
        if (!m_suppress_tap)
            actions.push_back({ .type = GestureAction::Type::Tap, .x = m_start_x, .y = m_start_y });
        break;
    case Mode::Panning: {
        double vx = 0;
        double vy = 0;
        auto fling = false;
        if (m_velocity_samples.size() >= 2) {
            auto const& last = m_velocity_samples.back();
            if (now < last.time || now - last.time <= m_config.stale_velocity_ms) {
                auto first_index = m_velocity_samples.size() - 1;
                while (first_index > 0 && last.time - m_velocity_samples[first_index - 1].time <= m_config.velocity_window_ms)
                    --first_index;
                auto const& first = m_velocity_samples[first_index];
                auto elapsed = last.time - first.time;
                if (elapsed > 0) {
                    vx = (last.x - first.x) * 1000.0 / static_cast<double>(elapsed);
                    vy = (last.y - first.y) * 1000.0 / static_cast<double>(elapsed);
                    auto speed = std::hypot(vx, vy);
                    if (speed >= m_config.min_fling_velocity) {
                        if (speed > m_config.max_fling_velocity) {
                            vx *= m_config.max_fling_velocity / speed;
                            vy *= m_config.max_fling_velocity / speed;
                        }
                        fling = true;
                    }
                }
            }
        }
        actions.push_back({ .type = GestureAction::Type::ScrollEnd, .x = m_last_x, .y = m_last_y, .fling = fling });
        if (fling) {
            m_mode = Mode::Momentum;
            m_fling_vx = vx;
            m_fling_vy = vy;
            m_momentum_start_us = now * 1000ULL;
            m_momentum_last_t = 0;
            m_momentum_x = m_last_x;
            m_momentum_y = m_last_y;
        }
        break;
    }
    case Mode::Pinching:
        // Losing either of the two tracked fingers ends the gesture. The
        // remaining finger must not turn into a tap or a pan.
        if (index < 2)
            m_mode = Mode::Ignoring;
        break;
    default:
        break;
    }

    m_fingers.erase(m_fingers.begin() + static_cast<std::ptrdiff_t>(index));
    if (m_fingers.empty()) {
        if (m_mode != Mode::Momentum)
            m_mode = Mode::Idle;
        m_suppress_tap = false;
        m_velocity_samples.clear();
        m_pinch_active = false;
        m_pan_active = false;
    }
}

uint64_t TouchGestureRecognizer::long_press_remaining_ms(uint64_t now_ms) const
{
    if (m_mode != Mode::Pending || m_suppress_tap)
        return 0;
    if (now_ms >= m_press_time && now_ms - m_press_time >= m_config.long_press_ms)
        return 1;
    uint64_t elapsed = now_ms >= m_press_time ? now_ms - m_press_time : 0;
    return m_config.long_press_ms - elapsed;
}

void TouchGestureRecognizer::poll(uint64_t now_ms, std::vector<GestureAction>& actions)
{
    poll_us(now_ms * 1000ULL, actions);
}

void TouchGestureRecognizer::poll_us(uint64_t now_us, std::vector<GestureAction>& actions)
{
    auto const now_ms = now_us / 1000ULL;
    if (m_mode == Mode::Pending && !m_suppress_tap) {
        if (now_ms >= m_press_time && now_ms - m_press_time >= m_config.long_press_ms) {
            actions.push_back({ .type = GestureAction::Type::LongPress, .x = m_start_x, .y = m_start_y });
            m_mode = Mode::LongPressed;
        }
        return;
    }

    if (m_mode != Mode::Momentum)
        return;

    auto const tau = m_config.fling_time_constant_ms / 1000.0;
    auto const t = now_us > m_momentum_start_us ? static_cast<double>(now_us - m_momentum_start_us) / 1'000'000.0 : 0.0;
    if (t < m_momentum_last_t)
        return;
    // Velocity decays as v0 * exp(-t / tau); the distance covered between two
    // polls is the exact integral, so late polls do not change the total.
    auto const travelled = tau * (std::exp(-m_momentum_last_t / tau) - std::exp(-t / tau));
    auto const dx = m_fling_vx * travelled;
    auto const dy = m_fling_vy * travelled;
    m_momentum_last_t = t;
    if (dx != 0 || dy != 0)
        actions.push_back({ .type = GestureAction::Type::MomentumUpdate, .x = m_momentum_x, .y = m_momentum_y, .dx = dx, .dy = dy });

    auto const speed = std::hypot(m_fling_vx, m_fling_vy) * std::exp(-t / tau);
    if (speed < m_config.stop_velocity) {
        actions.push_back({ .type = GestureAction::Type::MomentumEnd, .x = m_momentum_x, .y = m_momentum_y });
        m_mode = Mode::Idle;
    }
}

void TouchGestureRecognizer::cancel(std::vector<GestureAction>& actions)
{
    if (m_mode == Mode::Panning)
        actions.push_back({ .type = GestureAction::Type::ScrollEnd, .x = m_last_x, .y = m_last_y });
    else if (m_mode == Mode::Momentum)
        actions.push_back({ .type = GestureAction::Type::MomentumEnd, .x = m_momentum_x, .y = m_momentum_y });
    reset();
}

void TouchGestureRecognizer::stop_momentum()
{
    if (m_mode == Mode::Momentum)
        m_mode = Mode::Idle;
}

}
