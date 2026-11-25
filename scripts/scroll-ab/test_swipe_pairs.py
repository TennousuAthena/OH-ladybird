import contextlib
import io
import json
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path

from swipe_pairs import collect_pairs, save, schedule, summarize


class SwipePairsTest(unittest.TestCase):
    def test_partial_pair_retry_and_paired_medians(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            root = Path(directory)
            save(root / 'selection.json', {'edition': 'normal'})
            calls = []
            failed = False

            def capture(path, hint, copy):
                nonlocal failed
                key = path.parent.parent.name
                calls.append((key, path.name))
                if key == '02-refresh' and path.name == 'off' and not failed:
                    failed = True
                    raise subprocess.CalledProcessError(1, 'fixture')
                index = int(key[:2]) - 1
                value = ([15, 100, 35, 45, 55, 65] if hint == 'on' else [10, 20, 30, 40, 50, 60])[index]
                rows = []
                for browser in ('ladybird', 'system'):
                    trace = dict(valid=True, pid=9, acquired=100, matched=100, intervalFps=25,
                                 fps=27, p50Ms=10, p95Ms=value, refreshHz=[60])
                    target = path / f'1-{browser}/scroll'
                    target.mkdir(parents=True)
                    save(target / 'summary.json', trace)
                    rid = uuid.uuid4().hex
                    row = dict(browser=browser, pair=1, suite='navigation', runId=rid, scroll=trace)
                    if browser == 'ladybird':
                        state = dict(pid=9, softwareWindowVsync=True, strideCopyRequested=copy == 'on', highRefreshWindow=hint == 'on')
                        settings = {key: {'present': False, 'sha256': None} for key in ('browser-experimental.json', 'browser-performance-options.json')}
                        row.update(active=dict(pageGpuPainting=False, frameScheduling=False, gpuImageSharing=False,
                                               partialRepaint=True, highRefreshWindow=hint == 'on'),
                                   windowRefresh0050=dict(start=state, end=state, runId=rid, requested=hint, verified=True,
                                                          changedSettings=[], settingsBefore=settings, settingsAfter=settings))
                    rows.append(row)
                save(path / 'summary.json', rows)

            collect_pairs(root, capture)
            self.assertEqual(summarize(root), 1)
            report = json.loads((root / 'swipe-summary.json').read_bytes())
            self.assertEqual(report['missing'], ['02-refresh'])
            self.assertEqual(set(report['comparisons']), {'copy'})
            calls.clear()
            collect_pairs(root, capture, '02-refresh')
            self.assertEqual(calls, [('02-refresh', 'refresh'), ('02-refresh', 'off')])
            self.assertEqual(len(list((root / '02-refresh').glob('attempt-*'))), 2)
            self.assertEqual(summarize(root), 0)
            timing = json.loads((root / 'swipe-summary.json').read_bytes())['comparisons']['refresh']['p95Ms']
            self.assertEqual(timing['pairedOnMinusOff'], {'median': 5, 'min': 5, 'max': 80})
            self.assertNotEqual(timing['on']['median'] - timing['off']['median'], 5)
            calls.clear()
            collect_pairs(root, capture)
            self.assertEqual(calls, [])
            for kind in ('copy', 'refresh'):
                orders = [order for order in schedule().values() if kind in order]
                self.assertEqual(orders.count(['off', kind]), 3)
                self.assertEqual(orders.count([kind, 'off']), 3)
            sample = next((root / '02-refresh').glob('attempt-*/off/summary.json'))
            rows = json.loads(sample.read_bytes())
            rows[0]['windowRefresh0050']['verified'] = False
            save(sample, rows)
            with self.assertRaises(ValueError):
                summarize(root)


if __name__ == '__main__':
    unittest.main()
