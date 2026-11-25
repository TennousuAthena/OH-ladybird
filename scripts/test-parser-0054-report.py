import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


report = runpy.run_path(str(Path(__file__).with_name('report-parser-0054-pairs.py')))['report']


class PairCounts(unittest.TestCase):
    def evaluate(self, count, skip_speed, speed_pairs=1):
        with tempfile.TemporaryDirectory() as temp:
            directories = []
            packages = dict(matchedForMeasurement=True)
            for arm, name in enumerate(('without', 'with0054')):
                directory = Path(temp)/name
                directories.append(directory)
                digest = str(arm)*64
                packages[name] = dict(sha256=digest)
                install = directory/'install'
                for stage in ('before', 'after'):
                    (install/stage).mkdir(parents=True)
                    for filename in ('browser-performance-options.json', 'browser-experimental.json'):
                        (install/stage/filename).write_bytes(b'{}')
                (install/'package.sha256').write_text(digest)
                (install/'install.log').write_text('install bundle successfully')
                for index, case in enumerate(('go','lua','python','speedometer')):
                    if case == 'speedometer' and skip_speed:
                        (directory/'speed-skipped.txt').write_text('静音预检失败')
                        continue
                    (directory/case).mkdir()
                    rows = [dict(browser='ladybird', valid=True, pair=pair, runId=f'{arm*1000+index*100+pair:032x}',
                                 temperatureTenthsC=300, viewport=[500,500], screenRect=[0,0,900,900], brightness=20)
                            for pair in range(1, (speed_pairs if case == 'speedometer' else count) + 1)]
                    (directory/case/'summary.json').write_text(json.dumps(rows))
            def readings(row, case, directory, devices):
                devices.add('fixture')
                return {'value': 1}
            with patch.dict(report.__globals__, {'values': readings}):
                return report(packages, *directories)

    def test_single_pair_or_skipped_speed_is_incomplete(self):
        self.assertEqual(self.evaluate(1, False)['missingPairs'], dict.fromkeys(('go','lua','python'),4))
        partial = self.evaluate(5, True)
        self.assertFalse(partial['complete'])
        self.assertEqual(partial['missingPairs'], {'speedometer':1})
        self.assertEqual(len(partial['pairs']), 15)

    def test_one_speed_pair_and_five_per_mirror(self):
        result = self.evaluate(5, False)
        self.assertTrue(result['complete'])
        self.assertEqual(len(result['pairs']), 16)

    def test_extra_speed_pairs_are_preserved(self):
        self.assertEqual(self.evaluate(5, False, speed_pairs=5)['validPairs']['speedometer'], 5)


if __name__ == '__main__':
    unittest.main()
