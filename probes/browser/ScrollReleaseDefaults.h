#pragma once

// Fixed release values for window/refresh tuning that is no longer a user setting. Each was measured on HAD-W32
// against all of them off (programmatic scroll, OS PresentFence, alternating pairs); see
// docs/experimental-features-1130.md. Diagnostic runs can still override them on the command line.
static constexpr bool default_partial_repaint = false;
static constexpr bool default_frame_scheduling = false;
static constexpr bool default_high_refresh_window = false;
static constexpr bool default_stride_copy = false;
static constexpr bool default_early_vsync = false;
