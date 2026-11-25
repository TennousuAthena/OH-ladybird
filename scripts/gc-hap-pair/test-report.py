"""Synthetic offline evidence for the acceptance rules."""
import json
from pathlib import Path
import runpy
import unittest


assess = runpy.run_path(str(Path(__file__).with_name('check-report.py')))['assess']
report = {'pid': 123, 'diagnosticRunId': 'fixture'}


def record(**updates):
    fields = dict(role='WebContent', pid=125, parentPid=123, uid=2, parentUid=1,
                  independentUid=True, isolationVerified=True, startupTokenVerified=True,
                  uiSocketTypeVerified=True, gcMarkerThreads=2, gcMarkerConfigSource='environment')
    return 'OHLadybird.NativeReady ' + json.dumps(fields | updates) + '\n'


class Acceptance(unittest.TestCase):
    def test_same_count_different_sources(self):
        self.assertTrue(assess('ON', report, record(), 'fixture'))
        self.assertTrue(assess('OFF', report, record(gcMarkerConfigSource='default')))
        with self.assertRaises(ValueError):
            assess('OFF', report, record())

    def test_mismatches(self):
        for log in ('', 'OHLadybird.NativeReady {', record(role='Compositor'), record(uid=1),
                    record(startupTokenVerified=False), record(parentPid=124), record(gcMarkerThreads=None),
                    record(gcMarkerThreads=True), record() + record(pid=127, gcMarkerThreads=3)):
            with self.subTest(log=log), self.assertRaises(ValueError):
                assess('ON', report, log)
        with self.assertRaises(ValueError):
            assess('ON', report, record(), 'previous-run')


if __name__ == '__main__':
    unittest.main()
