"""Reject stale and incomplete startup evidence without connecting to any device."""
import importlib.util
from pathlib import Path
import json
import unittest

spec = importlib.util.spec_from_file_location("startup", Path(__file__).resolve().parents[2] / "scripts/collect-browser-startup.py")
startup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(startup)


class StartupEvidence(unittest.TestCase):
    def setUp(self):
        self.run_id = "a" * 32
        self.report = {"pid": 101, "diagnosticRunId": self.run_id,
                       "stage": "executing upstream Qt frontend", "qtEventLoopObserved": True,
                       "windows": [{"class": "Ladybird::BrowserWindow", "title": "Fixture - Ladybird",
                                    "width": 900, "height": 600, "lineEdits": 1, "webContentViews": 1}]}
        self.log = "\n".join("OHLadybird.NativeReady " + json.dumps({
            "role": role, "parentPid": 101, "startupTokenVerified": True, "isolationVerified": True})
            for role in ("RequestServer", "ImageDecoder", "Compositor", "WebContent"))

    def assess(self, **overrides):
        return startup.assess(overrides.get("report", self.report), overrides.get("log", self.log),
                              overrides.get("pid", 101), overrides.get("run_id", self.run_id), "Fixture - Ladybird")

    def test_valid_window_and_helpers(self):
        self.assertTrue(self.assess()["ready"])

    def test_site_isolated_page_can_start_before_image_decode(self):
        without_decoder = chr(10).join(line for line in self.log.splitlines() if 'ImageDecoder' not in line)
        self.assertFalse(self.assess(log=without_decoder)['ready'])
        result = startup.assess(self.report, without_decoder, 101, self.run_id, 'Fixture - Ladybird', 'site-isolated')
        self.assertTrue(result['ready'])
        self.assertNotIn('ImageDecoder', result['services'])

    def test_colored_runtime_error_rejects_ready_window(self):
        text = chr(27) + '[31;1mRuntime error' + chr(27) + '[0m: disconnected'
        self.assertFalse(self.assess(log=self.log + chr(10) + text)['ready'])

    def test_old_pid_and_reused_pid_with_old_run_are_rejected(self):
        self.assertFalse(self.assess(pid=102)["ready"])
        self.assertFalse(self.assess(run_id="b" * 32)["ready"])

    def test_aa_success_or_pid_alone_is_insufficient(self):
        self.assertFalse(self.assess(report={}, log="start ability successfully")["ready"])
        self.report["windows"] = []
        self.assertFalse(self.assess()["ready"])

    def test_service_error_and_malformed_ready_record_fail(self):
        for text in ("Native Child Process initialization failed: 16000050", "OHLadybird.NativeReady {broken"):
            self.assertFalse(self.assess(log=self.log + "\n" + text)["ready"])

    def test_title_and_parent_identity_are_required(self):
        self.report["windows"][0]["title"] = "Opening the desk…"
        self.assertFalse(self.assess()["ready"])
        self.report["windows"][0]["title"] = "Fixture - Ladybird"
        self.assertFalse(self.assess(log=self.log.replace('"parentPid": 101', '"parentPid": 99'))["ready"])


if __name__ == "__main__":
    unittest.main()
