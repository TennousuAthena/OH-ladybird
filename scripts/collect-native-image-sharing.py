#!/usr/bin/env python3
"""Collect the explicitly requested OHOS cross-process image diagnostic."""
import argparse
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time

PRIVATE = "/data/storage/el2/base/files/"


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hdc", type=Path, default=Path(
        "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"))
    parser.add_argument("--device", required=True)
    parser.add_argument("--bundle", default="moe.kiwi.ladybird")
    parser.add_argument("--isolation", choices=("shared", "isolated"), required=True)
    parser.add_argument("--hap", type=Path, required=True, help="Frozen installed HAP; this collector does not install it")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.]+", args.bundle):
        parser.error("Invalid bundle name")
    args.output_dir.mkdir(parents=True, exist_ok=False)

    def run(*arguments, optional=False):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments],
                                text=True, capture_output=True, timeout=25)
        if result.returncode or "[Fail]" in result.stdout or "error:" in result.stdout.lower():
            if optional:
                return False
            raise RuntimeError((result.stdout + result.stderr).strip())
        return result.stdout.strip()

    def remote(*arguments):
        return run("shell", shlex.join(arguments))

    def receive(name, destination=None, optional=False):
        return run("file", "recv", "-b", args.bundle, PRIVATE + name,
                   str(args.output_dir / (destination or name)), optional=optional)

    def stop():
        remote("aa", "force-stop", args.bundle)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if not remote("pidof", args.bundle):
                return
            time.sleep(.1)
        raise RuntimeError("Previous browser process did not stop")

    def launch(arguments):
        remote("aa", "start", "-a", "QAbility", "-b", args.bundle, "-m", "entry",
               "--ps", "io.qt.appArgsJson", json.dumps(arguments, separators=(",", ":")))
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            value = remote("pidof", args.bundle)
            if value.isdecimal():
                return int(value)
            time.sleep(.3)
        raise RuntimeError("Browser did not start")

    def current_loader(pid, destination):
        deadline = time.monotonic() + 18
        while time.monotonic() < deadline:
            if receive("browser-loader-report.json", destination, optional=True) is not False:
                try:
                    report = json.loads((args.output_dir / destination).read_text())
                    if report.get("pid") == pid and report.get("qtEventLoopObserved") is True:
                        return report
                except (ValueError, OSError):
                    pass
            time.sleep(1)
        raise RuntimeError("Current loader report unavailable")

    before_pid_text = remote("pidof", args.bundle)
    if not before_pid_text.isdecimal():
        raise RuntimeError("A current ordinary browser is required to preserve settings")
    before = current_loader(int(before_pid_text), "loader-before.json")
    receive("browser-experimental.json", "webgl-before.json")
    webgl_before = (args.output_dir / "webgl-before.json").read_bytes()
    preferences_present = before.get("performanceOptionsFilePresent") is True
    preferences_before = None
    if preferences_present:
        receive("browser-performance-options.json", "preferences-before.json")
        preferences_before = (args.output_dir / "preferences-before.json").read_bytes()
    checks = {}
    report = {}
    try:
        stop()
        pid = launch(["--native-image-sharing-probe=" + args.isolation])
        print(f"NativeImage/{args.isolation}: browser PID {pid}", flush=True)
        deadline = time.monotonic() + 110
        while time.monotonic() < deadline:
            if receive("browser-native-image-sharing.json", optional=True) is not False:
                try:
                    report = json.loads((args.output_dir / "browser-native-image-sharing.json").read_text())
                    if report.get("pid") == pid and report.get("complete") is True:
                        break
                except (ValueError, OSError):
                    pass
            time.sleep(2)
        else:
            raise RuntimeError("Current PID did not complete its bounded NativeImage probe")
        loader = current_loader(pid, "browser-loader-report.json")
        receive("browser-startup.log")
        identity = report.get("childIdentity", {})
        checks["currentPidAndSchema"] = report.get("pid") == pid and report.get("schemaVersion") == 1
        checks["explicitProbeOnly"] = loader.get("nativeImageSharingProbeRequested") is True \
            and loader.get("nativeImageSharingProbeComplete") is True \
            and report.get("browserPaintingChanged") is False
        checks["ipcChildReady"] = report.get("createCode") == 0 and report.get("callbackCode") == 0 \
            and identity.get("passed") is True
        checks["authenticatedParentAndChild"] = identity.get("callingPid") == pid \
            and identity.get("callingUid") == report.get("uid") and identity.get("pid") != pid
        checks["actualIsolationIdentity"] = report.get("independentUidRequested") == (args.isolation == "isolated") \
            and (identity.get("uid") != report.get("uid")) == (args.isolation == "isolated")
        checks["childReleased"] = report.get("childProcessGone") is True \
            and report.get("childExitCheckPid") == identity.get("pid") \
            and report.get("childExitCheckErrno") == errno.ESRCH \
            and report.get("childProxyReleased") is True \
            and report.get("childShutdownReply", {}).get("passed") is True
        checks["savedFlagsPreserved"] = loader.get("performanceOptionsSaved") == before.get("performanceOptionsSaved")
        checks["activeFlagsPreserved"] = loader.get("performanceOptionsActive") == before.get("performanceOptionsActive")
        checks["browserImageSharingRemainsOff"] = loader.get("performanceOptionsActive", {}).get("gpuImageSharing") is False
        if args.isolation == "shared":
            for key in ("bufferConsumer", "textureConsumer"):
                route = report.get(key, {})
                frames = route.get("frames", [])
                checks[key + "ActualImages"] = route.get("passed") is True and len(frames) == 6 \
                    and route.get("successfulFrames") == 6 and all(item.get("passed") is True for item in frames)
                checks[key + "GpuProducer"] = all(item.get("producer", {}).get("swapped") is True
                    and item.get("producer", {}).get("pid") == identity.get("pid")
                    and item.get("producer", {}).get("uid") == identity.get("uid")
                    and item.get("producer", {}).get("contextDetached") is True
                    and item.get("producer", {}).get("glError") == 0
                    and "Maleoon" in item.get("producer", {}).get("renderer", "") for item in frames)
                checks[key + "ColorsAlphaResize"] = len(frames) == 6 and all(
                    item.get("frame") == frame
                    and item.get("width") == (64 if frame < 3 else 96)
                    and item.get("height") == (64 if frame < 3 else 48)
                    and item.get("expectedRgba") == [17 + frame * 19, 83, 149, 128 if frame == 4 else 255]
                    and len(item.get("sampleRgba", [])) == 4
                    and all(abs(observed - expected) <= 1 for observed, expected in zip(
                        item["sampleRgba"], [17 + frame * 19, 83, 149, 128 if frame == 4 else 255]))
                    for frame, item in enumerate(frames))
                checks[key + "BoundedReadsAndCleanup"] = route.get("diagnosticPixelReadBytes") == 72 \
                    and route.get("producerCpuPixelCopyBytes") == 0 and route.get("resourcesReleased") is True
            checks["nativeProbePassed"] = report.get("passed") is True
    finally:
        # Restore the ordinary startup, including when a diagnostic route fails.
        stop()
        restored_pid = launch([])
        restored = current_loader(restored_pid, "ordinary-restored-loader.json")
        receive("browser-experimental.json", "webgl-after.json")
        checks["exactWebglFilePreserved"] = (args.output_dir / "webgl-after.json").read_bytes() == webgl_before
        checks["preferenceFilePresencePreserved"] = restored.get("performanceOptionsFilePresent") is preferences_present
        if preferences_present:
            receive("browser-performance-options.json", "preferences-after.json")
            checks["exactPreferenceBytesPreserved"] = (args.output_dir / "preferences-after.json").read_bytes() == preferences_before
        checks["ordinaryPolicyRestored"] = restored.get("performanceOptionsSaved") == before.get("performanceOptionsSaved") \
            and restored.get("performanceOptionsActive") == before.get("performanceOptionsActive") \
            and restored.get("nativeImageSharingProbeRequested") is False \
            and not restored.get("nativeImageSharingProbeStarted", False) \
            and restored.get("performanceOptionsCommandLineOverride") is False
        acceptance = {"passed": bool(report) and all(checks.values()), "checks": checks,
                      "isolation": args.isolation, "nativeImageRoutesSupported": report.get("passed", False),
                      "hap": str(args.hap.resolve()), "hapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                      "finalOrdinaryPid": restored_pid,
                      "scope": "Cross-process system graphics diagnostic only; no browser image-sharing implementation or speedup claim"}
        (args.output_dir / "acceptance.json").write_text(json.dumps(acceptance, ensure_ascii=False, indent=2) + "\n")
        print(json.dumps({"passed": acceptance["passed"], "nativeImageRoutesSupported": acceptance["nativeImageRoutesSupported"],
                          "checks": len(checks), "failed": [key for key, value in checks.items() if not value],
                          "finalOrdinaryPid": restored_pid}, ensure_ascii=False), flush=True)
    if not acceptance["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
