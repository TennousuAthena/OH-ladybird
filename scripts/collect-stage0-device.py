#!/usr/bin/env python3
"""Collect the running probe's own report and logs through its debug bundle."""

import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = "org.ohladybird.qtprobe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, help="Explicit hdc connect key")
    parser.add_argument("--expect-toolchain", action="store_true", help="Also require the Stage 1 C++/Rust FFI result")
    parser.add_argument("--expect-ak", action="store_true", help="Also require the complete AK runtime probe result")
    parser.add_argument("--expect-core", action="store_true", help="Also require the Unicode/TextCodec/Core runtime result")
    parser.add_argument("--expect-ipc", action="store_true", help="Also require the real IPC/URL/Regex transport result")
    parser.add_argument("--expect-js", action="store_true", help="Also require the actual LibJS/GC/Crypto runtime result")
    parser.add_argument("--expect-gfx", action="store_true", help="Require LibGfx/Skia checks and continuous native bitmap rendering")
    parser.add_argument("--expect-images", action="store_true", help="Require the complete LibImageDecoders runtime probe")
    parser.add_argument("--expect-children", action="store_true", help="Require real native child process isolation/IPC/lifecycle checks")
    parser.add_argument("--expect-web", action="store_true", help="Require real database/XML/Wasm/media and verified HTTPS tests")
    parser.add_argument("--expect-page", action="store_true", help="Require complete LibWeb DOM/CSS/JS/layout/display-list CPU tests")
    parser.add_argument("--expect-services", action="store_true", help="Require the real ImageDecoder NCP service and browser process bridge")
    parser.add_argument("--expect-resources", action="store_true", help="Require exact packaged upstream resource bytes in UI and isolated services")
    sdk = Path(os.environ.get("OHOS_SDK_ROOT", "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony"))
    parser.add_argument("--hdc", type=Path, default=sdk / "toolchains/hdc")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build/stage0")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, passed, detail):
        checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    def run(*arguments):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments],
                                capture_output=True, text=True, timeout=20)
        return result.returncode, (result.stdout + result.stderr).strip()

    report = None
    pid = None
    try:
        code, output = run("shell", "pidof", BUNDLE)
        pids = output.split()
        if code == 0 and len(pids) == 1 and pids[0].isdecimal():
            pid = pids[0]
        check("runningProbe", pid is not None, output)
        with tempfile.TemporaryDirectory(prefix="oh-ladybird-report-") as directory:
            downloaded = Path(directory) / "report.json"
            code, output = run("file", "recv", "-b", BUNDLE,
                               "/data/storage/el2/base/files/gate-a-report.json", str(downloaded))
            if code != 0 or not downloaded.is_file():
                raise ValueError(f"Cannot retrieve probe report: {output}")
            report = json.loads(downloaded.read_text())
            if not isinstance(report, dict):
                raise ValueError("Unexpected probe report format")
            (args.output_dir / "device-report.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        captured = datetime.datetime.fromisoformat(report["capturedAt"].replace("Z", "+00:00"))
        age = (datetime.datetime.now(datetime.timezone.utc) - captured).total_seconds()
        check("freshReport", -10 <= age <= 60, {"capturedAt": report["capturedAt"], "ageSeconds": round(age, 1)})
        if args.expect_js or args.expect_gfx or args.expect_images or "processId" in report:
            check("reportMatchesProcess", pid is not None and report.get("processId") == int(pid),
                  {"runningPid": pid, "reportPid": report.get("processId")})
        check("ohosQt", report.get("platform") == "ohos" and report.get("qtVersion", "").startswith("6.12."),
              {"platform": report.get("platform"), "qtVersion": report.get("qtVersion")})
        check("arm64", report.get("cpu") == "arm64", report.get("cpu"))
        bitmap = report.get("bitmap", {})
        width = bitmap.get("width", 0)
        check("bitmapPainted", width > 0 and bitmap.get("height", 0) > 0
              and bitmap.get("stride", 0) >= width * 4 and bitmap.get("paintEvents", 0) > 0, bitmap)
        check("fontsAvailable", report.get("fontFamilies", 0) > 0, report.get("fontFamilies"))
        check("guiPrivateIntegration", report.get("guiPrivatePlatformIntegration") is True,
              report.get("guiPrivatePlatformIntegration"))
        check("appDataReport", report.get("appDataPath") == "/data/storage/el2/base/files", report.get("appDataPath"))
        if args.expect_toolchain:
            native = report.get("nativeToolchain", {})
            check("nativeToolchainFfi", native.get("rustFfiResult") == 13 and native.get("passed") is True, native)
        if args.expect_ak:
            native = report.get("nativeAK", {})
            check("nativeAK", native.get("result") == 0 and native.get("passed") is True, native)
        if args.expect_core:
            native = report.get("nativeCore", {})
            check("nativeCore", native.get("result") == 0 and native.get("passed") is True, native)
        if args.expect_ipc:
            native = report.get("nativeIPC", {})
            check("nativeIPC", native.get("result") == 0 and native.get("passed") is True, native)
        if args.expect_js:
            native = report.get("nativeJS", {})
            check("nativeJS", native.get("result") == 0 and native.get("passed") is True, native)
        if args.expect_gfx:
            native = report.get("nativeGfx", {})
            check("nativeGfx", native.get("result") == 0 and native.get("passed") is True, native)
            check("nativeGfxFrames", bitmap.get("renderer") == "LibGfx/Skia CPU"
                  and bitmap.get("nativeFrames", 0) > 0 and bitmap.get("nativeRenderErrors") == 0, bitmap)
        if args.expect_images:
            native = report.get("nativeImages", {})
            check("nativeImages", native.get("result") == 0 and native.get("passed") is True, native)
        if args.expect_children:
            native = report.get("nativeChildren", {})
            check("nativeChildren", native.get("result") == 0 and native.get("passed") is True, native)
            metrics = native.get("metrics", {})
            children = metrics.get("children", [])
            check("childPidIsolation", len(children) == 4
                  and len({child.get("pid") for child in children}) == 4
                  and all(child.get("pid", 0) > 0 and child.get("pid") != report.get("processId") for child in children)
                  and metrics.get("parentPid") == report.get("processId"), metrics)
            check("childLifecycle", len(children) == 4
                  and all(child.get("pixels") and child.get("eof") and child.get("exitCallback") for child in children)
                  and [child.get("exitSignal") for child in children] == [0, 9, 6, 0], children)
            check("childPermissionBoundary", len(children) == 4
                  and children[0].get("uid") == metrics.get("parentUid")
                  and children[0].get("fileErrno") == 0 and children[0].get("networkErrno") == 0
                  and all(child.get("uid") != metrics.get("parentUid") and child.get("fileErrno") in (1, 2, 13)
                          and child.get("networkErrno") in (1, 13) for child in children[1:])
                  and all(child.get("nestedCreationCode") == 16010005 for child in children), children)
        if args.expect_web:
            native = report.get("nativeWebFoundation", {})
            check("nativeWebFoundation", native.get("result") == 0 and native.get("passed") is True, native)
            metrics = native.get("metrics", {})
            check("verifiedHttps", all(metrics.get(key) is True for key in
                  ("verifiedHttps", "gzipUtf8", "libTlsVerified", "libTlsWrongHostnameRejected"))
                  and metrics.get("wrongHostnameCode") == 60 and metrics.get("untrustedCaCode") == 60
                  and metrics.get("serverResponses") == 2
                  and metrics.get("serverHandshakesSucceeded", 0) + metrics.get("serverHandshakesFailed", 0) == 5, metrics)
            check("webFoundationData", all(metrics.get(key) is True for key in
                  ("sqlitePersistence", "sqliteRollback", "xml", "hstsPreload", "wasmInterpreter42", "sdlVirtualJoystick"))
                  and metrics.get("pcmStereoFrames") == 128, metrics)
        if args.expect_page:
            native = report.get("nativePage", {})
            check("nativePage", native.get("result") == 0 and native.get("passed") is True, native)
            metrics = native.get("metrics", {})
            check("webPageDomLayout", all(metrics.get(key) is True for key in
                  ("htmlDom", "cssCascade", "flexLayout", "jsDomEvents", "promise", "gcRetention")), metrics)
            check("webPageCpuPixels", metrics.get("skiaCpuReplay") is True
                  and metrics.get("chineseFallback") is True and metrics.get("fontFaces", 0) > 0
                  and (metrics.get("displayListRecorded") is True or metrics.get("displayListBytes", 0) > 0)
                  and metrics.get("chineseInkPixels", 0) > 0
                  and metrics.get("width") == 512 and metrics.get("height") == 256, metrics)
        if args.expect_services:
            native = report.get("nativeServices", {})
            check("nativeServices", native.get("result") == 0 and native.get("passed") is True, native)
            metrics = native.get("metrics", {})
            runs = metrics.get("runs", [])
            check("imageServiceIpcLifecycle", len(runs) == 3
                  and len({run.get("pid") for run in runs}) == 3
                  and all(all(run.get(key) is True for key in
                              ("pngPixelsMatch", "malformedRejected", "exitMonitorFired", "waitStatusAbsent")) for run in runs)
                  and [run.get("exitMode") for run in runs] == ["IPC EOF", "SDK forceful termination", "IPC EOF"], runs)
            check("nativeServiceIsolation", len(runs) == 3
                  and all(run.get("role") == "ImageDecoder" and run.get("parentPid") == int(pid or 0)
                          and run.get("uid") != run.get("parentUid")
                          and all(run.get(key) is True for key in
                                  ("independentUid", "startupTokenVerified", "uiSocketTypeVerified", "isolationVerified")) for run in runs)
                  and all(metrics.get(key) is True for key in
                          ("sandboxBypassRejected", "foreignPidRejected", "registryEmpty", "startupTamperingRejected", "roleMismatchRejected", "nonSocketRejected"))
                  and len(metrics.get("rejectedLaunches", [])) == 3
                  and len({launch.get("pid") for launch in metrics.get("rejectedLaunches", [])}) == 3
                  and all(all(launch.get(key) is True for key in ("rejected", "exitCallback", "registryCleaned"))
                          for launch in metrics.get("rejectedLaunches", [])), metrics)
        if args.expect_resources:
            metrics = report.get("nativeServices", {}).get("metrics", {})
            resources = metrics.get("uiResourceCatalog", {})
            check("uiPackagedResources", resources.get("passed") is True and resources.get("filesVerified", 0) > 0
                  and resources.get("bytesVerified", 0) > 0 and resources.get("pid") == int(pid or 0)
                  and resources.get("writeOpenRejected") == resources.get("filesVerified"), resources)
            children = [run.get("resourceCatalog", {}) for run in metrics.get("runs", [])]
            check("isolatedPackagedResources", len(children) == 3 and all(child.get("passed") is True
                  and child.get("filesVerified") == resources.get("filesVerified")
                  and child.get("bytesVerified") == resources.get("bytesVerified")
                  and child.get("writeOpenRejected") == child.get("filesVerified")
                  and child.get("pid") == run.get("pid") and child.get("uid") == run.get("uid")
                  and child.get("uid") != resources.get("uid")
                  for child, run in zip(children, metrics.get("runs", []))), children)
            check("uiResourceUris", resources.get("resourceUriPassed") is True
                  and resources.get("resourceUriFilesVerified") == resources.get("filesVerified"), resources)
            check("isolatedResourceUris", len(children) == 3 and all(child.get("resourceUriPassed") is True
                  and child.get("resourceUriFilesVerified") == resources.get("filesVerified") for child in children), children)
            check("uiSharedMappingBounds", resources.get("boundedSharedMappingPassed") is True, resources)
            check("isolatedSharedMappingBounds", len(children) == 3
                  and all(child.get("boundedSharedMappingPassed") is True for child in children), children)
        if pid:
            code, output = run("shell", "-b", BUNDLE, "hilog", "-x", "-P", pid)
            (args.output_dir / "device-runtime.log").write_text(output + "\n")
            check("logCommand", code == 0, {"exitCode": code, "bytes": len(output.encode())})
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        check("collection", False, str(error))

    result = {"schemaVersion": 1,
              "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "bundleName": BUNDLE, "pid": pid, "checks": checks,
              "runtimeSmoke": "PASS" if all(item["status"] == "PASS" for item in checks) else "FAIL",
              "eventCounts": (report or {}).get("eventCounts", {}),
              "gateA": "PENDING_MANUAL_DEVICE_ACCEPTANCE"}
    destination = args.output_dir / "device-runtime-checks.json"
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for item in checks:
        print(f"{item['status']:4} {item['name']}")
    print(f"Runtime smoke: {result['runtimeSmoke']}; Gate A: PENDING; report: {destination}")
    return 0 if result["runtimeSmoke"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
