import json
import shlex
import subprocess
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

import device
from device import owned_lock


def table(*entries):
    content = [f'RUNNING LOCK DUMP:\n  totalSize={len(entries)} validSize={len(entries)}', 'Summary By Type:']
    if not entries:
        return '\n'.join(content + ['Lock List is Empty. '])
    content.append('Dump Lock List:')
    for index, (kind, name, state) in enumerate(entries, start=1):
        content.append(f'  index={index} time=25 type={kind} name={name} uid=1000 pid=77 state={state}')
    return '\n'.join(content + ['Dump Proxy List:'])


class WindowLockTests(unittest.TestCase):
    def test_web_sentinels(self):
        from run import web_lock_checks
        pages = dict(zip(('ready','playing','returned','paused'),
                         (dict(held=held, releases=count, error='') for held, count in
                          [(False,0),(True,0),(True,1),(False,2)])))
        self.assertTrue(all(web_lock_checks(pages).values()))
        pages['returned']['releases'] = 0
        self.assertFalse(web_lock_checks(pages)['releases'])
        pages['paused']['held'] = True
        self.assertFalse(web_lock_checks(pages)['sentinels'])

    def test_service_holds_exact_screen_lock(self):
        self.assertTrue(owned_lock(table(('SCREEN', 'windowLock_177', 1)), '177'))
        self.assertTrue(owned_lock(table(('SCREEN', 'windowLock_85_644891', 1)), '85'))
        self.assertFalse(owned_lock(table(('SCREEN', 'windowLock_851_644891', 1),
                                          ('SCREEN', 'windowLock_85_text', 1)), '85'))

    def test_empty_or_unrelated(self):
        self.assertFalse(owned_lock(table(), '177'))
        self.assertFalse(owned_lock(table(('SCREEN', 'windowLock_1770', 1), ('BACKGROUND', 'windowLock_177', 1),
                                          ('SCREEN', 'windowLock_177', 0)), '177'))

    def test_incomplete_or_unknown(self):
        dump = table(('SCREEN', 'windowLock_177', 1))
        for bad in ['', dump.replace('index=1', 'index=2'), dump.replace('totalSize=1', 'totalSize=2'),
                    dump.replace('Dump Proxy List:', ''), dump.replace('state=1', 'state=9')]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                owned_lock(bad, '177')


class SimulatedDevice(unittest.TestCase):
    def workflow(self, corrupt):
        stages = []
        commands = []
        state = {'focus': '177', 'active': False}

        def receipt(stage):
            stages.append(stage)
            if stage == 'playing':
                state['active'] = True

        def stop():
            state['active'] = False

        def execute(argv, **kwargs):
            answer = ''
            if argv[0] == 'mock-hdc':
                self.assertEqual(argv[1:3], ['-t', 'isolated-test'])
                command = shlex.split(argv[4]) if argv[3] == 'shell' else argv[3:]
                commands.append(command)
                if command[0] == 'bm':
                    answer = json.dumps({'reqPermissions': [], 'versionCode': 1})
                elif command[0].endswith('/count'):
                    answer = '0'
                elif command[0] == 'pidof':
                    answer = '42'
                elif 'WindowManagerService' in command:
                    answer = 'Focus window: ' + state['focus'] + '\nladybird 0 42 177 1 [ 0 0 800 600 ]\nhome 0 10 8 1'
                elif 'PowerManagerService' in command:
                    if corrupt and state['focus'] == '8':
                        answer = 'truncated'
                    else:
                        answer = table(('SCREEN', 'windowLock_177', int(state['active'])))
                elif command[-2:] == ['keyEvent', '1']:
                    state.update(focus='8', active=False)
                elif command[0] == 'aa' and state['focus'] == '8':
                    state.update(focus='177', active=True)
            return subprocess.CompletedProcess(argv, 0, answer, '')

        with tempfile.TemporaryDirectory() as directory, patch.object(subprocess, 'run', execute):
            temp = Path(directory)
            args = Namespace(hdc='mock-hdc', device='isolated-test', native=temp, output=temp)
            report = {}
            if corrupt:
                with self.assertRaisesRegex(ValueError, '系统锁表'):
                    device.run(args, 'http://127.0.0.1:54321/', 54321, temp, report, receipt, stop)
            else:
                device.run(args, 'http://127.0.0.1:54321/', 54321, temp, report, receipt, stop)
                self.assertTrue(report['acquired']['active'])
                self.assertFalse(report['background']['active'])
                self.assertTrue(report['resumed']['active'])
                self.assertFalse(report['released']['active'])
            self.assertEqual(state, {'focus':'177', 'active':False})
            self.assertIn('paused', stages)
            self.assertIn(['fport', 'rm', 'tcp:54321', 'tcp:54321'], commands)
            self.assertEqual(commands[-1][0], 'rmdir')

    def test_complete(self):
        self.workflow(False)

    def test_cleanup_after_bad_background_dump(self):
        self.workflow(True)


if __name__ == '__main__':
    unittest.main()
