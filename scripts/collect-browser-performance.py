#!/usr/bin/env python3
"""Launch and collect a bounded performance run from this browser's own files."""
import argparse
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid

from refresh_window_capture import settings_hashes

PRIVATE = "/data/storage/el2/base/files/"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hdc", type=Path, default=Path(
        "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"))
    parser.add_argument("--device", required=True)
    parser.add_argument("--bundle", default="moe.kiwi.ladybird")
    parser.add_argument("--mode", choices=("baseline", "quiet"), required=True)
    parser.add_argument("--workload", choices=("canvas2d", "webgl2", "scroll", "smallregion", "gpu2d"), required=True)
    parser.add_argument("--partial-repaint", choices=("on", "off"), help="Per-run comparison override; does not change saved user settings")
    parser.add_argument("--webgl-readback", choices=("on", "off"), help="Per-run batched WebGL readback override")
    parser.add_argument("--disable-webgl", action="store_true", help="Temporarily turn WebGL off without changing its saved consent")
    parser.add_argument("--page-gpu", choices=("on", "off"), help="Per-run ordinary-page GPU painting override")
    parser.add_argument("--frame-timeline", action="store_true", help="Explicit sampled compositor-to-native-window diagnostics")
    parser.add_argument("--stride-copy", choices=("on", "off"), help="Per-run Qt raster copy override")
    parser.add_argument("--high-refresh", choices=("on", "off"), help="Per-run software window refresh hint")
    parser.add_argument("--preserve-webgl-setting", action="store_true", help="Require exact preservation of the existing WebGL consent file")
    parser.add_argument("--frame-scheduling", choices=("on", "off"), help="Per-run immediate native-window submission override")
    parser.add_argument("--window-submit-fault", action="store_true", help="Controlled first-submit failure to check the existing VSync fallback")
    parser.add_argument("--gpu-image-sharing", choices=("on", "off"), help="Run-only comparison of the independent GPU image sharing option")
    parser.add_argument("--native-compositor-ipc", action="store_true", help="Run-only native-object bridge diagnostic; does not enable image sharing")
    parser.add_argument("--expect-backing-store", action="store_true", help="Require the actual raster backing-store image from candidates that implement this capture")
    parser.add_argument("--hap", type=Path, required=True, help="Frozen installed candidate, recorded as provenance")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.]+", args.bundle):
        parser.error("Invalid bundle name")
    if args.gpu_image_sharing == "on" and args.page_gpu != "on":
        parser.error("GPU image sharing requires --page-gpu on")
    if args.native_compositor_ipc and args.disable_webgl and args.page_gpu != "on":
        parser.error("Native Compositor IPC requires existing GPU consent and a shared Compositor")
    # Refuse to mix a new run with previously accepted evidence.
    args.output_dir.mkdir(parents=True, exist_ok=False)

    def run(*arguments, optional=False):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments],
                                capture_output=True, text=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout or "error:" in result.stdout.lower():
            if optional:
                return None
            raise RuntimeError((result.stdout + result.stderr).strip())
        return result.stdout.strip()

    def remote(*arguments):
        return run("shell", shlex.join(arguments))

    def receive(name, optional=False):
        return run("file", "recv", "-b", args.bundle, PRIVATE + name,
                   str(args.output_dir / name), optional=optional)

    original_exception_hook = sys.excepthook

    def preserve_failure(kind, error, traceback):
        # External restoration starts a fresh app and truncates its log. Keep
        # this failed run's own files before control returns to that wrapper.
        failure = args.output_dir / "failure-before-restoration"
        failure.mkdir(exist_ok=True)
        captured = {}
        for name in ("browser-loader-report.json", "browser-startup.log", "browser-performance-report.json"):
            try:
                result = run("file", "recv", "-b", args.bundle, PRIVATE + name, str(failure / name), optional=True)
                captured[name] = result is not None
            except Exception:
                captured[name] = False
        (failure / "failure.json").write_text(json.dumps({"error": str(error), "captured": captured}, indent=2) + "\n")
        original_exception_hook(kind, error, traceback)

    sys.excepthook = preserve_failure

    webgl_before = None
    if args.preserve_webgl_setting:
        run("file", "recv", "-b", args.bundle, PRIVATE + "browser-experimental.json",
            str(args.output_dir / "webgl-setting-before.json"))
        webgl_before = (args.output_dir / "webgl-setting-before.json").read_bytes()
    remote("aa", "force-stop", args.bundle)
    for _ in range(30):
        if not remote("pidof", args.bundle):
            break
        time.sleep(.1)
    else:
        raise RuntimeError("Previous browser did not stop")
    launch_args = ["--performance-" + args.mode, "--performance-workload=" + args.workload]
    experiment = None
    if args.high_refresh is not None or args.stride_copy is not None:
        if args.bundle != 'moe.kiwi.ladybird':
            parser.error('Window experiment requires the Ladybird bundle')
        experiment = dict(runId=uuid.uuid4().hex, highRefresh=args.high_refresh, strideCopy=args.stride_copy,
                          settingsBefore=settings_hashes(run))
        (args.output_dir / 'window-experiment.json').write_text(json.dumps(experiment, indent=2))
        launch_args.append('--diagnostic-run-id=' + experiment['runId'])
    if args.high_refresh is not None:
        launch_args.append('--performance-high-refresh=' + args.high_refresh)
    if args.stride_copy is not None:
        launch_args.append("--performance-stride-copy=" + args.stride_copy)
    if args.partial_repaint is not None:
        launch_args.append("--performance-partial-repaint=" + args.partial_repaint)
    if args.webgl_readback is not None:
        launch_args.append("--performance-webgl-readback=" + args.webgl_readback)
    if args.page_gpu is not None:
        launch_args.append("--performance-page-gpu=" + args.page_gpu)
    if args.gpu_image_sharing is not None:
        launch_args.append("--performance-gpu-image-sharing=" + args.gpu_image_sharing)
    if args.disable_webgl:
        launch_args.append("--performance-disable-webgl")
    if args.frame_timeline:
        launch_args.append("--performance-frame-timeline")
    if args.native_compositor_ipc:
        launch_args.append("--native-compositor-ipc")
    if args.frame_scheduling is not None:
        launch_args.append("--performance-frame-scheduling=" + args.frame_scheduling)
    if args.window_submit_fault:
        if args.frame_scheduling != "on":
            parser.error("--window-submit-fault requires --frame-scheduling on")
        launch_args.append("--performance-window-submit-fault")
    argv = json.dumps(launch_args, separators=(",", ":"))
    started = time.monotonic()
    launch_output = remote("aa", "start", "-a", "QAbility", "-b", args.bundle, "-m", "entry",
                           "--ps", "io.qt.appArgsJson", argv)
    (args.output_dir / "aa-start.txt").write_text(launch_output + "\n")
    startup_trace = []
    while time.monotonic() - started < 30:
        pid_text = remote("pidof", args.bundle)
        startup_trace.append({"elapsedMs": round((time.monotonic()-started)*1000), "pid": pid_text})
        (args.output_dir / "startup-trace.json").write_text(json.dumps(startup_trace, indent=2) + "\n")
        if pid_text.isdecimal():
            break
        time.sleep(1)
    else:
        raise RuntimeError("No current browser PID within 30 seconds")
    pid = int(pid_text)
    print(f"Measuring {args.workload}/{args.mode}, browser PID {pid}", flush=True)
    deadline = time.monotonic() + 80
    report = {}
    while time.monotonic() < deadline:
        if receive("browser-performance-report.json", optional=True) is not None:
            try:
                report = json.loads((args.output_dir / "browser-performance-report.json").read_text())
            except (ValueError, OSError):
                report = {}
            if report.get("pid") == pid and report.get("complete") is True:
                break
        time.sleep(3)
    else:
        raise RuntimeError("Current PID did not complete the bounded measurement")
    for name in ("browser-loader-report.json", "browser-media-capabilities.json",
                 "browser-startup.log", "browser-performance-window.png"):
        receive(name)
    backing_png = None
    if args.expect_backing_store:
        receive("browser-performance-backing-store.png")
        backing_png = (args.output_dir / "browser-performance-backing-store.png").read_bytes()
    loader = json.loads((args.output_dir / "browser-loader-report.json").read_text())
    if args.stride_copy is not None and loader.get("strideCopyRequested") is not (args.stride_copy == "on"):
        raise RuntimeError("Qt stride-copy override does not match launch request")
    capabilities = json.loads((args.output_dir / "browser-media-capabilities.json").read_text())
    log = (args.output_dir / "browser-startup.log").read_text(errors="replace")
    ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1]) for line in log.splitlines()
             if "OHLadybird.NativeReady " in line]
    compositor_pids = {item.get("pid") for item in ready if item.get("role") == "Compositor"}
    timing = []
    for line in log.splitlines():
        match = re.search(r"NativeGraphics PID (\d+): PERF WebGLPresent (.*)", line)
        if match and int(match[1]) in compositor_pids:
            timing.append({key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", match[2])})
    # The first two windows can overlap startup/warmup. Preserve every raw
    # window; summarize only the later ones and state the interval limitation.
    stable = timing[2:]
    count = sum(item["count"] for item in stable)
    native = {"rawWindows": timing, "summaryWindows": len(stable), "calls": count,
              "scope": "CPU wall time; later 5-second windows, not exactly aligned to the Qt interval or displayed FPS"}
    if count:
        native.update({"meanFinishUs": sum(item["finishTotalUs"] for item in stable) / count,
                       "meanReadbackUs": sum(item["readbackTotalUs"] for item in stable) / count,
                       "maxFinishUs": max(item["finishMaxUs"] for item in stable),
                       "maxReadbackUs": max(item["readbackMaxUs"] for item in stable)})
    skia_windows, page_windows, gpu_contexts = [], [], []
    for line in log.splitlines():
        match = re.search(r"NativeGraphics PID (\d+): (.*)", line)
        if not match or int(match[1]) not in compositor_pids:
            continue
        detail = match[2]
        if "SkiaGpu backend=GLES" in detail:
            gpu_contexts.append(detail)
        values = {key: int(value) for key, value in re.findall(r"(\w+)=(\d+)", detail)}
        if detail.startswith("PERF SkiaGpu "):
            skia_windows.append(values)
        if detail.startswith("PERF PagePainting "):
            page_windows.append(values)
    def later_summary(windows, fields, counter="count"):
        later = windows[2:]
        count = sum(item.get(counter, 0) for item in later)
        result = {"rawWindows": windows, "calls": count, "summaryWindows": len(later),
                  "scope": "CPU wall time of platform prepare/flush and GPU bitmap readback; later 5-second windows, not displayed FPS or hardware GPU timestamps"}
        if count:
            for label, key in fields.items():
                result[label] = sum(item.get(key, 0) for item in later) / count
        return result
    page_timing = later_summary(page_windows, {"meanPrepareUs": "prepareTotalUs", "meanSubmitUs": "submitTotalUs"})
    gpu_timing = later_summary(skia_windows, {"meanSubmitUs": "submitTotalUs"})
    gpu_timing["gpuContextDiagnostics"] = gpu_contexts
    gpu_reads = sum(item.get("readbackCount", 0) for item in skia_windows[2:])
    if gpu_reads:
        gpu_timing["meanReadbackUs"] = sum(item.get("readbackTotalUs", 0) for item in skia_windows[2:]) / gpu_reads
    gpu_timing["readbacks"] = gpu_reads
    png = (args.output_dir / "browser-performance-window.png").read_bytes()
    spec = importlib.util.spec_from_file_location("browser_png", Path(__file__).with_name("collect-browser-device.py"))
    png_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(png_module)
    titles = [item.get("title", "") for item in report.get("windows", [])]
    title = re.search(r"OH-PERF " + args.workload + r" frames=(\d+) elapsed=(\d+) errors=(\d+)", " ".join(titles))
    errors = [line for line in log.splitlines() if any(marker in line for marker in (
        "process crashed!", "returned an error:", "Runtime error:", "VERIFICATION FAILED:"))]
    painting = report.get("qtPainting", {})
    active_partial = report.get("performanceOptionsActive", {}).get("partialRepaint")
    timeline = None
    if args.frame_timeline:
        receive("browser-frame-timeline.json")
        timeline_spec = importlib.util.spec_from_file_location("frame_timeline", Path(__file__).with_name("analyze-frame-timeline.py"))
        timeline_module = importlib.util.module_from_spec(timeline_spec)
        timeline_spec.loader.exec_module(timeline_module)
        timeline = timeline_module.analyze(json.loads((args.output_dir / "browser-frame-timeline.json").read_text()), pid, compositor_pids)
        (args.output_dir / "frame-timeline-analysis.json").write_text(json.dumps(timeline, indent=2) + "\n")
    expected_sharing = args.gpu_image_sharing == "on"
    expected_ipc = args.native_compositor_ipc or expected_sharing
    sharing_metrics = report.get("gpuImageSharingDisplayMetricsBeforeEvidence", {})
    checks = {
        "currentPid": remote("pidof", args.bundle) == pid_text and loader.get("pid") == pid and capabilities.get("pid") == pid,
        "boundedComplete": report.get("complete") is True and 29_900_000 <= report.get("durationUs", 0) <= 45_000_000,
        "expectedModes": report.get("mode") == args.mode and report.get("workload") == args.workload,
        "fixtureAnimatedWithoutGlError": bool(title) and int(title[1]) > 0 and int(title[2]) >= 25_000 and int(title[3]) == 0,
        "heartbeatObserved": report.get("uiHeartbeatLateness", {}).get("samples", 0) > 500,
        "observerMeasured": report.get("windowObservation", {}).get("samples", 0) >= 4,
        "snapshotMode": (report.get("periodicSnapshot", {}).get("samples", 0) > 0) == (args.mode == "baseline"),
        "freshEvidenceImage": report.get("evidenceSnapshotSaved") is True and report.get("evidenceSnapshotPid") == pid and png_module.complete_png(png),
        "originalFrontend": loader.get("stage") == "executing upstream Qt frontend" and loader.get("performanceNavigationSent") is True and loader.get("performanceAddressCommitMatches") is True,
        "nativeServices": len(compositor_pids) == 1 and bool(ready) and all(item.get("parentPid") == pid for item in ready),
        "nativeCompositorIpcPolicy": loader.get("nativeCompositorIpcDiagnostic") is args.native_compositor_ipc
            and bool(ready) and all(item.get("nativeCompositorIpc") is (expected_ipc and item.get("role") == "Compositor")
                and item.get("nativeCompositorIpcOwnerVerified") is (expected_ipc and item.get("role") == "Compositor")
                and item.get("startupTokenVerified") is True and item.get("isolationVerified") is True for item in ready),
        "gpuImageSharingPolicy": loader.get("performanceOptionsActive", {}).get("gpuImageSharing") is expected_sharing
            and report.get("performanceOptionsActive", {}).get("gpuImageSharing") is expected_sharing
            and bool(ready) and all(item.get("gpuImageSharing") is (expected_sharing and item.get("role") == "Compositor") for item in ready),
        "noObservedFailure": not errors,
        "capabilityApiQueried": capabilities.get("apiAvailable") is True,
        "nativeWebGLTiming": args.workload != "webgl2" or count > 0,
        "qtPaintingObserved": painting.get("countersMonotonic") is True and painting.get("viewsBefore", 0) > 0
            and painting.get("viewsBefore") == painting.get("viewsAfter") and painting.get("paintEvents", 0) > 0,
        "partialRepaintPolicy": painting.get("partialRepaintEnabled") == active_partial
            and loader.get("performanceOptionsActive", {}).get("partialRepaint") == active_partial
            and (args.partial_repaint is None or active_partial == (args.partial_repaint == "on")),
    }
    if experiment is not None:
        experiment.update(pid=pid, settingsAfter=settings_hashes(run), effective=loader.get('performanceOptionsActive'),
                          saved=loader.get('performanceOptionsSaved'), strideCopyRequested=loader.get('strideCopyRequested'))
        checks['runIdMatches'] = loader.get('diagnosticRunId') == experiment['runId']
        checks['settingsPreserved'] = experiment['settingsBefore'] == experiment['settingsAfter']
        if args.high_refresh is not None:
            expected_hint = args.high_refresh == 'on'
            checks['highRefreshReadback'] = (loader.get('highRefreshWindowCommandLineOverride') is expected_hint
                and loader.get('performanceOptionsActive', {}).get('highRefreshWindow') is expected_hint
                and report.get('performanceOptionsActive', {}).get('highRefreshWindow') is expected_hint)
        if timeline is not None:
            operations = {frame['nativeOperationStartNs'] for frame in timeline['frames'] if frame.get('usedContiguousCopy')}
            experiment['sampledContiguousCopies'] = len(operations)
            if args.stride_copy == 'off':
                checks['strideCopyDisabled'] = not operations
        (args.output_dir / 'window-experiment.json').write_text(json.dumps(experiment, indent=2))
    if expected_sharing:
        checks["actualSharedWindowDisplay"] = sharing_metrics.get("gpuFrames", 0) > 100 and sharing_metrics.get("errors") == 0
        checks["noMeasuredDisplayReadback"] = sharing_metrics.get("diagnosticReadbackBytes") == 0 and gpu_reads == 0
        checks["nativeSharedFrameProduction"] = "SkiaGpu imageSharing=produced" in log and "imageSharing=fallback" not in log
        checks["nativeWindowSharedBackend"] = bool(report.get("windows")) and all(w.get("nativeWindowGpuImageSharingBackend") is True for w in report["windows"])
    if args.expect_backing_store:
        checks["actualBackingStoreImage"] = (report.get("backingStoreEvidenceSaved") is True
            and report.get("backingStoreEvidencePid") == pid and png_module.complete_png(backing_png)
            and report.get("backingStorePixelRatio", 0) > 0 and bool(report.get("backingStoreViews")))
    if args.frame_timeline:
        checks["currentFrameTimeline"] = report.get("frameTimelineSaved") is True and report.get("frameTimelinePid") == pid and timeline["passed"]
        checks["nativeFrameTimelinePolicy"] = (loader.get("frameTimelineDiagnostic") is True
            and all(item.get("frameTimeline") is (item.get("role") == "Compositor")
                and (item.get("frameTimelineWarmupEndNs", 0) > 0) == (item.get("role") == "Compositor") for item in ready))
    if args.preserve_webgl_setting:
        run("file", "recv", "-b", args.bundle, PRIVATE + "browser-experimental.json",
            str(args.output_dir / "webgl-setting-after.json"))
        checks["exactWebGLConsentPreserved"] = webgl_before == (args.output_dir / "webgl-setting-after.json").read_bytes()
    if args.frame_scheduling is not None:
        expected = args.frame_scheduling == "on"
        windows = report.get("windows", [])
        checks["frameSchedulingPolicy"] = (report.get("performanceOptionsActive", {}).get("frameScheduling") is expected
            and loader.get("performanceOptionsActive", {}).get("frameScheduling") is expected
            and bool(windows) and all((w.get("frameSchedulingEffective") is False
                and bool(w.get("frameSchedulingInactiveReason"))) if expected_sharing else
                (w.get("nativeWindowVsyncEnabled") is (not expected or args.window_submit_fault)
                and w.get("nativeWindowSubmitFallback") is args.window_submit_fault
                and w.get("nativeWindowSubmitFaultConsumed") is args.window_submit_fault) for w in windows))
        checks["windowFaultDiagnosticPolicy"] = loader.get("windowSubmitFaultDiagnostic") is args.window_submit_fault
    if args.webgl_readback is not None:
        expected_readback = args.webgl_readback == "on"
        checks["batchedReadbackPolicy"] = (report.get("performanceOptionsActive", {}).get("batchedWebGLReadback") is expected_readback
            and loader.get("performanceOptionsActive", {}).get("batchedWebGLReadback") is expected_readback
            and len(compositor_pids) == 1 and all(item.get("batchedWebGLReadback") is expected_readback
                for item in ready if item.get("role") == "Compositor")
            and all(item.get("batchedWebGLReadback") is False for item in ready if item.get("role") != "Compositor"))
    if args.disable_webgl:
        checks["webglTemporarilyDisabled"] = loader.get("experimentalWebGLActive") is False and loader.get("experimentalWebGLCommandLineDisabled") is True and all(item.get("experimentalWebGL") is False for item in ready)
    if args.page_gpu is not None:
        expected_gpu = args.page_gpu == "on"
        checks["pageGpuPolicy"] = (report.get("performanceOptionsActive", {}).get("pageGpuPainting") is expected_gpu
            and loader.get("performanceOptionsActive", {}).get("pageGpuPainting") is expected_gpu
            and loader.get("paintingBackendRequested") == ("GPU" if expected_gpu else "CPU")
            and bool(compositor_pids) and all(item.get("pageGpuPainting") is (expected_gpu if item.get("role") == "Compositor" else False)
                for item in ready))
        if expected_gpu:
            checks["gpuContextLifecycle"] = "SkiaGpu lifecycleDestroy=PASS" in log and "SkiaGpu lifecycleCreateRenderRebind=PASS" in log
        checks["paintingMetricsPolicy"] = bool(ready) and all(item.get("paintingMetrics") is (item.get("role") == "Compositor") for item in ready)
        checks["nativePagePaintingTiming"] = page_timing.get("calls", 0) > 0 and all(item.get("gpuRequested") == int(expected_gpu) for item in page_windows)
        checks["actualGpuPaintingOrCpuBaseline"] = (bool(gpu_contexts) and all("pixelSelfCheck=PASS" in item for item in gpu_contexts)
            and sum(item.get("gpuSurfaces", 0) for item in skia_windows) > 0 and (gpu_reads == 0 if expected_sharing else gpu_reads > 0)
            and all(item.get("failedReads") == 0 for item in skia_windows)) if expected_gpu else not gpu_contexts and not skia_windows
    acceptance = {"schemaVersion": 1, "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  "bundle": args.bundle, "device": args.device, "pid": pid,
                  "mode": args.mode, "workload": args.workload,
                  "partialRepaintOverride": args.partial_repaint,
                  "webglReadbackOverride": args.webgl_readback,
                  "pageGpuOverride": args.page_gpu,
                  "disableWebGLOverride": args.disable_webgl,
                  "frameTimelineDiagnostic": args.frame_timeline,
                  "frameSchedulingOverride": args.frame_scheduling,
                  "windowSubmitFault": args.window_submit_fault,
                  "nativeCompositorIpcDiagnostic": args.native_compositor_ipc,
                  "gpuImageSharingOverride": args.gpu_image_sharing,
                  "gpuImageSharingDisplay": sharing_metrics,
                  "frameTimeline": timeline,
                  "nativePagePainting": page_timing,
                  "nativeSkiaGpu": gpu_timing,
                  "qtPainting": painting,
                  "hap": str(args.hap.resolve()), "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                  "provenanceScope": "Caller-supplied installed frozen HAP; installation log recorded separately",
                  "checks": checks, "passed": all(checks.values()), "errors": errors,
                  "nativeWebGLPresent": native,
                  "evidenceImageSha256": hashlib.sha256(png).hexdigest(),
                  "backingStoreImageSha256": hashlib.sha256(backing_png).hexdigest() if backing_png is not None else None,
                  "scope": "Fixed workload diagnostic; not a browser benchmark or successful hardware video decode"}
    (args.output_dir / "acceptance.json").write_text(json.dumps(acceptance, indent=2) + "\n")
    print(json.dumps({"passed": acceptance["passed"], "failed": [key for key, value in checks.items() if not value],
                      "mode": args.mode, "workload": args.workload,
                      "heartbeat": report.get("uiHeartbeatLateness"),
                      "snapshot": report.get("periodicSnapshot"),
                      "qtPainting": painting,
                      "nativeMeanReadbackUs": native.get("meanReadbackUs"),
                      "pagePainting": page_timing, "skiaGpu": gpu_timing}, ensure_ascii=False), flush=True)
    return 0 if acceptance["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
