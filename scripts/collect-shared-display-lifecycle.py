#!/usr/bin/env python3
"""Check screenshot actions and window resource release using only this app's files.

Start with an ordinary browser and all saved optimizations off. This collector
uses run-only overrides, preserves the existing WebGL consent file byte for
byte, and restores an ordinary launch even if the diagnostic fails.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--page-gpu", choices=("on", "off"), required=True)
    parser.add_argument("--gpu-image-sharing", choices=("on", "off"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.gpu_image_sharing == "on" and args.page_gpu != "on":
        parser.error("Image sharing requires page GPU on")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    bundle = "moe.kiwi.ladybird"
    hdc = os.environ.get("HDC") or os.path.join(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony"), "toolchains", "hdc")
    private = "/data/storage/el2/base/files/"
    gpu, sharing = args.page_gpu == "on", args.gpu_image_sharing == "on"
    trace = []

    def write_json(path, value):
        path.write_text(json.dumps(value, indent=2) + "\n")

    def run(*command):
        result = subprocess.run([hdc, "-t", args.device, *command],
                                text=True, capture_output=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout:
            raise RuntimeError((result.stdout + result.stderr).strip())
        return result.stdout.strip()

    def remote(*command):
        return run("shell", shlex.join(command))

    def receive(name, directory):
        directory.mkdir(parents=True, exist_ok=True)
        run("file", "recv", "-b", bundle, private + name, str(directory / name))
        return directory / name

    def read_report(directory):
        return json.loads(receive("browser-loader-report.json", directory).read_text())

    def launch(arguments, directory):
        remote("aa", "force-stop", bundle)
        deadline = time.monotonic() + 10
        while remote("pidof", bundle):
            if time.monotonic() > deadline:
                raise RuntimeError("Previous browser did not stop")
            time.sleep(.2)
        start = time.monotonic()
        command = ["aa", "start", "-a", "QAbility", "-b", bundle, "-m", "entry"]
        if arguments:
            command += ["--ps", "io.qt.appArgsJson", json.dumps(arguments)]
        output = remote(*command)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "aa-start.txt").write_text(output + "\n")
        deadline = start + 30
        while time.monotonic() < deadline:
            pid = remote("pidof", bundle)
            trace.append({"launch": directory.name, "elapsedMs": round((time.monotonic()-start)*1000), "pid": pid})
            write_json(args.output_dir / "startup-trace.json", trace)
            if pid.isdecimal():
                report = read_report(directory)
                if str(report.get("pid")) == pid and report.get("qtEventLoopObserved") is True:
                    print("Frontend ready, PID " + pid + ", " + directory.name, flush=True)
                    return pid, report
            time.sleep(1)
        raise RuntimeError("No current-PID frontend report within 30 seconds")

    preflight = args.output_dir / "preflight"
    pid = remote("pidof", bundle)
    before = read_report(preflight)
    if not pid.isdecimal() or str(before.get("pid")) != pid:
        raise RuntimeError("Preflight requires a current browser PID")
    if before.get("performanceOptionsCommandLineOverride") or before.get("sharedLifecycleDiagnostic"):
        raise RuntimeError("Preflight requires an ordinary browser launch")
    if before.get("performanceOptionsFilePresent") is not False or not before.get("performanceOptionsSaved") \
            or any(before["performanceOptionsSaved"].values()):
        raise RuntimeError("Preflight requires original absent performance file and all saved optimizations off")
    original_webgl = receive("browser-experimental.json", preflight).read_bytes()
    acceptance = {"passed": False, "checks": {}, "device": args.device,
                  "pageGpu": gpu, "imageSharing": sharing,
                  "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                  "collectorSha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  "scope": "Actual menu screenshot actions, Canvas pixel read, scroll and ten private-window/two-tab/resize/close cycles; own handles only, not physical GPU memory, DPI switching or screen FPS"}
    diagnostic_started = False
    try:
        diagnostic_started = True
        arguments = ["--performance-shared-lifecycle-check", "--performance-page-gpu="+args.page_gpu,
                     "--performance-gpu-image-sharing="+args.gpu_image_sharing,
                     "--performance-partial-repaint=off", "--performance-webgl-readback=off",
                     "--performance-frame-scheduling=off"]
        pid, _ = launch(arguments, args.output_dir / "launch")
        acceptance["pid"] = int(pid)
        deadline = time.monotonic() + 145
        while time.monotonic() < deadline:
            try:
                detail = json.loads(receive("browser-shared-lifecycle-report.json", args.output_dir).read_text())
            except (RuntimeError, json.JSONDecodeError):
                detail = {}
            if str(detail.get("pid")) == pid and detail.get("complete") is True:
                break
            if remote("pidof", bundle) != pid:
                raise RuntimeError("Diagnostic browser stopped or changed PID")
            time.sleep(3)
        else:
            raise RuntimeError("Current-PID lifecycle check did not complete")
        report = read_report(args.output_dir)
        log = receive("browser-startup.log", args.output_dir).read_text(errors="replace")
        final_webgl = receive("browser-experimental.json", args.output_dir).read_bytes()
        native = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1])
                  for line in log.splitlines() if "OHLadybird.NativeReady " in line]
        compositors = [item for item in native if item.get("role") == "Compositor"]
        spec = importlib.util.spec_from_file_location("browser_png", Path(__file__).with_name("collect-browser-device.py"))
        png_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(png_module)
        from PIL import Image
        captures, image_checks = {}, {}
        for capture in detail.get("captures", []):
            name = capture.get("name")
            if name not in ("visible", "full", "scrolled", "after") or name in captures:
                raise RuntimeError("Unexpected or duplicate capture name")
            path = receive("browser-shared-lifecycle-" + name + ".png", args.output_dir)
            with Image.open(path) as image:
                image.load()
                captures[name] = image.convert("RGBA")
            image_checks[name] = {"passed": png_module.complete_png(path.read_bytes())
                                 and capture.get("saved") is True and str(capture.get("pid")) == pid
                                 and captures[name].size == (capture["pixelWidth"], capture["pixelHeight"]),
                                 "size": list(captures[name].size), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        preview_path = receive("browser-shared-lifecycle-preview.png", args.output_dir)
        image_checks["preview"] = {"passed": png_module.complete_png(preview_path.read_bytes()),
                                   "sha256": hashlib.sha256(preview_path.read_bytes()).hexdigest()}
        checks = {"currentPid": remote("pidof", bundle) == pid and str(report.get("pid")) == pid,
                  "frontendDiagnostic": report.get("sharedLifecycleDiagnostic") is True
                      and report.get("sharedLifecycleEntryAvailable") is True,
                  "boundedChecksPassed": detail.get("passed") is True,
                  "tenCyclesComplete": detail.get("cycles") == 10,
                  "allFiveActualPngs": len(image_checks) == 5 and all(x["passed"] for x in image_checks.values()),
                  "pageGpuPolicy": report.get("pageGpuPaintingEffective") is gpu,
                  "sharingPolicy": report.get("gpuImageSharingEffective") is sharing,
                  "requestedPolicies": report.get("performanceOptionsActive", {}).get("pageGpuPainting") is gpu
                      and report.get("performanceOptionsActive", {}).get("gpuImageSharing") is sharing,
                  "otherOptimizationsOff": all(report.get("performanceOptionsActive", {}).get(key) is False
                      for key in ("partialRepaint", "batchedWebGLReadback", "frameScheduling", "hardwareVideoDecode", "scriptAndMemory")),
                  "originalSavedSettings": report.get("performanceOptionsSaved") == before["performanceOptionsSaved"]
                      and report.get("performanceOptionsFilePresent") is False,
                  "exactWebglPreserved": final_webgl == original_webgl
                      and report.get("experimentalWebGLSaved") == before.get("experimentalWebGLSaved")
                      and report.get("experimentalWebGLActive") == before.get("experimentalWebGLActive"),
                  "noPeriodicScreenshotsOrFaults": report.get("periodicSnapshotsEnabled") is False
                      and report.get("pageGpuFaultDiagnostic") == 0 and report.get("gpuImageSharingFaultDiagnostic") == 0
                      and report.get("windowSubmitFaultDiagnostic") is False and report.get("frameTimelineDiagnostic") is False,
                  "noProbeOrExplicitIpcDiagnostic": report.get("nativeImageSharingProbeRequested") is False
                      and report.get("nativeCompositorIpcDiagnostic") is False,
                  "noFallback": report.get("pageGpuRuntimeFallback") is False and not report.get("gpuImageSharingFallbackReason"),
                  "gpuInitializationMatches": ("SkiaGpu backend=GLES" in log and "pixelSelfCheck=PASS" in log) if gpu else "SkiaGpu backend=GLES" not in log,
                  "oneVerifiedCompositor": len(compositors) == 1 and all(item.get("parentPid") == int(pid)
                      and item.get("startupTokenVerified") is True and item.get("isolationVerified") is True for item in native),
                  "noObservedFailure": all(marker not in log for marker in
                      ("process crashed!", "returned an error:", "Runtime error:", "VERIFICATION FAILED:", "UNEXPECTED ERROR:"))}
        if len(captures) == 4:
            meta = {item["name"]: item for item in detail["captures"]}
            for name in ("visible", "scrolled", "after"):
                checks[name+"ViewportDimensions"] = meta[name].get("viewportPixelTolerance") == 2 \
                    and abs(captures[name].width-meta[name]["viewportPixelWidth"]) <= 2 \
                    and abs(captures[name].height-meta[name]["viewportPixelHeight"]) <= 2
            dpr = meta["full"]["dpr"]
            full = captures["full"]
            for name, css_y, color in (("Red", 100, (255, 0, 0, 255)), ("Green", 1400, (0, 255, 0, 255)),
                                       ("Blue", 2900, (0, 0, 255, 255)), ("Canvas", 450, (255, 255, 0, 255))):
                css_x = 50 if name == "Canvas" else 150
                x, y = round(css_x*dpr), round(css_y*dpr)
                checks["full"+name+"Pixels"] = x < full.width and y < full.height and full.getpixel((x, y)) == color
            checks["visibleStartsAtPageTop"] = captures["visible"].getpixel((round(150*dpr), round(100*dpr))) == (255,0,0,255)
            checks["fullIsLongerThanViewport"] = full.height > captures["visible"].height * 3
            match = re.search(r"scroll=(\d+)", meta["scrolled"]["title"])
            checks["scrolledShowsCorrectPageRegion"] = False
            if match and int(match[1]) > 0:
                scroll = int(match[1]); image = captures["scrolled"]
                css_y = scroll + 100
                color = (255,0,0,255) if css_y < 400 else (0,255,0,255) if 1200 <= css_y < 1600 \
                    else (0,0,255,255) if css_y >= 2800 else (255,255,255,255)
                checks["scrolledShowsCorrectPageRegion"] = image.getpixel((round(150*dpr), round(100*dpr))) == color
            checks["mainPixelsSurviveTenCycles"] = captures["scrolled"].size == captures["after"].size \
                and captures["scrolled"].getpixel((round(150*dpr), round(100*dpr))) == captures["after"].getpixel((round(150*dpr), round(100*dpr)))
        resources = detail.get("resources", [])
        checks["allResourceSnapshots"] = len(resources) == 23
        if sharing:
            checks["sameCompositorAllSnapshots"] = len({x.get("compositorPid") for x in resources}) == 1
            checks["allResourceQueriesSucceeded"] = bool(resources) and all(x.get("queried") is True for x in resources)
            checks["noProducerDestroyErrors"] = bool(resources) and all(x.get("destroyErrors") == 0 for x in resources)
            checks["consumerAccountingBalanced"] = bool(resources) and all(
                x.get("parent", {}).get("createdImages", -1)-x.get("parent", {}).get("destroyedImages", -2)
                == x.get("parent", {}).get("liveImages", -3) for x in resources)
            # The app-wide property is the last reporting view and can belong
            # to a hidden tab. Use the fixture view's own counters here.
            metrics = detail.get("mainDisplayMetrics", {})
            checks["actualSharedGpuFrames"] = metrics.get("gpuFrames", 0) > 0 and metrics.get("errors", 0) == 0
            checks["onDemandReadbackPresent"] = metrics.get("diagnosticReadbackBytes", 0) > 0
        acceptance.update({"checks": checks, "imageChecks": image_checks, "lifecycle": detail})
    except Exception as error:
        acceptance["error"] = str(error)
        failure = args.output_dir / "failure-before-restoration"
        failures = {}
        # Preserve the failed app's files before ordinary startup truncates logs.
        for name in ("browser-startup.log", "browser-loader-report.json", "browser-shared-lifecycle-report.json"):
            try:
                receive(name, failure)
            except Exception as capture_error:
                failures[name] = str(capture_error)
        if failures:
            write_json(failure / "capture-errors.json", failures)
    finally:
        if diagnostic_started:
            try:
                restore = args.output_dir / "restored"
                restored_pid, restored = launch([], restore)
                restored_webgl = receive("browser-experimental.json", restore).read_bytes()
                receive("browser-startup.log", restore)
                acceptance["restoredPid"] = int(restored_pid)
                acceptance["checks"]["ordinaryLaunchRestored"] = restored.get("performanceOptionsCommandLineOverride") is False \
                    and restored.get("sharedLifecycleDiagnostic") is False and restored.get("periodicSnapshotsEnabled") is False
                acceptance["checks"]["originalSavedSettingsRestored"] = restored.get("performanceOptionsSaved") == before["performanceOptionsSaved"] \
                    and restored.get("performanceOptionsFilePresent") is False and restored_webgl == original_webgl
            except Exception as error:
                acceptance["restorationError"] = str(error)
    acceptance["passed"] = not acceptance.get("error") and not acceptance.get("restorationError") \
        and bool(acceptance["checks"]) and all(acceptance["checks"].values())
    write_json(args.output_dir / "acceptance.json", acceptance)
    print(json.dumps({"passed": acceptance["passed"], "failed": [key for key,value in acceptance["checks"].items() if not value],
                      "error": acceptance.get("error"), "restorationError": acceptance.get("restorationError")}), flush=True)
    if not acceptance["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
