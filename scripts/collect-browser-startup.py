#!/usr/bin/env python3
"""Bounded cold-start observations, after confirming an idle PC and temporary keep-awake.

Does not install, clear data, change settings, enable optimizations or retry a
failed launch within an attempt. Requires the loader's diagnostic-run-id hook.
Window readiness is an upper bound, not first interaction or physical display.
"""
import argparse
from collections import Counter
import datetime
import hashlib
import json
import os
import re
from pathlib import Path
import shlex
import subprocess
import time
import uuid

BUNDLE = "moe.kiwi.ladybird"
PRIVATE = "/data/storage/el2/base/files/"
FAILURES = ("Native Child Process initialization failed", "launch failed:",
            "startup failed:", "process crashed!", "returned an error:",
            "Runtime error:", "VERIFICATION FAILED:", "UNEXPECTED ERROR:")


def assess(report, log, pid, run_id, expected_title, service_model="legacy"):
    current = report.get("diagnosticRunId") == run_id and report.get("pid") == pid and pid > 0
    if not current:
        return {"ready": False, "current": False, "errors": ["stale or unrelated report"]}
    records, malformed = [], False
    log = re.sub(r"\x1b\[[0-9;]*m", "", log)
    for line in log.splitlines():
        if "OHLadybird.NativeReady " in line:
            try:
                record = json.loads(line.split("OHLadybird.NativeReady ", 1)[1])
                if isinstance(record, dict) and isinstance(record.get("role"), str):
                    records.append(record)
                else:
                    malformed = True
            except ValueError:
                malformed = True
    counts = Counter(item.get("role") for item in records)
    allowed = {"RequestServer", "ImageDecoder", "Compositor", "WebContent"}
    services_ready = counts["Compositor"] == 1 and 1 <= counts["WebContent"] <= 6
    if service_model == "site-isolated":
        allowed.update(("AudioServer", "VideoDecoderServer", "MediaServer"))
        services_ready &= counts["RequestServer"] >= 1
    else:
        services_ready &= counts["RequestServer"] == counts["ImageDecoder"] == 1
    windows = [w for w in report.get("windows", []) if w.get("class") == "Ladybird::BrowserWindow"]
    errors = [line for line in log.splitlines() if any(marker in line for marker in FAILURES)]
    checks = {
        "frontend": report.get("stage") == "executing upstream Qt frontend",
        "eventLoop": report.get("qtEventLoopObserved") is True,
        "window": len(windows) == 1 and windows[0].get("width", 0) > 0
                  and windows[0].get("height", 0) > 0 and windows[0].get("lineEdits", 0) > 0
                  and windows[0].get("webContentViews", 0) > 0,
        "pageTitle": len(windows) == 1 and windows[0].get("title") == expected_title,
        "services": services_ready and not (set(counts) - allowed),
        "parentIdentity": bool(records) and all(item.get("parentPid") == pid
                           and item.get("startupTokenVerified") is True
                           and item.get("isolationVerified") is True for item in records),
        "noObservedFailure": not errors and not malformed,
    }
    return {"ready": all(checks.values()), "current": True, "checks": checks, "errors": errors, "services": dict(counts)}


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hdc", default="/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc")
    parser.add_argument("--device", required=True)
    parser.add_argument("--hap", type=Path, required=True, help="Frozen HAP provenance; this does not prove which HAP is installed")
    parser.add_argument("--expected-title", required=True)
    parser.add_argument("--service-model", choices=("legacy", "site-isolated"), default="legacy")
    parser.add_argument("--url", help="Optional fixed HTTP(S) page; otherwise ordinary startup")
    parser.add_argument("--runs", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--conditions", type=Path, required=True, help="Recorded PC identity, idle ownership, temperature/power and verified temporary keep-awake; retained verbatim")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    conditions = json.loads(args.conditions.read_text())
    if (conditions.get("device") != args.device or conditions.get("deviceClass") not in ("pc", "2in1")
            or conditions.get("idleForProject") is not True or conditions.get("keepAwakeVerified") is not True):
        parser.error("需要先确认本项目空闲 PC，并记录临时保活及闲置连接验证")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    summary = {"schemaVersion": 1, "capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "device": args.device, "conditions": conditions, "attempts": [],
               "suppliedHapSha256": hashlib.sha256(args.hap.read_bytes()).hexdigest(),
               "installedHapVerified": False, "firstInteractiveMs": None,
               "scope": "Fresh process and run ID, expected Qt window/title and verified native helper readiness. Polling upper bound; physical first paint, system IME, page interaction and screen FPS require separate evidence."}

    def save():
        summary["readyCount"] = sum(a.get("ready") is True for a in summary["attempts"])
        summary["attemptCount"] = len(summary["attempts"])
        summary["readyRate"] = summary["readyCount"] / summary["attemptCount"] if summary["attemptCount"] else None
        (args.output_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")

    def run(*command, optional=False):
        result = subprocess.run([args.hdc, "-t", args.device, *command], text=True, capture_output=True, timeout=8)
        text = result.stdout + result.stderr
        if result.returncode or "[Fail]" in text or "error:" in text.lower():
            if optional:
                return None
            raise RuntimeError(text.strip())
        return result.stdout.strip()

    def remote(*command):
        return run("shell", shlex.join(command))

    def receive(name, directory):
        path = directory / name
        if run("file", "recv", "-b", BUNDLE, PRIVATE + name, str(path), optional=True) is not None and path.exists():
            return path.read_bytes()
        return None

    def settings_snapshot(label):
        directory = args.output_dir / label
        directory.mkdir()
        result = {}
        for name in ("browser-experimental.json", "browser-performance-options.json"):
            data = receive(name, directory)
            # A failed receive cannot prove a missing file. Keep it unknown.
            result[name] = hashlib.sha256(data).hexdigest() if data is not None else None
        return result

    save()
    summary["settingsBefore"] = settings_snapshot("settings-before")
    for index in range(args.runs):
        directory = args.output_dir / f"attempt-{index + 1:02d}"
        directory.mkdir()
        attempt = {"runId": uuid.uuid4().hex, "ready": False, "firstInteractiveMs": None}
        summary["attempts"].append(attempt)
        try:
            remote("aa", "force-stop", BUNDLE)
            stop_deadline = time.monotonic() + 8
            while remote("pidof", BUNDLE):
                if time.monotonic() >= stop_deadline:
                    raise RuntimeError("上一进程未退出；停止本轮，避免沿用旧 PID")
                time.sleep(.2)
            argv = ["--diagnostic-run-id=" + attempt["runId"]]
            if args.url:
                argv.append(args.url)
            began = time.monotonic()
            attempt["startedAt"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            output = remote("aa", "start", "-a", "QAbility", "-b", BUNDLE, "-m", "entry",
                            "--ps", "io.qt.appArgsJson", json.dumps(argv))
            (directory / "aa-start.txt").write_text(output + "\n")
            while time.monotonic() - began < 30:
                pid_text = remote("pidof", BUNDLE)
                raw = receive("browser-loader-report.json", directory)
                report = json.loads(raw) if raw else {}
                if report.get("diagnosticRunId") == attempt["runId"]:
                    log_bytes = receive("browser-startup.log", directory)
                    log = (log_bytes or b"").decode(errors="replace")
                    state = assess(report, log, int(pid_text) if pid_text.isdecimal() else -1, attempt["runId"], args.expected_title, args.service_model)
                    attempt.update(state)
                    attempt["pid"] = report.get("pid")
                    for key in ("performanceOptionsSaved", "performanceOptionsRequested", "performanceOptionsActive",
                                "experimentalWebGLSaved", "experimentalWebGLActive"):
                        attempt[key] = report.get(key)
                    if state["ready"]:
                        attempt["windowReadyUpperBoundMs"] = round((time.monotonic() - began) * 1000)
                        break
                    if (state.get("errors") and state["current"]) or report.get("stage") == "upstream frontend returned" or not pid_text:
                        break
                time.sleep(.25)
            attempt["observationElapsedMs"] = round((time.monotonic() - began) * 1000)
            # Archive this failure before any following attempt truncates app logs.
            receive("browser-loader-report.json", directory)
            receive("browser-startup.log", directory)
            if attempt["ready"] and remote("pidof", BUNDLE) != str(attempt.get("pid")):
                attempt["ready"] = False
                attempt.setdefault("errors", []).append("采集结束时 PID 已变化或退出")
        except Exception as error:
            attempt["error"] = str(error)
            for name in ("browser-loader-report.json", "browser-startup.log"):
                try:
                    receive(name, directory)
                except Exception:
                    pass
            save()
            # Transport/stop failures do not authorize further device mutations.
            break
        save()
    summary["settingsAfter"] = settings_snapshot("settings-after")
    summary["settingsBytesUnchanged"] = {
        name: (value == summary["settingsAfter"][name] if value is not None
               and summary["settingsAfter"][name] is not None else None)
        for name, value in summary["settingsBefore"].items()}
    # HDC -b requires an already-running debug app. A pre-start receive can
    # therefore fail even when the file exists; unknown is not preservation.
    summary["settingsEvidenceComplete"] = all(
        value is not None for value in summary["settingsBytesUnchanged"].values())
    summary["settingsPreservationVerified"] = (summary["settingsEvidenceComplete"]
        and all(summary["settingsBytesUnchanged"].values()))
    summary["observationChecksPassed"] = (summary["attemptCount"] == args.runs
        and summary["readyCount"] == args.runs and summary["settingsPreservationVerified"])
    if not summary["settingsEvidenceComplete"]:
        summary["evidenceGaps"] = ["设置快照读取不完整，不能确认字节保持；HDC -b 要求调试应用已启动。未知或无法核对的缺失状态不判通过。"]
    save()
    print(json.dumps({k: summary[k] for k in ("readyCount", "attemptCount", "readyRate",
        "settingsEvidenceComplete", "settingsPreservationVerified", "observationChecksPassed")}, ensure_ascii=False))
    return 0 if summary["observationChecksPassed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
