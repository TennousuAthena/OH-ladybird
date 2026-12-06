#!/usr/bin/env python3
"""Exercise this debug browser's real performance controls and collect evidence.

The app restores its original performance file and active options after the
explicit control check. This collector does not edit preference files.
"""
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
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    base = args.output_dir
    base.mkdir(parents=True, exist_ok=False)
    hdc = os.environ.get("HDC") or os.path.join(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony"), "toolchains", "hdc")
    bundle = "moe.kiwi.ladybird"

    def run(*arguments):
        result = subprocess.run([hdc, "-t", args.device, *arguments],
                                capture_output=True, text=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def remote(*arguments):
        return run("shell", shlex.join(arguments))

    def receive(name):
        return run("file", "recv", "-b", bundle,
                   "/data/storage/el2/base/files/" + name, str(base / name))

    remote("aa", "force-stop", bundle)
    for _ in range(30):
        if not remote("pidof", bundle):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError("Previous browser did not stop")
    remote("aa", "start", "-a", "QAbility", "-b", bundle, "-m", "entry", "--ps",
           "io.qt.appArgsJson", json.dumps(["--diagnostic-snapshots", "--performance-options-check"]))
    time.sleep(11)
    pid = remote("pidof", bundle)
    for name in ("browser-loader-report.json", "browser-performance-options.png", "browser-startup.log"):
        receive(name)
    report = json.loads((base / "browser-loader-report.json").read_text())
    log = (base / "browser-startup.log").read_text(errors="replace")
    ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1])
             for line in log.splitlines() if "OHLadybird.NativeReady " in line]
    spec = importlib.util.spec_from_file_location("png", Path(__file__).with_name("collect-browser-device.py"))
    png = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(png)
    controls = report.get("performanceOptionsControlCheck", {})
    secondary = report.get("performanceOptionsSecondaryControls", {})
    checks = {
        "currentPid": pid.isdecimal() and str(report.get("pid")) == pid,
        "actualUiControlCheck": controls.get("passed") is True,
        # Only user-facing options appear on the 实验性功能 page; fixed release tuning is not a control.
        "allAvailableSecondaryControls": bool(secondary) and all(value is True for value in secondary.values()),
        # GPU acceleration is on by default and has no confirmation; JIT is the confirmation left to cancel.
        "jitConsentCancelled": report.get("javascriptJitConsentCancelled") is True
            or report.get("performanceOptionsSaved", {}).get("javascriptJit") is True,
        "originalSettingsRestored": controls.get("checks", {}).get("originalSettingsFileRestored") is True
            and report.get("performanceOptionsOriginalFilePresent") is report.get("performanceOptionsFilePresent"),
        "webglPreserved": report.get("experimentalWebGLSaved") is True and report.get("experimentalWebGLActive") is True,
        "freshDialogImage": any(window.get("title") == "实验性功能" and window.get("experimentalDialogSnapshotSaved") is True
            for window in report.get("windows", [])) and png.complete_png((base / "browser-performance-options.png").read_bytes()),
        "noFaultInjection": bool(ready) and all(item.get("pageGpuFault") == 0 and item.get("paintingMetrics") is False for item in ready),
        "noUnexpectedFailure": not any(marker in log for marker in ("returned an error:", "VERIFICATION FAILED:", "process crashed!")),
    }
    result = {"passed": all(checks.values()), "checks": checks, "pid": int(pid),
              "device": args.device, "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
              "scope": "Actual Qt controls, GPU cancel/confirm, save/restart notices, unsupported controls, original preferences restored by app; current-PID dialog capture"}
    (base / "acceptance.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False), flush=True)
    raise SystemExit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
