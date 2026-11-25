import hashlib
import json
import runpy
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


api = runpy.run_path(str(Path(__file__).with_name('summarize-final-performance.py')))
FINAL = 'f' * 64
SUITE = 'JetStream2.2'
POWER = '''Current State: AWAKE
ScreenOffTime: Timeout=-1ms
pluggedType: 1
Auto Adjust Brightness: OFF
DeviceBrightness=2
Last Screen Off: 10
Last Refresh: 20
temperature: 280
'''


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return hashlib.sha256(path.read_bytes()).hexdigest()


class PerformanceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for side, sha in [('0047', api['BASELINE']), ('final', FINAL)]:
            folder = self.root / side
            folder.mkdir()
            (folder / 'package.sha256').write_text(sha + '  signed.hap')
            (folder / 'install.log').write_text('install bundle successfully')
        write(self.root / 'bundle.json', dict(name=api['SYSTEM'], versionName='1'))

    def fixtures(self, comparator, count=5):
        entries = []
        for pair in range(1, count + 1):
            order = ('final', comparator) if pair % 2 else (comparator, 'final')
            for side in order:
                sequence = len(entries) + (100 if comparator == '0047' else 1)
                rid = f'{sequence:032x}'
                browser = 'system' if side == 'system' else 'ladybird'
                folder = self.root / rid
                arm = folder / f'{pair}-{browser}'
                arm.mkdir(parents=True)
                for name in ('conditions.txt', 'conditions-end.txt'):
                    (arm / name).write_text(POWER)
                (arm / 'run-id.txt').write_text(rid)
                score = pair * (1 if side == 'final' else 2)
                row = dict(runId=rid, suite=SUITE, score=score, valid=True, completed=True, brightness=2,
                           browser=browser, screenRect=[0, 0, 100, 100], pair=pair)
                source = folder / 'summary.json'
                sha = write(source, [row])
                write(folder / 'web.json', row)
                conditions = dict(brightness=2, screenRect=row['screenRect'], device='tablet', power='AC',
                                  fontScale=1, refreshHz=120, workloadSha256='b'*64)
                entry = dict(pair=pair, side=side, runId=rid, source=str(source.relative_to(self.root)),
                             sourceSha256=sha, startNs=sequence*3, endNs=sequence*3+1, conditions=conditions,
                             webReceipt='web.json')
                if side == 'system':
                    entry.update(bundleInfo='bundle.json', versionName='1')
                else:
                    entry.update(install=side, hapSha256=FINAL if side == 'final' else api['BASELINE'])
                identity = {key: entry[key] for key in ('runId', 'startNs', 'endNs', 'conditions',
                            'versionName' if side == 'system' else 'hapSha256')}
                write(folder / (rid + '.identity.json'), dict(**identity, device='tablet', bundle=api['SYSTEM'] if side == 'system' else api['LADY']))
                entries.append(entry)
        return entries

    def summary(self, rows):
        return api['summarize'](self.root, SUITE, 'system', rows, FINAL)

    def test_two_comparisons_and_statistics(self):
        for side in ('system', '0047'):
            write(self.root / side / (SUITE + '.json'), self.fixtures(side, 6))
        result = api['report'](self.root, FINAL)
        for side, cases in result['comparisons'].items():
            self.assertEqual(set(cases), set(api['CASES']))
            self.assertFalse(cases['cold']['complete'])
            score = cases[SUITE]['metrics']['score']
            self.assertEqual(score['final'], dict(median=3.5, min=1, max=6))
            self.assertEqual(score[side], dict(median=7, min=2, max=12))
            self.assertEqual(score['medianPairedDelta'], -3.5)
        path = self.root / '0047' / (SUITE + '.json')
        rows = api['read'](path)
        for row in rows:
            if row['side'] == '0047':
                row['hapSha256'] = FINAL
        write(path, rows)
        result = api['report'](self.root, FINAL)['comparisons']
        self.assertFalse(result['0047'][SUITE]['complete'])
        self.assertTrue(result['system'][SUITE]['complete'])

    def test_collector_formats(self):
        entry = self.fixtures('system')[0]
        rid = entry['runId']
        source = self.root / entry['source']
        directory = source.parent / '1-ladybird'
        row, = api['read'](source)
        def values(case, data):
            return api['extract'](case, entry, source, data, api['LADY'])
        trace = dict(valid=True, matched=100, acquired=101, intervalFps=60, p95Ms=16.7)
        write(directory / 'scroll/summary.json', trace)
        self.assertEqual(values('fps', [dict(row, suite='navigation', scroll=trace)])['fps'], 60)
        mirror = dict(row, suite='mirror', page='lua', api='L2', viewport=[100,100],
                      timing=dict(responseStart=3, loadEventEnd=20, domContentLoadedEventEnd=10), pssKiB=123)
        write(source.parent / entry['webReceipt'], dict(mirror, pair='1'))
        self.assertEqual(values('mirror-lua', [mirror])['domMs'], 10)
        with self.assertRaises(ValueError):
            values('mirror-lua', [dict(mirror, timing=dict(mirror['timing'], responseStart=8))])
        write(directory / 'pss/summary.json', dict(bundle=api['LADY'], device='tablet', processes=[dict(name=api['LADY'], pid=2, pssKiB=123)], attributedPssKiB=123))
        self.assertEqual(values('pss-lua', [mirror])['pssKiB'], 123)
        cold = dict(url='http://localhost/'+rid, pair=1, bundle=api['LADY'], passed=True, firstFrame=dict(ms=80),
                    domClickMs=300, firstInteractiveBoundsMs=[290, 310], brightnessBefore=2, brightnessAfter=2, screenRect=row['screenRect'])
        directory = source.parent / ('1-' + api['LADY'])
        directory.mkdir()
        for stage in ('before', 'after'):
            (directory / ('conditions-' + stage + '.txt')).write_text(POWER)
        self.assertEqual(values('cold', [cold])['firstFrameMs'], 80)
        folder = source.parent
        for stage in ('before', 'after'):
            (folder.parent / (folder.name + '-conditions-' + stage + '.txt')).write_text(POWER)
        directory = folder / api['LADY']
        url = 'http://localhost/media.html?run=' + rid + '&seek=test&src=/av1.mp4'
        write(directory / 'launch.json', dict(bundle=api['LADY'], url=url, argv=[json.dumps(['--performance-hardware-video=on', url])]))
        write(directory / 'seek.json', dict(url=url, runId='test', landed=16, steadyEnd=5))
        write(directory / 'media.json', dict(url=url, runId=rid, total=100, dropped=0, end=22, resumedAt=17,
                                            visibility=[dict(state='hidden'), dict(state='visible')]))
        write(directory / 'decoder.json', dict(path='software-output', producing=['libdav1d']))
        write(directory / 'audio-callbacks.json', dict(callbacks=[{}]))
        write(directory / 'cpu.json', dict(browserCpuPercentOfDevice=4.5))
        write(directory / 'first-frame.json', dict(ms=80))
        measured = dict(decoderPath='software-output', producing=['libdav1d'], totalFrames=100, droppedFrames=0,
                        audioCallbacks=1, cpuPercentOfDevice=4.5, firstFrameMs=80)
        video = dict(complete=True, missing=[], measurements={api['LADY']: measured})
        self.assertEqual(values('video-av1-on', video)['droppedPercent'], 0)
        with self.assertRaises(ValueError):
            values('video-h264-on', video)

    def test_warm_mirror_viewports_by_side(self):
        rows = self.fixtures('system')
        sizes = {'final': [1193, 776], 'system': [1201, 769]}
        for row in rows:
            row['conditions'].update(mirrorProtocol='warm-project-v1', viewport=sizes[row['side']],
                                     screenRect=[0 if row['side']=='final' else 675, 75, 2280, 1710])
        summarize = api['summarize']
        with patch.dict(summarize.__globals__, sample=lambda *args: dict(loadMs=1)):
            result = summarize(self.root, 'mirror-go', 'system', rows, FINAL)
            self.assertEqual(result['validPairs'], 5)
            self.assertEqual(result['cssViewportBySide'], sizes)
            for row in rows[-2:]:
                for key, value, reason in [('viewport', [1193, 769], row['side']+' CSS 视口跨轮漂移'),
                                           ('screenRect', [0, 75, 2200, 1710], '配对条件漂移'),
                                           ('brightness', 3, '配对条件漂移')]:
                    with self.subTest(side=row['side'], key=key), patch.dict(row['conditions'], {key: value}):
                        result = summarize(self.root, 'mirror-go', 'system', rows, FINAL)
                        self.assertEqual(result['validPairs'], 4)
                        self.assertIn(reason, result['rejected'][0]['reason'])
                        self.assertEqual(result['cssViewportBySide'], sizes)

    def test_rejections(self):
        rows = self.fixtures('system')
        self.assertTrue(self.summary(list(reversed(rows)))['complete'])
        for key, value in [('error', 'timeout'), ('sourceSha256', '0'*64), ('hapSha256', api['BASELINE'])]:
            with self.subTest(key=key):
                bad = [dict(rows[0], **{key: value}), *rows[1:]]
                result = self.summary(bad)
                self.assertEqual(result['validPairs'], 4)
                self.assertNotIn('metrics', result)
        self.assertFalse(self.summary(rows[:-1])['complete'])
        with self.assertRaisesRegex(ValueError, '重复'):
            self.summary([dict(rows[0], runId=rows[1]['runId']), *rows[1:]])
        order = [dict(row) for row in rows]
        for key in ('startNs', 'endNs'):
            order[2][key], order[3][key] = order[3][key], order[2][key]
        for arm in order[2:4]:
            path = self.root / arm['runId'] / (arm['runId'] + '.identity.json')
            write(path, dict(api['read'](path), startNs=arm['startNs'], endNs=arm['endNs']))
        self.assertIn('交替', self.summary(order)['rejected'][0]['reason'])
        folder = self.root / rows[0]['runId'] / '1-ladybird'
        (folder / 'crash.json').write_text('{}')
        self.assertFalse(self.summary(rows)['complete'])
        (folder / 'crash.json').unlink()
        (folder / 'conditions-end.txt').write_text(POWER.replace('Brightness=2', 'Brightness=3'))
        self.assertFalse(self.summary(rows)['complete'])


if __name__ == '__main__':
    unittest.main()
