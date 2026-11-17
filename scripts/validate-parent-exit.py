#!/usr/bin/env python3
"""Start the dedicated diagnostic HAP and measure native parent-death cleanup."""
import argparse
import datetime
import json
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = "org.ohladybird.qtprobe"
CHILD_NAME = BUNDLE + ":LadybirdLivenessProbe"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True)
    parser.add_argument("--hdc", type=Path, default=Path("/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc"))
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build/stage1/child-parent-exit-runtime")
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    commands = []
    checks = []

    def run(*arguments):
        result = subprocess.run([str(args.hdc), "-t", args.device, *arguments], capture_output=True, text=True, timeout=15)
        output = (result.stdout + result.stderr).strip()
        commands.append({"arguments": list(arguments), "exitCode": result.returncode, "output": output})
        return result.returncode, output

    def pids(name):
        _, output = run("shell", "pidof", name)
        return [int(value) for value in output.split() if value.isdecimal()]

    def fetch(name):
        with tempfile.TemporaryDirectory(prefix="oh-ladybird-parent-exit-") as directory:
            target = Path(directory) / name
            code, _ = run("file", "recv", "-b", BUNDLE, "/data/storage/el2/base/files/" + name, str(target))
            if code != 0 or not target.is_file():
                return None
            try:
                return json.loads(target.read_text())
            except (ValueError, OSError):
                return None

    def check(name, passed, details):
        checks.append({"name": name, "status": "PASS" if passed else "FAIL", "details": details})
        print(f"{'PASS' if passed else 'FAIL'} {name}", flush=True)
        if not passed:
            raise ValueError(name)

    snapshots = []
    started = time.monotonic()
    try:
        code, output = run("shell", "aa", "start", "-a", "QAbility", "-b", BUNDLE, "-m", "entry")
        check("startDedicatedHap", code == 0 and "successfully" in output, output)
        report = None
        while time.monotonic() - started < 10:
            report = fetch("gate-a-report.json")
            if report and report.get("parentExitProbe", {}).get("childPid", 0) > 0 and pids(BUNDLE) == [report.get("processId")]:
                break
            time.sleep(0.3)
        check("freshDedicatedReport", report is not None and report.get("parentExitProbe", {}).get("delayMs") == 12000
              and report.get("nativeChildren", {}).get("passed") is True and pids(BUNDLE) == [report.get("processId")], report)
        bitmap = report.get("bitmap", {})
        check("nativeRegressionInLiveParent", report.get("cpu") == "arm64" and report.get("platform") == "ohos"
              and report.get("qtVersion", "").startswith("6.12.")
              and report.get("nativeToolchain", {}).get("rustFfiResult") == 13
              and all(report.get(key, {}).get("result") == 0 and report.get(key, {}).get("passed") is True
                      for key in ("nativeCore", "nativeIPC", "nativeJS", "nativeGfx", "nativeImages", "nativeChildren"))
              and bitmap.get("nativeFrames", 0) > 0 and bitmap.get("nativeRenderErrors") == 0
              and bitmap.get("stride", 0) >= bitmap.get("width", 1) * 4, bitmap)
        (args.output_dir / "device-report-before-exit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        parent_pid = report["processId"]
        child_pid = report["parentExitProbe"]["childPid"]
        first = fetch("child-liveness.json")
        check("liveNamedChild", pids(CHILD_NAME) == [child_pid] and first is not None
              and first.get("parentPid") == parent_pid and first.get("childPid") == child_pid, first)
        snapshots.append(first)
        time.sleep(0.8)
        second = fetch("child-liveness.json")
        check("independentHeartbeatAdvances", second is not None and second.get("childPid") == child_pid
              and second.get("beat", 0) > first.get("beat", 0), second)
        snapshots.append(second)
        while time.monotonic() - started < 30 and pids(BUNDLE):
            time.sleep(0.5)
        check("parentProcessExited", not pids(BUNDLE) and time.monotonic() - started < 30,
              {"parentPid": parent_pid, "elapsedSeconds": round(time.monotonic() - started, 2)})
        time.sleep(1)
        third = fetch("child-liveness.json")
        snapshots.append(third)
        time.sleep(1)
        fourth = fetch("child-liveness.json")
        snapshots.append(fourth)
        check("platformEndedNamedChild", not pids(CHILD_NAME), {"childPid": child_pid})
        check("heartbeatStoppedBeforeDiagnosticTimeout", third is not None and third == fourth
              and third.get("childPid") == child_pid and third.get("beat", 480) < 479
              and time.monotonic() - started < 40, {"before": third, "after": fourth})
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as error:
        checks.append({"name": "completion", "status": "FAIL", "details": str(error)})
    result = {"capturedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(), "bundleName": BUNDLE,
              "method": "QApplication quit followed by _Exit in dedicated diagnostic parent; helper has no parent polling or peer-EOF shutdown",
              "checks": checks, "snapshots": snapshots, "commands": commands,
              "parentExit": "PASS" if all(item["status"] == "PASS" for item in checks) else "FAIL"}
    result["runtimeSmoke"] = result["parentExit"]
    (args.output_dir / "parent-exit-checks.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print("Parent exit cleanup: " + result["parentExit"], flush=True)
    return 0 if result["parentExit"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
