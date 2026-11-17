#!/usr/bin/env python3
"""Verify controlled OHOS page-GPU faults, without editing saved preferences."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time
from PIL import Image

PRIVATE = "/data/storage/el2/base/files/"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--hdc", type=Path, default=Path(
        "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"))
    parser.add_argument("--bundle", default="moe.kiwi.ladybird")
    parser.add_argument("--fault", choices=("init", "loss", "none", "consumer", "window"), required=True)
    parser.add_argument("--page-gpu", choices=("on", "off"), default="on")
    parser.add_argument("--gpu-image-sharing", choices=("on", "off"), default="off")
    parser.add_argument("--disable-webgl", action="store_true")
    parser.add_argument("--sustained", action="store_true", help="Measure 180 seconds after warmup")
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.]+", args.bundle):
        parser.error("Invalid bundle")
    if args.page_gpu == "off" and args.fault != "none":
        parser.error("Fault injection requires --page-gpu on")
    if args.gpu_image_sharing == "on" and args.page_gpu != "on":
        parser.error("Image sharing requires page GPU on")
    if args.fault in ("consumer", "window") and args.gpu_image_sharing != "on":
        parser.error("Sharing consumer/window fault requires image sharing on")
    args.output_dir.mkdir(parents=True, exist_ok=False)

    def run(*arguments, optional=False):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments],
                                capture_output=True, text=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout or "error:" in result.stdout.lower():
            if optional:
                return None
            raise RuntimeError((result.stdout + result.stderr).strip())
        return result.stdout.strip()

    def remote(*arguments, optional=False):
        return run("shell", shlex.join(arguments), optional=optional)

    def receive(name, local=None, optional=False):
        return run("file", "recv", "-b", args.bundle, PRIVATE + name,
                   str(args.output_dir / (local or name)), optional=optional)

    receive("browser-experimental.json", "webgl-setting-before.json")
    remote("aa", "force-stop", args.bundle)
    for _ in range(20):
        if not remote("pidof", args.bundle, optional=True):
            break
        time.sleep(0.25)
    else:
        raise RuntimeError("Previous browser did not stop")
    launch = ["--performance-quiet", "--performance-workload=gpurecovery",
              "--performance-page-gpu=" + args.page_gpu, "--performance-partial-repaint=on",
              "--performance-webgl-readback=on"]
    launch.append("--performance-gpu-image-sharing=" + args.gpu_image_sharing)
    if args.fault in ("init", "loss"):
        launch.append("--performance-page-gpu-fault=" + args.fault)
    if args.fault in ("consumer", "window"):
        launch.append("--performance-gpu-image-sharing-fault=" + args.fault)
    if args.disable_webgl:
        launch.append("--performance-disable-webgl")
    if args.sustained:
        launch.append("--performance-measure-ms=180000")
    remote("aa", "start", "-a", "QAbility", "-b", args.bundle, "-m", "entry",
           "--ps", "io.qt.appArgsJson", json.dumps(launch, separators=(",", ":")))
    time.sleep(3)
    pid_text = remote("pidof", args.bundle)
    if not pid_text.isdecimal():
        raise RuntimeError("Expected one browser PID")
    pid = int(pid_text)
    print(f"GPU {args.fault}, WebGL {'off' if args.disable_webgl else 'saved'}, PID {pid}", flush=True)
    deadline = time.monotonic() + (230 if args.sustained else 80)
    early_log_at = time.monotonic() + 14
    early_log_saved = False
    while time.monotonic() < deadline:
        if not early_log_saved and time.monotonic() >= early_log_at:
            receive("browser-startup.log", "browser-startup-before.log")
            early_log_saved = True
        if receive("browser-performance-report.json", optional=True) is not None:
            try:
                performance = json.loads((args.output_dir / "browser-performance-report.json").read_text())
            except ValueError:
                performance = {}
            if performance.get("pid") == pid and performance.get("complete") is True:
                break
        time.sleep(3)
    else:
        raise RuntimeError("Current PID did not finish")
    for name in ("browser-loader-report.json", "browser-startup.log", "browser-media-capabilities.json",
                 "browser-gpu-recovery-before.png", "browser-performance-backing-store.png",
                 "browser-performance-window.png"):
        receive(name)
    receive("browser-experimental.json", "webgl-setting-after.json")
    loader = json.loads((args.output_dir / "browser-loader-report.json").read_text())
    log = (args.output_dir / "browser-startup.log").read_text(errors="replace")
    ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1]) for line in log.splitlines()
             if "OHLadybird.NativeReady " in line]
    early_log = (args.output_dir / "browser-startup-before.log").read_text(errors="replace")
    early_ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1]) for line in early_log.splitlines()
                   if "OHLadybird.NativeReady " in line]
    compositors = [item for item in ready if item.get("role") == "Compositor"]
    before = loader.get("pageGpuRecoveryBefore", {})

    def title_values(text):
        if "OH-GPU-RECOVERY " not in text:
            return {}
        return dict(re.findall(r"(\w+)=(\w+)", text))

    previous = title_values(before.get("title", ""))
    final = title_values(" ".join(window.get("title", "") for window in performance.get("windows", [])))
    webgl = not args.disable_webgl
    gpu = args.page_gpu == "on"
    loss = args.fault == "loss"
    reconnect = loss or args.fault in ("consumer", "window")
    # Window-context creation fails during initial startup, before this page
    # is navigated. Only the later consumer/loss injections replace its canvas.
    expected_context_events = "1" if loss or args.fault == "consumer" else "0"
    errors = [line for line in log.splitlines() if any(text in line for text in (
        "returned an error:", "Runtime error:", "UNEXPECTED ERROR:", "VERIFICATION FAILED:", "process crashed!"))]
    if reconnect:
        # Only the deliberate old Compositor termination is expected. Retain
        # all raw lines and reject failures in any other role.
        unexpected_errors = [line for line in errors if "Compositor process crashed!" not in line]
    else:
        unexpected_errors = errors

    image_checks, samples = {}, {}
    for name in ("browser-gpu-recovery-before.png", "browser-performance-backing-store.png"):
        image = Image.open(args.output_dir / name).convert("RGBA")
        ratio = before.get("dpr", 0) if "before" in name else performance.get("backingStorePixelRatio", 0)
        view = performance.get("backingStoreViews", [{}])[0]
        points = {"red": (80, 180, (255, 0, 0)), "green": (200, 180, (0, 255, 0))}
        if webgl:
            points["webglBlue"] = (450, 180, (51, 102, 204))
        sample = {}
        for label, (x, y, expected) in points.items():
            px = round((view.get("x", 0) + x) * ratio)
            py = round((view.get("y", 0) + y) * ratio)
            actual = image.getpixel((px, py))
            sample[label] = actual
            image_checks[name + ":" + label] = all(abs(actual[i] - expected[i]) <= 1 for i in range(3)) and actual[3] == 255
        samples[name] = {"pixels": sample, "sha256": hashlib.sha256((args.output_dir / name).read_bytes()).hexdigest()}

    gpu_contexts = [line for line in log.splitlines() if "SkiaGpu backend=GLES" in line]
    reason = "diagnostic-context-loss" if loss else "diagnostic-initialization-failure"
    checks = {
        "currentBrowserPid": remote("pidof", args.bundle) == pid_text and loader.get("pid") == pid,
        "boundedMeasurement": performance.get("complete") is True and (179_900_000 if args.sustained else 29_900_000) <= performance.get("durationUs", 0) <= (195_000_000 if args.sustained else 45_000_000),
        "actualFrontend": loader.get("stage") == "executing upstream Qt frontend" and loader.get("performanceNavigationSent") is True,
        "runOnlyOverrides": loader.get("performanceOptionsCommandLineOverride") is True and loader.get("performanceOptionsSaved", {}).get("pageGpuPainting") is False,
        "savedWebGLUnchanged": (args.output_dir / "webgl-setting-before.json").read_bytes() == (args.output_dir / "webgl-setting-after.json").read_bytes() and loader.get("experimentalWebGLSaved") is True,
        "actualWebGLMode": loader.get("experimentalWebGLActive") is webgl,
        "freshBeforeImage": before.get("saved") is True and before.get("pid") == pid,
        "freshAfterImage": performance.get("backingStoreEvidenceSaved") is True and performance.get("backingStoreEvidencePid") == pid,
        "samePageSurvived": bool(previous.get("token")) and previous.get("token") == final.get("token"),
        "framesAndTimeContinued": int(final.get("frames", 0)) > int(previous.get("frames", 0)) > 0 and int(final.get("elapsed", 0)) > int(previous.get("elapsed", 0)) >= 5000,
        "realKeyboardImeSurvived": previous.get("input") == "1" and final.get("input") == "2" and int(final.get("inputEvents", 0)) > int(previous.get("inputEvents", 0)) >= 2
            and loader.get("pageGpuRecoveryInputPreSent") is True and loader.get("pageGpuRecoveryInputPostSent") is True,
        "canvasRecoveryEvents": final.get("cLost") == expected_context_events and final.get("cRest") == expected_context_events,
        "webglRecoveryEvents": final.get("gLost") == (expected_context_events if webgl else "0") and final.get("gRest") == (expected_context_events if webgl else "0"),
        "noFixtureError": previous.get("errors") == "0" and final.get("errors") == "0",
        "compositorCount": len(compositors) == (2 if reconnect else 1),
        "nativeIdentityValidated": bool(ready) and all(item.get("parentPid") == pid and item.get("startupTokenVerified") is True and item.get("isolationVerified") is True for item in ready),
        "compositorPolicies": bool(compositors) and compositors[0].get("pageGpuPainting") is gpu and compositors[0].get("pageGpuFault") == {"init": 1, "loss": 2}.get(args.fault, 0)
            and (not reconnect or (len(compositors) == 2 and compositors[1].get("pageGpuPainting") is False and compositors[1].get("pageGpuFault") == 0 and compositors[1].get("independentUid") is (not webgl))),
        "otherRolesUnchanged": all(item.get("pageGpuPainting") is False and item.get("pageGpuFault") == 0 for item in ready if item.get("role") != "Compositor"),
        "actualGpuOrInitFallback": (all("pixelSelfCheck=PASS" in line for line in gpu_contexts) and (bool(gpu_contexts) or args.fault == "window")) if gpu and args.fault != "init" else not gpu_contexts,
        "expectedRuntimeFallback": loader.get("pageGpuRuntimeFallback") is (args.fault != "none") and loader.get("pageGpuPaintingEffective") is (gpu and args.fault == "none"),
        "requestedPaintingBackend": loader.get("paintingBackendRequested") == ("GPU" if gpu else "CPU"),
        "expectedFaultEvidence": (loader.get("gpuImageSharingFallbackReason") == {"consumer": "diagnostic-consumer-failure", "window": "Qt-window-software-fallback"}[args.fault]) if args.fault in ("consumer", "window")
            else ((f"SkiaGpu fallback=cpu reason={reason}" in log) if args.fault != "none" else "fallback=cpu" not in log),
        "noUnexpectedFailure": not unexpected_errors,
        "otherProcessesSurvived": {(item.get("role"), item.get("pid")) for item in early_ready if item.get("role") != "Compositor"}
            == {(item.get("role"), item.get("pid")) for item in ready if item.get("role") != "Compositor"}
            and any(item.get("role") == "WebContent" for item in early_ready),
        **image_checks,
    }
    if args.gpu_image_sharing == "on":
        checks["sharingRequestedRunOnly"] = loader.get("performanceOptionsRequested", {}).get("gpuImageSharing") is True and loader.get("performanceOptionsSaved", {}).get("gpuImageSharing") is False
        checks["sharingNativePolicy"] = bool(compositors) and compositors[0].get("gpuImageSharing") is True and all(item.get("gpuImageSharing") is False for item in compositors[1:])
        checks["sharingEffectiveAfterRecovery"] = loader.get("gpuImageSharingEffective") is (args.fault == "none")
        checks["sharingWindowBackendAfterRecovery"] = bool(performance.get("windows")) and all(w.get("nativeWindowGpuImageSharingBackend") is (args.fault != "window") for w in performance["windows"])
        checks["fixedSharingFaultReported"] = loader.get("gpuImageSharingFaultDiagnostic") == {"consumer": 1, "window": 2}.get(args.fault, 0)
        checks["replacementCpuHasOriginalIsolation"] = (not reconnect) or (len(compositors) == 2 and compositors[1].get("independentUid") is (not webgl)
            and compositors[1].get("nativeCompositorIpc") is webgl and compositors[1].get("nativeCompositorIpcOwnerVerified") is webgl)
    result = {"schemaVersion": 1, "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "device": args.device, "bundle": args.bundle, "pid": pid, "fault": args.fault,
              "pageGpuOverride": args.page_gpu, "webglEnabled": webgl, "sustained": args.sustained, "beforePage": previous, "afterPage": final,
              "gpuImageSharingOverride": args.gpu_image_sharing,
              "nativeReady": ready, "observedErrors": errors, "unexpectedErrors": unexpected_errors,
              "images": samples, "checks": checks, "passed": all(checks.values()),
              "hap": str(args.hap.resolve()), "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
              "scope": "Controlled initialization failure or Ganesh abandonment; existing upstream reconnect, DOM/IME preservation and redrawing fixture. Does not simulate a physical GPU reset or preserve arbitrary static canvas pixels."}
    (args.output_dir / "acceptance.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"passed": result["passed"], "checks": checks}, ensure_ascii=False, indent=2), flush=True)
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
