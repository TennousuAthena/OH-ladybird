// SPDX-License-Identifier: BSD-2-Clause
#include "ServicePolicy.h"
#include <atomic>

namespace Ladybird::OHOS {
static std::atomic<int> s_policy { -1 };
static std::atomic<int> s_batched_readback { -1 };
static std::atomic<int> s_page_gpu { -1 };
static std::atomic<bool> s_page_gpu_disabled { false };
static std::atomic<int> s_page_gpu_fault { -1 };
static std::atomic<int> s_painting_metrics { -1 };
static std::atomic<int> s_compositor_ipc { -1 };
static std::atomic<int> s_gpu_image_sharing { -1 };
static std::atomic<bool> s_gpu_image_sharing_disabled { false };
static std::atomic<PaintingDiagnostic> s_diagnostic { nullptr };
static std::atomic<WebContentReadyObserver> s_web_content_observer { nullptr };

void LadybirdSetWebContentReadyObserver(WebContentReadyObserver observer)
{
    s_web_content_observer.store(observer);
}

void LadybirdReportWebContentReady(char const* record)
{
    if (auto observer = s_web_content_observer.load()) observer(record);
}

bool LadybirdConfigureExperimentalWebGL(bool enabled)
{
#ifndef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
    if (enabled)
        return false;
#endif
    int unconfigured = -1;
    return s_policy.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}

bool LadybirdExperimentalWebGLEnabled()
{
    return s_policy.load() == 1;
}

bool LadybirdConfigureBatchedWebGLReadback(bool enabled)
{
#ifndef OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX
    if (enabled) return false;
#endif
    int unconfigured = -1;
    return s_batched_readback.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}

bool LadybirdBatchedWebGLReadbackEnabled()
{
    return s_batched_readback.load() == 1;
}

bool LadybirdConfigurePageGpuPainting(bool enabled)
{
#ifndef OHOS_SKIA_GLES
    if (enabled) return false;
#endif
    int unconfigured = -1;
    return s_page_gpu.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}

bool LadybirdPageGpuPaintingEnabled() { return s_page_gpu.load() == 1; }
bool LadybirdPageGpuPaintingActive() { return LadybirdPageGpuPaintingEnabled() && !s_page_gpu_disabled.load(); }
void LadybirdDisablePageGpuPainting() { s_page_gpu_disabled.store(true); }

bool LadybirdConfigurePageGpuFault(unsigned fault)
{
    if (fault > 2 || (fault && (!LadybirdPageGpuPaintingActive() || !LadybirdPaintingMetricsEnabled()))) return false;
    int unconfigured = -1;
    return s_page_gpu_fault.compare_exchange_strong(unconfigured, static_cast<int>(fault))
        || unconfigured == static_cast<int>(fault);
}

unsigned LadybirdPageGpuFault() { return s_page_gpu_fault.load() > 0 ? static_cast<unsigned>(s_page_gpu_fault.load()) : 0; }

bool LadybirdConfigurePaintingMetrics(bool enabled)
{
    int unconfigured = -1;
    return s_painting_metrics.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}

bool LadybirdPaintingMetricsEnabled() { return s_painting_metrics.load() == 1; }

bool LadybirdConfigureCompositorIpc(bool enabled)
{
    if (enabled && compositor_has_independent_uid()) return false;
    int unconfigured = -1;
    return s_compositor_ipc.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}
bool LadybirdCompositorIpcEnabled()
{
    // A GPU fault may require a new independent-UID CPU Compositor. Keep that
    // original isolation and launch path even when this diagnostic was requested.
    return s_compositor_ipc.load() == 1 && !compositor_has_independent_uid();
}

bool LadybirdConfigureGpuImageSharing(bool enabled)
{
#ifndef OHOS_SKIA_GLES
    if (enabled) return false;
#endif
    if (enabled && (!LadybirdPageGpuPaintingActive() || !LadybirdCompositorIpcEnabled())) return false;
    int unconfigured = -1;
    return s_gpu_image_sharing.compare_exchange_strong(unconfigured, enabled ? 1 : 0)
        || unconfigured == (enabled ? 1 : 0);
}
bool LadybirdGpuImageSharingActive()
{
    return s_gpu_image_sharing.load() == 1 && !s_gpu_image_sharing_disabled.load()
        && LadybirdPageGpuPaintingActive() && LadybirdCompositorIpcEnabled();
}
void LadybirdDisableGpuImageSharing() { s_gpu_image_sharing_disabled.store(true); }

void LadybirdSetPaintingDiagnostic(PaintingDiagnostic callback)
{
    PaintingDiagnostic unset = nullptr;
    s_diagnostic.compare_exchange_strong(unset, callback);
}

void LadybirdReportPaintingDiagnostic(char const* text)
{
    if (auto callback = s_diagnostic.load()) callback(text);
}
}
