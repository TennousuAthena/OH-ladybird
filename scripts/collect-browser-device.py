#!/usr/bin/env python3
"""Collect only this debug browser's private report, log and window snapshot."""

import argparse
from collections import Counter
import datetime
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import zlib

BUNDLE = "org.ohladybird.qtprobe"
PRIVATE = "/data/storage/el2/base/files/"


def complete_png(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return False
    offset = 8
    has_header = False
    has_pixels = False
    while offset + 12 <= len(data):
        length = struct.unpack_from(">I", data, offset)[0]
        kind = data[offset + 4:offset + 8]
        end = offset + length + 12
        if end > len(data):
            return False
        if zlib.crc32(data[offset + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            return False
        if offset == 8:
            has_header = kind == b"IHDR" and length == 13
        has_pixels = has_pixels or (kind == b"IDAT" and length > 0)
        if kind == b"IEND":
            return has_header and has_pixels and length == 0 and end == len(data)
        offset = end
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--bundle", default=BUNDLE, help="Installed browser bundle; use moe.kiwi.ladybird for the standalone browser")
    parser.add_argument("--hdc", type=Path, default=Path(
        "/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"))
    parser.add_argument("--expected-title", required=True)
    parser.add_argument("--expect-input", action="store_true", help="Require the fixed DOM/PNG and keyboard/IME fixture")
    parser.add_argument("--expect-webgl", action="store_true", help="Require actual isolated ANGLE creation and the WebGL1 rendering fixture")
    parser.add_argument("--expect-shared-compositor", action="store_true", help="Require the explicit app-UID GPU Compositor policy")
    parser.add_argument("--expect-webgl-disabled", action="store_true", help="Require the default-off runtime setting and actual null WebGL fixture context")
    parser.add_argument("--expect-experimental-disabled", action="store_true", help="Require the ordinary browser's available experimental menu and disabled runtime policy")
    parser.add_argument("--expect-webgl-validation", action="store_true", help="Require the structured bounded WebGL1 validation fixture")
    parser.add_argument("--expect-webgl-consent-saved", action="store_true", help="Require actual cancel/confirm controls and saved-on, active-off pending restart")
    parser.add_argument("--webgl-version", type=int, choices=(1, 2), default=1, help="Actual requested WebGL context version")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    def run(*arguments):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments],
                                capture_output=True, text=True, timeout=20)
        if result.returncode or "[Fail]" in result.stdout:
            raise RuntimeError((result.stdout + result.stderr).strip())
        return result.stdout.strip()

    pid_text = run("shell", "pidof", args.bundle)
    if not pid_text.isdecimal():
        raise RuntimeError("Expected exactly one running browser PID")
    pid = int(pid_text)
    for name in ("browser-loader-report.json", "browser-startup.log", "browser-window.png"):
        run("file", "recv", "-b", args.bundle, PRIVATE + name, str(args.output_dir / name))
    report = json.loads((args.output_dir / "browser-loader-report.json").read_text())
    log = (args.output_dir / "browser-startup.log").read_text(errors="replace")
    ready = [json.loads(line.split("OHLadybird.NativeReady ", 1)[1])
             for line in log.splitlines() if "OHLadybird.NativeReady " in line]
    windows = [item for item in report.get("windows", [])
               if item.get("class") == "Ladybird::BrowserWindow"]
    png = (args.output_dir / "browser-window.png").read_bytes()
    png_size = struct.unpack(">II", png[16:24]) if png[:8] == b"\x89PNG\r\n\x1a\n" and len(png) >= 24 else (0, 0)
    counts = Counter(item.get("role") for item in ready)
    errors = [line for line in log.splitlines() if "returned an error:" in line
              or "process crashed!" in line or "Runtime error:" in line
              or "UNEXPECTED ERROR:" in line or "VERIFICATION FAILED:" in line]
    checks = []

    def check(name, passed, detail):
        checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    check("runningBrowser", pid == report.get("pid"),
          {"runningPid": pid, "reportPid": report.get("pid")})
    check("originalQtEventLoop", report.get("stage") == "executing upstream Qt frontend"
          and report.get("qtEventLoopObserved") is True, report.get("stage"))
    check("originalBrowserWindow", len(windows) == 1 and windows[0].get("width", 0) > 0
          and windows[0].get("height", 0) > 0 and windows[0].get("lineEdits", 0) > 0
          and windows[0].get("webContentViews", 0) > 0, windows)
    title_matches = len(windows) == 1 and (windows[0].get("title", "").startswith(args.expected_title + " |OHWGL|")
        if args.expect_webgl_validation else windows[0].get("title") == args.expected_title)
    check("expectedPageTitle", title_matches,
          {"expected": args.expected_title, "windows": windows})
    check("windowSnapshot", len(windows) == 1 and windows[0].get("snapshotSaved") is True
          and png_size[0] > 0 and png_size[1] > 0 and complete_png(png),
          {"bytes": len(png), "size": png_size, "sha256": hashlib.sha256(png).hexdigest(),
           "completePngStructure": complete_png(png),
           "scope": "Actual QWidget snapshot; page pixels require visual inspection"})
    check("formalServiceTopology", counts.get("RequestServer") == 1 and counts.get("ImageDecoder") == 1
          and counts.get("Compositor") == 1 and 1 <= counts.get("WebContent", 0) <= 6
          and not (set(counts) - {"RequestServer", "ImageDecoder", "Compositor", "WebContent"}), dict(counts))
    check("launchParentIdentity", bool(ready) and all(item.get("parentPid") == pid
          and item.get("startupTokenVerified") is True and item.get("uiSocketTypeVerified") is True
          for item in ready), [{key: item.get(key) for key in (
              "role", "pid", "parentPid", "parentIdentitySource", "socketPeerVerified")} for item in ready])
    normal_roles = {"RequestServer", "Compositor"} if args.expect_shared_compositor else {"RequestServer"}
    isolated = [item for item in ready if item.get("role") not in normal_roles]
    normal = [item for item in ready if item.get("role") in normal_roles]
    check("serviceUidPolicy", bool(isolated) and len(normal) == len(normal_roles)
          and all(item.get("uid") == item.get("parentUid") and item.get("independentUid") is False
                  and item.get("socketPeerVerified") is True for item in normal)
          and all(item.get("uid") != item.get("parentUid") and item.get("independentUid") is True
                  and item.get("isolationVerified") is True for item in isolated)
          and len({item.get("uid") for item in isolated}) == len(isolated),
          [{key: item.get(key) for key in ("role", "pid", "uid", "parentUid")} for item in ready])
    check("serviceResources", bool(ready) and all(item.get("resourceCatalog", {}).get("passed") is True
          and item["resourceCatalog"].get("resourceUriPassed") is True
          and item["resourceCatalog"].get("boundedSharedMappingPassed") is True for item in ready),
          [{"role": item.get("role"), "resourceCatalog": item.get("resourceCatalog")} for item in ready])
    check("noObservedServiceFailure", not errors, errors)
    if "capturedAt" in report:
        captured = datetime.datetime.fromisoformat(report["capturedAt"].replace("Z", "+00:00"))
        age = (datetime.datetime.now(datetime.timezone.utc) - captured).total_seconds()
        check("freshEventLoopObservation", -10 <= age <= 10 and report.get("observationCount", 0) >= 2,
              {"capturedAt": report["capturedAt"], "ageSeconds": round(age, 1),
               "observationCount": report.get("observationCount")})
    if args.expect_input:
        check("fixtureNavigationAndInput", report.get("smokeNavigationSent") is True
              and report.get("smokeAddressBarCommitMatches") is True
              and report.get("smokeDomCssJsPngTitleObserved") is True
              and report.get("smokeKeyboardTitleObserved") is True
              and report.get("smokeKeyboardAndImeEventsSent") is True
              and len(windows) == 1 and windows[0].get("title") == "OH-Ladybird INPUT PASS - Ladybird",
              {key: report.get(key) for key in ("smokeNavigationSent", "smokeAddressBarCommitMatches",
                  "smokeDomCssJsPngTitleObserved", "smokeKeyboardTitleObserved", "smokeKeyboardAndImeEventsSent")})
    if args.expect_webgl:
        graphics = [line for line in log.splitlines() if "OHLadybird.NativeGraphics PID " in line]
        compositor_pids = {item.get("pid") for item in ready if item.get("role") == "Compositor"}
        check("actualANGLEContext", report.get("experimentalWebGLActive") is True and bool(graphics)
              and any(any(f"NativeGraphics PID {child_pid}: WebGL{args.webgl_version} context created;" in line
                          for child_pid in compositor_pids)
                      and "renderer=ANGLE" in line and "version=OpenGL ES" in line for line in graphics)
              and not any(" failed:" in line for line in graphics), graphics)
        check("webglShaderDrawReadbackAndValidation", report.get("webglFixtureAddressCommitMatches") is True
              and report.get("webglFixtureNavigationSent") is True and len(windows) == 1
              and (report.get("webglValidation", {}).get("result") == "PASS" if args.expect_webgl_validation
                   else windows[0].get("title") == "OH-Ladybird WEBGL1 PASS - Ladybird"),
              {"scope": f"Actual WebGL{args.webgl_version} shader/link/draw, center/clear pixel readback, resize, invalid shader/enum rejection",
               "report": {key: report.get(key) for key in ("webglFixtureAddressCommitMatches", "webglFixtureNavigationSent")}})
    if args.expect_webgl_disabled or args.expect_experimental_disabled:
        check("experimentalWebGLDisabled", report.get("experimentalWebGLActive") is False
              and report.get("experimentalWebGLSaved") is args.expect_webgl_consent_saved
              and report.get("experimentalFeaturesMenuInstalled") is True
              and not any("OHLadybird.NativeGraphics PID " in line for line in log.splitlines())
              and all(item.get("experimentalWebGL") is False for item in ready),
              {key: report.get(key) for key in ("experimentalWebGLActive", "experimentalWebGLSaved", "experimentalFeaturesMenuInstalled")})
    if args.expect_webgl_consent_saved:
        keys = ("webglConsentCancelButtonObserved", "webglConsentCancelKeepsDisabled",
                "webglConsentAcceptButtonObserved", "webglConsentSavedPendingRestart")
        check("actualCancelConfirmPendingRestart", all(report.get(key) is True for key in keys)
              and report.get("experimentalWebGLActive") is False
              and report.get("experimentalWebGLSaved") is True, {key: report.get(key) for key in keys})
    if args.expect_webgl_disabled:
        check("disabledFixtureContextIsNull", report.get("webglFixtureAddressCommitMatches") is True
              and report.get("webglFixtureNavigationSent") is True and len(windows) == 1
              and (report.get("webglValidation", {}).get("disabledContextIsNull") is True if args.expect_webgl_validation
                   else windows[0].get("title") == "OH-Ladybird WEBGL1 DISABLED - Ladybird"),
              "Real canvas.getContext must return null with the setting off")
    if args.expect_webgl_validation:
        validation = report.get("webglValidation", {})
        check("validationEvidenceFromRealPage", report.get("webglValidationTitleReceived") is True
              and validation.get("schemaVersion") == 1
              and validation.get("runId") == report.get("webglValidationRunId")
              and validation.get("webglVersion", 1) == args.webgl_version, validation)
        if args.expect_webgl:
            required = {"contextAndZeroInitialization", "shaderCompileAndLink", "indexedTriangleReadback",
                        "typedTextureUploadAndSampling", "canvasTextureUploadAndFlipY", "framebufferReadback",
                        "depthOcclusion", "stencilMask", "alphaBlend", "resizeAndDrawingBuffer",
                        "invalidShaderRejected", "invalidEnumRejected", "bufferBoundsRejected",
                        "resourceCreateDeleteCycles", "multipleCanvasContexts", "continuousRendering"}
            if args.webgl_version == 2:
                required |= {"webgl2VersionAndLimits", "glsl300AndIntegerUniforms", "vertexArraysAndInstancing",
                             "texture3DAndArrayLayers", "multipleRenderTargets", "multisampleResolve",
                             "uniformBufferObjects", "transformFeedbackReadback", "bufferCopyAndReadback",
                             "pixelPackBufferReadback", "samplerObjects", "syncAndOcclusionQueries"}
            cases = validation.get("cases", [])
            check(f"webgl{args.webgl_version}FunctionalCases", {item.get("name") for item in cases} == required
                  and len(cases) == len(required) and all(item.get("status") == "PASS" for item in cases), cases)
            check("threeMinuteChangingPixelRendering", validation.get("result") == "PASS"
                  and validation.get("renderElapsedMs", 0) >= 180000 and validation.get("frames", 0) >= 120
                  and validation.get("continuousResizeCount", 0) >= 1 and validation.get("timerDriven") is True,
                  {key: validation.get(key) for key in ("frames", "renderElapsedMs", "continuousResizeCount", "timerDriven", "documentHidden")})
    check("browserStillRunning", run("shell", "pidof", args.bundle) == pid_text, pid)
    result = {"schemaVersion": 1, "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "bundleName": args.bundle, "pid": pid, "checks": checks,
              "runtimeSmoke": "PASS" if all(item["status"] == "PASS" for item in checks) else "FAIL",
              "scope": "Original Qt window, expected title and observed native service startup; full browser acceptance pending"}
    (args.output_dir / "device-runtime-checks.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for item in checks:
        print(item["status"], item["name"])
    raise SystemExit(0 if result["runtimeSmoke"] == "PASS" else 1)


if __name__ == "__main__":
    main()
