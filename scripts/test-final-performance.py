import contextlib
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


HERE = Path(__file__).parent
api = runpy.run_path(str(HERE/'final-performance.py'))
globals_ = api['acquire'].__globals__
POWER = runpy.run_path(str(HERE/'test-summarize-final-performance.py'))['POWER']


class HostReplay(unittest.TestCase):
    def test_benchmark_guard_and_ready_receipt(self):
        case = 'Speedometer3.1'
        rid = 'a' * 32
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            args = SimpleNamespace(device='fixture', sdk=root, hdc=root/'hdc', source=root, ocr=root/'ocr')
            for edition, browser in [('normal', 'ladybird'), ('gpu', 'ladybird'), ('system', 'system')]:
                arm = root/edition
                result = arm/'capture'/case/'summary.json'
                result.parent.mkdir(parents=True)
                api['write_record'](result, [dict(runId=rid, pair=1, browser=browser, screenRect=[0,0,100,100])])
                with patch.dict(os.environ, clear=True), patch('subprocess.run') as dispatch:
                    self.assertEqual(api['collect'](case, browser, arm, args, None), result)
                command, = dispatch.call_args.args
                prefix, child = command[:command.index('--')], command[command.index('--')+1:]
                self.assertEqual(Path(prefix[1]).name, 'run-input-guard.py')
                self.assertEqual(prefix[2:], ['--device','fixture','--hdc',args.hdc,'--output',arm/'input-guard'])
                self.assertEqual(Path(child[1]).name, 'quiet-browserbench.py')
                self.assertEqual(child[2:7], ['run','--device','fixture','--suite',case])
                self.assertEqual(child[child.index('--browser')+1], browser)
                ready = arm/'capture/pages'/rid/'start-state.json'
                ready.parent.mkdir(parents=True)
                with self.assertRaises(FileNotFoundError):
                    api['benchmark_ready'](arm, case, result)
                for state in (dict(runId=rid, suite=case, ready=False), dict(runId='b'*32, suite=case, ready=True),
                              dict(runId=rid, suite='MotionMark1.2', ready=True)):
                    api['write_record'](ready, state)
                    with self.assertRaisesRegex(ValueError, '就绪'):
                        api['benchmark_ready'](arm, case, result)
                api['write_record'](ready, dict(runId=rid, suite=case, ready=True))
                self.assertEqual(api['benchmark_ready'](arm, case, result), api['digest'](ready))
                observed = dict(refreshHz=60, fontScale=1)
                api['write_record'](arm/'begin.json', dict(case=case, side='final', device='fixture', pair=1, startNs=1,
                                    observed=observed, workloadSha256='b'*64, hapSha256='c'*64, install='install', inputGuardProtocol=22))
                api['write_record'](arm/'end.json', dict(endNs=2, observed=observed, source=str(result.relative_to(arm)),
                                    sourceSha256=api['digest'](result), readySha256=api['digest'](ready)))
                power = result.parent/('1-'+browser)/'conditions.txt'
                power.parent.mkdir()
                power.write_text(POWER)
                self.assertEqual(api['derive'](root, arm)['runId'], rid)
                ready.write_bytes(ready.read_bytes()+b' ')
                with self.assertRaisesRegex(ValueError, '摘要改变'):
                    api['derive'](root, arm)

    def test_real_supervisor_launches_benchmark(self):
        fixture = (HERE/'test-input-guard-runner.py').resolve()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            hdc = root/'hdc'
            hdc.write_text(chr(10).join(['#!'+sys.executable, 'import runpy', f'runpy.run_path({str(fixture)!r}, run_name="fake_hdc")']))
            hdc.chmod(0o700)
            (root/'quiet-browserbench.py').write_text(chr(10).join(['import runpy, sys', f'sys.path.insert(0, {str(HERE.resolve())!r})',
                                                      f'runpy.run_path({str(fixture)!r})["child"]()']))
            args = SimpleNamespace(device='mock', sdk=root, hdc=hdc, source=root, ocr=root/'ocr')
            for mode in ('ok', 'loss'):
                arm = root/mode
                arm.mkdir()
                env = dict(os.environ, TEST_DIR=str(arm), MODE=mode)
                env.pop('OH_LADYBIRD_INPUT_GUARD', None)
                with patch.dict(globals_, MEDIA=root), patch.dict(os.environ, env, clear=True), (arm/'log').open('wb') as log:
                    if mode == 'ok':
                        api['collect']('MotionMark1.2', 'ladybird', arm, args, log)
                    else:
                        with self.assertRaises(subprocess.CalledProcessError):
                            api['collect']('MotionMark1.2', 'ladybird', arm, args, log)
                events = list(map(json.loads, (arm/'input-guard/events.jsonl').read_text().splitlines()))
                self.assertIn('settled' if mode == 'ok' else 'aborted', [event['kind'] for event in events])
                self.assertEqual((arm/'ready').exists(), mode == 'ok')
                self.assertEqual(api['read'](arm/'recovered')['aborted'], mode != 'ok')

    def test_warm_speedometer_dispatch_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            args = SimpleNamespace(device='fixture', sdk=root, hdc=root/'hdc', source=root, ocr=root/'ocr', warm_project=root/'project')
            with patch.dict(os.environ, clear=True), patch('subprocess.run') as dispatch:
                api['collect']('Speedometer3.1', 'system', root, args, None)
            command, = dispatch.call_args.args
            self.assertEqual(Path(command[1]).name, 'run-input-guard.py')
            self.assertEqual(command[command.index('--warm-project')+1], str(args.warm_project))
            self.assertEqual(command[command.index('--volume-backend')+1], 'service')
            record = dict(warmProject=True, finished=False, reader_pending=False, volume_restored=False,
                          forward=None, active=api['stats']['SYSTEM'])
            session = api['quiet']['Session'](root, record)
            (root/'volume').mkdir()
            (root/'volume/volume-session.json').touch()
            with patch.object(session, 'hdc', side_effect=AssertionError('unexpected device command')), patch.object(session, 'model'), patch.object(session, 'volume') as volume:
                volume.side_effect = RuntimeError('fixture mute check failure')
                with self.assertRaises(RuntimeError):
                    session.after(record['active'], root)
                volume.side_effect = None
                session.restore()
                volume.assert_called_with('restore')
                self.assertTrue(api['read'](root/'recovery.json')['finished'])

    def test_outer_guard_and_abort(self):
        args = SimpleNamespace(device='fixture', hdc='fixture-hdc')
        calls = []
        def checkpoint(action, device):
            calls.append((action, device))
        def dispatch(command, **kwargs):
            calls.append((Path(command[1]).name, command[3]))
            self.assertTrue(kwargs['check'])
        with patch.dict(os.environ, OH_LADYBIRD_INPUT_GUARD='fixture-socket'), patch.dict(api['input_guard'], request=checkpoint), patch('subprocess.run', dispatch):
            api['collect']('cold', 'ladybird', Path('arm'), args, None)
            self.assertEqual(calls, [('checkpoint','fixture'), ('cold-start.py','fixture'), ('checkpoint','fixture')])
            with patch.dict(api['input_guard'], request=unittest.mock.Mock(side_effect=InterruptedError)), patch('subprocess.run') as child:
                with self.assertRaises(InterruptedError):
                    api['collect']('cold', 'ladybird', Path('arm'), args, None)
                child.assert_not_called()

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
                    raw = 'Get parameter "persist.sys.font_scale_for_user0" fail! errNum is:1002!'
                elif 'AbilityManagerService' in query:
                    raw = '{"0#ohos.system.fontSizeScale": "1.150000"}'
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
