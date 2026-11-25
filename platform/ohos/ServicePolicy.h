// SPDX-License-Identifier: BSD-2-Clause
#pragma once

namespace Ladybird::OHOS {
// Process-local, immutable launch policy. The UI sets this before launching
// services; a child sets it only after validating the NCP envelope and token.
// Packaging the experimental capability never enables it by itself.
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigureExperimentalWebGL(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdExperimentalWebGLEnabled();
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigureBatchedWebGLReadback(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdBatchedWebGLReadbackEnabled();
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigurePageGpuPainting(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdPageGpuPaintingEnabled();
// A process/session circuit breaker does not alter the saved opt-in. The UI
// disables subsequent GPU helper launches after a failure or helper restart.
extern "C" __attribute__((visibility("default"))) bool LadybirdPageGpuPaintingActive();
extern "C" __attribute__((visibility("default"))) void LadybirdDisablePageGpuPainting();
// Controlled faults are accepted only in explicit GPU measurement launches.
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigurePageGpuFault(unsigned);
extern "C" __attribute__((visibility("default"))) unsigned LadybirdPageGpuFault();
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigurePaintingMetrics(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdPaintingMetricsEnabled();
// Development-only, per-run bridge selection. It is not the GPU image-sharing
// preference and does not change painting or saved consent.
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigureCompositorIpc(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdCompositorIpcEnabled();
extern "C" __attribute__((visibility("default"))) bool LadybirdConfigureGpuImageSharing(bool enabled);
extern "C" __attribute__((visibility("default"))) bool LadybirdGpuImageSharingActive();
extern "C" __attribute__((visibility("default"))) void LadybirdDisableGpuImageSharing();
using PaintingDiagnostic = void (*)(char const*);
using WebContentReadyObserver = void (*)(char const*);
extern "C" __attribute__((visibility("default"))) void LadybirdSetWebContentReadyObserver(WebContentReadyObserver);
extern "C" __attribute__((visibility("default"))) void LadybirdReportWebContentReady(char const*);
extern "C" __attribute__((visibility("default"))) void LadybirdSetPaintingDiagnostic(PaintingDiagnostic);
extern "C" __attribute__((visibility("default"))) void LadybirdReportPaintingDiagnostic(char const*);
inline bool compositor_has_independent_uid()
{
    return !(LadybirdExperimentalWebGLEnabled() || LadybirdPageGpuPaintingActive());
}
}
