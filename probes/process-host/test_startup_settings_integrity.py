"""Exercise the collector CLI with public HDC responses; never contact a device."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

source = Path(os.environ.get("LADYBIRD_STARTUP_COLLECTOR_UNDER_TEST",
    str(Path(__file__).resolve().parents[2] / "scripts/collect-browser-startup.py")))
spec = importlib.util.spec_from_file_location("startup_settings_collector", source)
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


class StartupSettingsIntegrity(unittest.TestCase):
    def exercise(self, *, before_readable=True, changed=False):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            conditions = root / "conditions.json"
            conditions.write_text(json.dumps({"device": "fake-pc", "deviceClass": "pc",
                "idleForProject": True, "keepAwakeVerified": True}))
            hap = root / "provenance-only.hap"
            hap.write_bytes(b"test provenance, not an installable package")
            state = {"alive": before_readable, "started": False, "runId": None}

            def fake_hdc(command, **kwargs):
                output = ""
                if command[3] == "shell":
                    words = shlex.split(command[4])
                    if words[:2] == ["aa", "force-stop"]:
                        state["alive"] = False
                    elif words[0] == "pidof":
                        output = "101\n" if state["alive"] else ""
                    elif words[:2] == ["aa", "start"]:
                        state.update(alive=True, started=True)
                        state["runId"] = json.loads(words[-1])[0].split("=", 1)[1]
                        output = "start ability successfully.\n"
                    else:
                        raise AssertionError(command)
                elif command[3:5] == ["file", "recv"]:
                    name, destination = Path(command[-2]).name, Path(command[-1])
                    if not state["alive"]:
                        # Actual HDC behavior: error text with host exit code 0.
                        output = "[Fail][E005101] Invalid bundle name: moe.kiwi.ladybird\n"
                    else:
                        if name == "browser-loader-report.json":
                            data = json.dumps({"pid": 101, "diagnosticRunId": state["runId"],
                                "stage": "executing upstream Qt frontend", "qtEventLoopObserved": True,
                                "windows": [{"class": "Ladybird::BrowserWindow", "width": 900,
                                    "height": 600, "lineEdits": 1, "webContentViews": 1,
                                    "title": "Fixture - Ladybird"}]})
                        elif name == "browser-startup.log":
                            data = "\n".join("OHLadybird.NativeReady " + json.dumps({"role": role,
                                "parentPid": 101, "startupTokenVerified": True, "isolationVerified": True})
                                for role in ("RequestServer", "ImageDecoder", "Compositor", "WebContent"))
                        else:
                            data = "changed settings" if changed and state["started"] else "original settings"
                        destination.write_text(data)
                        output = "FileTransfer finish\n"
                else:
                    raise AssertionError(command)
                return subprocess.CompletedProcess(command, 0, output, "")

            argv = [str(source), "--hdc", "fake-hdc", "--device", "fake-pc", "--hap", str(hap),
                "--conditions", str(conditions), "--runs", "1", "--expected-title", "Fixture - Ladybird",
                "--output-dir", str(root / "observations")]
            with mock.patch.object(sys, "argv", argv), mock.patch.object(collector.subprocess, "run", fake_hdc), contextlib.redirect_stdout(io.StringIO()):
                code = collector.main()
            summary = json.loads((root / "observations/summary.json").read_text())
            return code, summary

    def test_unknown_before_snapshot_cannot_pass_even_when_startup_is_ready(self):
        code, summary = self.exercise(before_readable=False)
        self.assertEqual(summary["readyCount"], 1)
        self.assertEqual(code, 1, "Unreadable settings must not be treated as preserved")
        self.assertFalse(summary["settingsEvidenceComplete"])
        self.assertFalse(summary["observationChecksPassed"])

    def test_readable_unchanged_settings_and_ready_window_pass(self):
        code, summary = self.exercise()
        self.assertEqual(code, 0)
        self.assertTrue(summary["settingsPreservationVerified"])
        self.assertTrue(summary["observationChecksPassed"])

    def test_changed_settings_fail_despite_ready_window(self):
        code, summary = self.exercise(changed=True)
        self.assertEqual(summary["readyCount"], 1)
        self.assertEqual(code, 1)
        self.assertTrue(summary["settingsEvidenceComplete"])
        self.assertFalse(summary["settingsPreservationVerified"])


if __name__ == "__main__":
    unittest.main()
