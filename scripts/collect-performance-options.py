#!/usr/bin/env python3
"""Check this debug app's cold-start performance preferences and restore them."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import time

PRIVATE = "/data/storage/el2/base/files/"
SETTINGS = "browser-performance-options.json"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--hap", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    hdc = os.environ.get("HDC") or os.path.join(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony"), "toolchains", "hdc")
    bundle = "moe.kiwi.ladybird"

    def run(*command):
        result = subprocess.run([hdc, "-t", args.device, *command], text=True,
                                capture_output=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def remote(*command):
        return run("shell", shlex.join(command))

    def receive(name, local):
        run("file", "recv", "-b", bundle, PRIVATE + name, str(local))

    def launch(directory, expected, expected_readback=False, reset_file=False, expected_gpu=False, expected_frame=False, expected_sharing=False, requested_sharing=False):
        directory.mkdir()
        remote("aa", "force-stop", bundle)
        for _ in range(30):
            if not remote("pidof", bundle):
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Previous application process did not stop")
        command = ["aa", "start", "-a", "QAbility", "-b", bundle, "-m", "entry"]
        if reset_file:
            command += ["--ps", "io.qt.appArgsJson", json.dumps(["--diagnostic-snapshots", "--reset-performance-test-settings"])]
        remote(*command)
        time.sleep(6)
        pid = remote("pidof", bundle)
        if not pid.isdecimal():
            raise RuntimeError("Expected one current browser PID")
        receive("browser-loader-report.json", directory / "browser-loader-report.json")
        receive("browser-startup.log", directory / "browser-startup.log")
        report = json.loads((directory / "browser-loader-report.json").read_text())
        options = report.get("performanceOptionsActive", {})
        log = (directory / "browser-startup.log").read_text(errors="replace")
        ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1]) for line in log.splitlines()
                 if "OHLadybird.NativeReady " in line]
        checks = {"currentPid": str(report.get("pid")) == pid,
                  "originalFrontend": report.get("stage") == "executing upstream Qt frontend",
                  "noOverride": report.get("performanceOptionsCommandLineOverride") is False,
                  "partialRepaint": options.get("partialRepaint") is expected,
                  "allOtherOptionsOff": all(not value for key, value in options.items() if key not in ("partialRepaint", "batchedWebGLReadback", "pageGpuPainting", "frameScheduling", "gpuImageSharing")),
                  "frameScheduling": options.get("frameScheduling") is expected_frame,
                  "actualWindowSubmissionPolicy": any(w.get("class") == "Ladybird::BrowserWindow"
                      and (w.get("nativeWindowGpuImageSharingBackend") is True if expected_sharing
                           else w.get("nativeWindowVsyncEnabled") is (not expected_frame))
                      and w.get("nativeWindowSubmitFallback") is False for w in report.get("windows", [])),
                  "webglPreserved": (report.get("experimentalWebGLSaved"), report.get("experimentalWebGLActive")) == webgl_before}
        if "batchedWebGLReadback" in options:
            checks["batchedReadback"] = options.get("batchedWebGLReadback") is expected_readback
            checks["nativeReadbackPolicy"] = any(item.get("role") == "Compositor" for item in ready) and all(
                item.get("batchedWebGLReadback") is (expected_readback if item.get("role") == "Compositor" else False)
                for item in ready)
        checks["pageGpuPainting"] = options.get("pageGpuPainting") is expected_gpu
        checks["sharingPolicy"] = options.get("gpuImageSharing") is expected_sharing
        checks["sharingRequestedSeparately"] = report.get("performanceOptionsRequested", {}).get("gpuImageSharing") is requested_sharing
        checks["sharingNativePolicy"] = bool(ready) and all(item.get("gpuImageSharing") is (expected_sharing and item.get("role") == "Compositor") for item in ready)
        if "performanceOptionsAvailable" in report:
            checks["nativePageGpuPolicy"] = any(item.get("role") == "Compositor" for item in ready) and all(
                item.get("pageGpuPainting") is (expected_gpu if item.get("role") == "Compositor" else False) for item in ready)
        if expected_gpu:
            checks["actualGpuContext"] = "SkiaGpu backend=GLES" in log and "pixelSelfCheck=PASS" in log and "SkiaGpu fallback=cpu" not in log
        if reset_file:
            checks["testFileRemovedByApplication"] = report.get("performanceOptionsTestResetPerformed") is True and report.get("performanceOptionsFilePresent") is False
        return {"pid": int(pid), "checks": checks, "filePresent": report.get("performanceOptionsFilePresent"), "passed": all(checks.values())}

    receive("browser-loader-report.json", args.output_dir / "initial-loader-report.json")
    initial = json.loads((args.output_dir / "initial-loader-report.json").read_text())
    if str(initial.get("pid")) != remote("pidof", bundle) or not isinstance(initial.get("performanceOptionsFilePresent"), bool):
        raise RuntimeError("Require a fresh application-owned file-state report; HDC shell paths are not the application's mount namespace")
    if initial.get("performanceOptionsCommandLineOverride") is not False or initial.get("experimentalWebGLCommandLineDisabled") is not False:
        raise RuntimeError("Start the browser normally before cold-start preference checks; a diagnostic override is not the saved baseline")
    state = initial["performanceOptionsFilePresent"]
    backup = args.output_dir / "original-settings.json"
    if state:
        receive(SETTINGS, backup)
    webgl_before = (initial.get("experimentalWebGLSaved"), initial.get("experimentalWebGLActive"))
    receive("browser-experimental.json", args.output_dir / "original-webgl-settings.json")
    original_expected = initial.get("performanceOptionsSaved", {}).get("partialRepaint")
    original_readback = initial.get("performanceOptionsSaved", {}).get("batchedWebGLReadback", False)
    original_gpu = initial.get("performanceOptionsSaved", {}).get("pageGpuPainting", False)
    original_frame = initial.get("performanceOptionsSaved", {}).get("frameScheduling", False)
    original_sharing = initial.get("performanceOptionsSaved", {}).get("gpuImageSharing", False)
    if not isinstance(original_expected, bool) or None in webgl_before:
        raise RuntimeError("Initial settings report is incomplete")

    cases = [
        ("saved-on", {"schemaVersion": 1, "options": {"partialRepaint": True}}, True, False),
        ("saved-off", {"schemaVersion": 1, "options": {"partialRepaint": False}}, False, False),
        ("invalid-types", {"schemaVersion": 1, "options": {"partialRepaint": "true", "batchedWebGLReadback": "true", "pageGpuPainting": True}}, False, False),
        ("unknown-schema", {"schemaVersion": 99, "options": {"partialRepaint": True, "batchedWebGLReadback": True}}, False, False),
        ("malformed-json", "{malformed", False, False),
        ("oversized-file", " " * 4097, False, False),
    ]
    if "batchedWebGLReadback" in initial.get("performanceOptionsSaved", {}):
        cases.append(("saved-readback-on", {"schemaVersion": 1, "options": {"batchedWebGLReadback": True}}, False, True))
        cases.append(("saved-both-on", {"schemaVersion": 1, "options": {"partialRepaint": True, "batchedWebGLReadback": True}}, True, True))
    gpu_cases = {}
    frame_cases = {}
    sharing_cases = {}
    requested_sharing_cases = {}
    if initial.get("performanceOptionsAvailable", {}).get("frameScheduling") is True:
        cases.append(("saved-frame-on", {"schemaVersion": 1, "options": {"frameScheduling": True}}, False, False))
        frame_cases["saved-frame-on"] = True
        cases.append(("saved-frame-off", {"schemaVersion": 1, "options": {"frameScheduling": False}}, False, False))
        cases.append(("invalid-frame-type", {"schemaVersion": 1, "options": {"frameScheduling": "true"}}, False, False))
    if initial.get("performanceOptionsAvailable", {}).get("pageGpuPainting") is True:
        cases.append(("saved-gpu-with-consent", {"schemaVersion": 1, "pageGpuConsentVersion": 1, "options": {"pageGpuPainting": True}}, False, False))
        gpu_cases["saved-gpu-with-consent"] = True
        cases.append(("gpu-without-consent", {"schemaVersion": 1, "options": {"pageGpuPainting": True}}, False, False))
        cases.append(("gpu-wrong-consent-version", {"schemaVersion": 1, "pageGpuConsentVersion": 99, "options": {"pageGpuPainting": True}}, False, False))
        cases.append(("saved-three-on", {"schemaVersion": 1, "pageGpuConsentVersion": 1, "options": {"partialRepaint": True, "batchedWebGLReadback": True, "pageGpuPainting": True}}, True, True))
        gpu_cases["saved-three-on"] = True
        if initial.get("performanceOptionsAvailable", {}).get("frameScheduling") is True:
            cases.append(("saved-four-on", {"schemaVersion": 1, "pageGpuConsentVersion": 1, "options": {"partialRepaint": True, "batchedWebGLReadback": True, "pageGpuPainting": True, "frameScheduling": True}}, True, True))
            gpu_cases["saved-four-on"] = frame_cases["saved-four-on"] = True
    if initial.get("performanceOptionsAvailable", {}).get("gpuImageSharing") is True:
        for name, consent, gpu, sharing, effective in (
            ("saved-sharing-on", 1, True, True, True),
            ("saved-sharing-off", 1, True, False, False),
            ("sharing-gpu-off", 1, False, True, False),
            ("sharing-without-gpu-consent", 0, True, True, False),
            ("sharing-invalid-type", 1, True, "true", False),
        ):
            cases.append((name, {"schemaVersion": 1, "pageGpuConsentVersion": consent,
                "options": {"pageGpuPainting": gpu, "gpuImageSharing": sharing}}, False, False))
            gpu_cases[name] = gpu and consent == 1
            sharing_cases[name] = effective
            requested_sharing_cases[name] = sharing is True
    results = {}
    restored = False
    try:
        for name, value, expected, expected_readback in cases:
            fixture = args.output_dir / (name + "-settings.json")
            fixture.write_text(json.dumps(value) if isinstance(value, dict) else value)
            run("file", "send", "-b", bundle, str(fixture), PRIVATE + SETTINGS)
            results[name] = launch(args.output_dir / name, expected, expected_readback, expected_gpu=gpu_cases.get(name, False), expected_frame=frame_cases.get(name, False), expected_sharing=sharing_cases.get(name, False), requested_sharing=requested_sharing_cases.get(name, False))
            print(name + ": " + ("PASS" if results[name]["passed"] else "FAIL"), flush=True)
    finally:
        remote("aa", "force-stop", bundle)
        if state:
            run("file", "send", "-b", bundle, str(backup), PRIVATE + SETTINGS)
            verification = args.output_dir / "restored-settings.json"
            receive(SETTINGS, verification)
            restored = verification.read_bytes() == backup.read_bytes()
        else:
            restored = True
        results["restored-cold-start"] = launch(args.output_dir / "restored-cold-start", original_expected, original_readback, reset_file=not state, expected_gpu=original_gpu, expected_frame=original_frame, expected_sharing=original_sharing and original_gpu, requested_sharing=original_sharing)
        receive("browser-experimental.json", args.output_dir / "restored-webgl-settings.json")
        restored = restored and (args.output_dir / "original-webgl-settings.json").read_bytes() == (args.output_dir / "restored-webgl-settings.json").read_bytes()
        restored = restored and results["restored-cold-start"]["filePresent"] is state
        results["originalSettingsRestored"] = restored
        passed = len(results) == len(cases) + 2 and restored and all(value["passed"] for value in results.values() if isinstance(value, dict))
        acceptance = {"passed": passed, "results": results, "device": args.device,
                      "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                      "scope": "Application-private performance settings only; each case cold-started; original bytes/file absence restored"}
        (args.output_dir / "acceptance.json").write_text(json.dumps(acceptance, indent=2) + "\n")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
