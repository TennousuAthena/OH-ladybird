import contextlib
import io
import json
import runpy
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


HERE = Path(__file__).parent
api = runpy.run_path(str(HERE/'final-performance.py'))
globals_ = api['acquire'].__globals__
POWER = runpy.run_path(str(HERE/'test-summarize-final-performance.py'))['POWER']


class HostReplay(unittest.TestCase):
    def test_holder_native_order_without_sidecars(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            session = root/'19-after'
            install = root/'19-after-install'
            install.mkdir()
            session.mkdir()
            sha = 'a'*64
            for folder in (session, install):
                (folder/'package.sha256').write_text(sha+'  signed.hap')
            (install/'install.log').write_text('install bundle successfully')
            (session/'results').mkdir()
            rows = []
            for pair in range(1,6):
                order = ('ladybird','system') if pair % 2 else ('system','ladybird')
                for browser in order:
                    index = len(rows)+1
                    directory = session/'go'/f'{pair}-{browser}'
                    (directory/'pss').mkdir(parents=True)
                    for label in ('conditions.txt','conditions-end.txt'):
                        (directory/label).write_text(POWER.replace('Refresh: 20',f'Refresh: {index}'))
                    bundle = api['stats']['SYSTEM' if browser == 'system' else 'LADY']
                    data = dict(bundle=bundle,device='fixture',processes=[dict(name=bundle,pid=1,pssKiB=123)],attributedPssKiB=123)
                    api['write_record'](directory/'pss/summary.json',data)
                    row = dict(suite='mirror',page='go',api='L2',pair=pair,browser=browser,runId=f'{index:032x}',
                               valid=True,timing=dict(responseStart=2,loadEventEnd=10,domContentLoadedEventEnd=8),pssKiB=123,
                               lastRefresh=index,lastScreenOff=10,brightness=2,screenRect=[0,0,100,100],viewport=[60,60],
                               fontScale=1,refreshHz=60,workloadSha256='b'*64)
                    api['write_record'](session/'results'/f'go-{pair}-{browser}.json',dict(row,pair=str(pair),userAgent='HuaweiBrowser/1'))
                    rows.append(row)
            source = session/'go/summary.json'
            api['write_record'](source, rows)
            receipt = dict(rowsSha256=api['digest'](source),runIds=[row['runId'] for row in rows])
            batch = dict(brightness=2,lastScreenOff=10,sessions=dict(after=dict(packageSha256=sha,directory='original/19-after',pages=dict(go=receipt))))
            api['write_record'](root/'19-report.json',batch)
            report = api['stats']['report'](root,sha)
            self.assertEqual(report['comparisons']['system']['mirror-go']['validPairs'],5)
            self.assertEqual(report['comparisons']['system']['mirror-go']['metrics']['responseStartMs']['system']['median'],2)
            self.assertEqual(report['comparisons']['system']['pss-go']['metrics']['pssKiB']['final']['median'],123)
            self.assertFalse(report['comparisons']['0047']['mirror-go']['complete'])
            self.assertFalse(api['stats']['report'](root,'c'*64)['comparisons']['system']['mirror-go']['complete'])
            source.write_bytes(source.read_bytes()+b' ')
            self.assertIn('error',api['stats']['report'](root,sha)['holderSessions'][sha]['pages']['go'])

    def test_operator_entry_and_detached_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root/'capture'
            proof = root/'idle.json'
            proof.write_text(json.dumps(dict(device='fixture', keepAwakeVerified=True, idleForProject=True)))
            final, baseline = root/'final.hap', root/'0047.hap'
            final.write_bytes(b'final')
            baseline.write_bytes(b'baseline')
            previous = []

            def fake_command(command, **kwargs):
                if command[0] == 'bash':
                    self.assertEqual(Path(command[1]).name, 'install-browser-preserving-settings.sh')
                    hap, folder = command[3], command[-1]
                    previous.append(hap)
                    folder.mkdir()
                    (folder/'package.sha256').write_text(api['digest'](hap))
                    (folder/'install.log').write_text('install bundle successfully')
                    return subprocess.CompletedProcess(command, 0)
                self.assertEqual(command[1:4], ['-t', 'fixture', 'shell'])
                query = command[-1]
                if query == 'param get const.product.model':
                    raw = 'HAD-W32'
                elif query == 'param get persist.sys.font_scale_for_user0':
                    raw = '1.15'
                elif query.startswith('bm dump -n '):
                    bundle = query.split()[-1]
                    raw = bundle + ':\n' + json.dumps(dict(name=bundle, versionName='1.2', updateTime=len(previous)))
                else:
                    self.assertIn('DisplayManagerService', query)
                    raw = 'RefreshRate:                  60'
                return subprocess.CompletedProcess(command, 0, stdout=raw, stderr='')

            def fake_collect(case, browser, arm, args, log):
                state = api['read'](arm/'begin.json')
                bundle = api['stats']['SYSTEM'] if browser == 'system' else api['stats']['LADY']
                folder = arm/'capture'
                dest = folder/('1-'+bundle)
                dest.mkdir(parents=True)
                for stage in ('before', 'after'):
                    (dest/f'conditions-{stage}.txt').write_text(POWER)
                record = dict(pair=1, bundle=bundle, url='http://localhost/'+state['attemptId'], passed=True,
                              brightnessBefore=2, brightnessAfter=2, screenRect=[0,0,100,100], firstFrame=dict(ms=25),
                              firstInteractiveBoundsMs=[100,150], domClickMs=110)
                source = folder/'summary.json'
                source.write_text(json.dumps([record]))
                return source

            args = ['--archive',str(archive),'--final-hap',str(final)]
            stats = globals_['stats']
            with contextlib.ExitStack() as stack:
                stack.enter_context(patch.dict(stats, BASELINE=api['digest'](baseline)))
                stack.enter_context(patch.dict(stats['sample'].__globals__, BASELINE=api['digest'](baseline)))
                stack.enter_context(patch.dict(globals_, collect=fake_collect))
                stack.enter_context(patch('subprocess.run', side_effect=fake_command))
                stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                result = api['main'](['run', *args, '--device','fixture','--conditions',str(proof),'--case','cold','--baseline-hap',str(baseline)])
                self.assertEqual(result, 0)
                self.assertEqual(previous[-1], final)
                expected = api['read'](archive/'final-performance.json')
                for side in ('system','0047'):
                    self.assertEqual(expected['comparisons'][side]['cold']['validPairs'],5)
                    (archive/side/'cold.json').unlink()
                moved = root/'moved'
                shutil.move(archive, moved)
                with patch('subprocess.run', side_effect=AssertionError('replay invoked a command')):
                    self.assertEqual(api['main'](['replay','--archive',str(moved),'--final-hap',str(final)]),1)
                    result = api['read'](moved/'final-performance.json')
                    for side in ('system','0047'):
                        self.assertEqual(result['comparisons'][side]['cold'], expected['comparisons'][side]['cold'])
                    arm = moved/'runs/0047/cold/1/final'
                    source = arm/'capture/summary.json'
                    source.write_bytes(source.read_bytes()+b' ')
                    with self.assertRaisesRegex(ValueError, '摘要改变'):
                        api['derive'](moved, arm)
                    self.assertEqual(api['main'](['replay','--archive',str(moved),'--final-hap',str(final)]),1)
                    changed = api['read'](moved/'final-performance.json')['comparisons']
                    self.assertFalse(changed['0047']['cold']['complete'])
                    self.assertTrue(changed['system']['cold']['complete'])


if __name__ == '__main__':
    unittest.main()
