#!/usr/bin/env python3
"""Collect the bounded window/input check from this debug browser's own files."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import time


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--partial-repaint", choices=("on", "off"), required=True)
    parser.add_argument("--page-gpu", choices=("on", "off"))
    parser.add_argument("--frame-scheduling", choices=("on", "off"))
    parser.add_argument("--gpu-image-sharing", choices=("on", "off"))
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if args.gpu_image_sharing == "on" and args.page_gpu != "on":
        parser.error("Image sharing requires page GPU on")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    bundle = "moe.kiwi.ladybird"
    hdc = os.environ.get("HDC") or os.path.join(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony"), "toolchains", "hdc")
    private = "/data/storage/el2/base/files/"

    def run(*command):
        result = subprocess.run([hdc, "-t", args.device, *command], text=True, capture_output=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def remote(*command):
        return run("shell", shlex.join(command))

    def receive(name):
        run("file", "recv", "-b", bundle, private + name, str(args.output_dir / name))

    remote("aa", "force-stop", bundle)
    launch_args = ["--diagnostic-snapshots", "--performance-window-check",
                   "--performance-partial-repaint=" + args.partial_repaint]
    if args.page_gpu is not None:
        launch_args.append("--performance-page-gpu=" + args.page_gpu)
    if args.frame_scheduling is not None:
        launch_args.append("--performance-frame-scheduling=" + args.frame_scheduling)
    if args.gpu_image_sharing is not None:
        launch_args.append("--performance-gpu-image-sharing=" + args.gpu_image_sharing)
    remote("aa", "start", "-a", "QAbility", "-b", bundle, "-m", "entry",
           "--ps", "io.qt.appArgsJson", json.dumps(launch_args))
    time.sleep(3)
    pid = remote("pidof", bundle)
    if not pid.isdecimal():
        raise RuntimeError("Expected one current browser PID")
    print("Checking window/input with partial repaint " + args.partial_repaint + ", PID " + pid, flush=True)
    deadline = time.monotonic() + 60
    report = {}
    while time.monotonic() < deadline:
        receive("browser-loader-report.json")
        report = json.loads((args.output_dir / "browser-loader-report.json").read_text())
        if str(report.get("pid")) == pid and "performanceWindowCheck" in report:
            break
        time.sleep(3)
    else:
        raise RuntimeError("Current PID did not complete the window/input check")
    receive("browser-startup.log")
    spec = importlib.util.spec_from_file_location("browser_png", Path(__file__).with_name("collect-browser-device.py"))
    png_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(png_module)
    details = report["performanceWindowCheck"]
    image_checks = {}
    for capture in details.get("captures", []):
        name = capture["name"]
        if name not in ("initial", "grown", "shrunk", "maximized", "restored", "other-tab", "input-tab", "minimize-restored"):
            raise RuntimeError("Unexpected evidence image identifier")
        filename = "browser-window-check-" + name + ".png"
        receive(filename)
        data = (args.output_dir / filename).read_bytes()
        image_checks[name] = {"passed": capture.get("saved") is True and str(capture.get("pid")) == pid
                             and png_module.complete_png(data), "sha256": hashlib.sha256(data).hexdigest()}
    log = (args.output_dir / "browser-startup.log").read_text(errors="replace")
    failures = [line for line in log.splitlines() if any(marker in line for marker in (
        "process crashed!", "returned an error:", "Runtime error:", "VERIFICATION FAILED:"))]
    checks = {"currentPid": remote("pidof", bundle) == pid,
              "windowControlsAndInput": details.get("passed") is True,
              "expectedPolicy": details.get("partialRepaintEnabled") == (args.partial_repaint == "on"),
              "actualBackingImages": len(image_checks) == 8 and all(item["passed"] for item in image_checks.values()),
              "noObservedFailure": not failures,
              "savedPolicyUnaffected": report.get("performanceOptionsSaved", {}).get("partialRepaint") is False,
              "webglPreserved": report.get("experimentalWebGLSaved") is True and report.get("experimentalWebGLActive") is True}
    if args.page_gpu is not None:
        expected_gpu = args.page_gpu == "on"
        checks["pageGpuPolicy"] = report.get("performanceOptionsActive", {}).get("pageGpuPainting") is expected_gpu
        checks["actualGpuContextOrCpuBaseline"] = ("SkiaGpu backend=GLES" in log and "pixelSelfCheck=PASS" in log) if expected_gpu else "SkiaGpu backend=GLES" not in log
    if args.frame_scheduling is not None:
        expected = args.frame_scheduling == "on"
        checks["frameSchedulingPolicy"] = report.get("performanceOptionsActive", {}).get("frameScheduling") is expected
        checks["nativeWindowSubmissionPolicy"] = any(w.get("class") == "Ladybird::BrowserWindow"
            and (w.get("nativeWindowGpuImageSharingBackend") is True if args.gpu_image_sharing == "on"
                 else w.get("nativeWindowVsyncEnabled") is (not expected))
            and w.get("nativeWindowSubmitFallback") is False for w in report.get("windows", []))
        checks["savedSchedulingUnchanged"] = report.get("performanceOptionsSaved", {}).get("frameScheduling") is False
    if args.gpu_image_sharing is not None:
        sharing = args.gpu_image_sharing == "on"
        metrics = report.get("gpuImageSharingDisplayMetrics", {})
        checks["sharingEffective"] = report.get("gpuImageSharingEffective") is sharing
        checks["sharingSavedUnchanged"] = report.get("performanceOptionsSaved", {}).get("gpuImageSharing") is False
        checks["sharingNoFallback"] = not report.get("gpuImageSharingFallbackReason") and metrics.get("errors", 0) == 0
        # This fixture is static between window operations; it is not the
        # animated performance workload and has no expected frame-rate count.
        checks["actualSharedFrames"] = metrics.get("gpuFrames", 0) > 0 if sharing else True
    acceptance = {"passed": all(checks.values()), "checks": checks, "imageChecks": image_checks,
                  "windowCheck": details, "errors": failures, "pid": int(pid), "device": args.device,
                  "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                  "scope": details.get("scope")}
    (args.output_dir / "acceptance.json").write_text(json.dumps(acceptance, indent=2) + "\n")
    print(json.dumps({"passed": acceptance["passed"], "failed": [key for key, value in checks.items() if not value],
                      "windowChecks": details.get("checks")}, ensure_ascii=False), flush=True)
    if not acceptance["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
