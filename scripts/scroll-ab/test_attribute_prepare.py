import json
from collections import defaultdict
from pathlib import Path
import unittest

from attribute_prepare import prepare_phases, report


class PrepareAttributionTest(unittest.TestCase):
    def test_archived_events_reproduce_full_capture(self):
        directory = Path(__file__).resolve().parents[2] / 'docs/evidence/scroll-0055-41cf654f'
        archived = json.loads((directory / 'raw-report.json').read_bytes())
        replayed = report(directory)
        for key in ('inputSha256', 'eventTypes'):
            archived.pop(key)
            replayed.pop(key)
        self.assertEqual(archived, replayed)

    def test_optional_phases_require_same_frame_thread_and_list(self):
        events = defaultdict(list)
        frame = dict(compositorPid=2, frameId=77, context=9)
        for stage, stamp in [(24, 1), (42, 2), (43, 4), (50, 5), (51, 8), (25, 9)]:
            events[2, 77, stage].append((stamp, 'compositor-2', 9, 3))
        self.assertEqual(prepare_phases(events, frame), {'frameDamage': (2, 4), 'compositeLayers': (5, 8)})
        for endpoint in [[], [(4, 'worker-4', 9, 3)], [(4, 'compositor-2', 9, 5)],
                         [(6, 'compositor-2', 9, 3)], [(4, 'compositor-2', 9, 3)] * 2]:
            events[2, 77, 43] = endpoint
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                prepare_phases(events, frame)
