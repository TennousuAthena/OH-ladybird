"""离线执行采集入口。合成窗口、按键、文件与权限回执，只访问本机回环。"""
import hashlib
import json
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

ENTRY = Path(__file__).with_name('check-platform-io-0049.py')


def replay(root, mismatch=False, mkdir_failure=False):
    stage = 0
    url = token = filename = ''
    seed = None
    cleaned = False
    forwarded = False

    def labels():
        return ['Download first', 'Download copy', 'Cancel picker', 'Cancel', 'Select sample', 'LB-'+token[:8],
                filename, 'Open', 'Check sensors', 'Check notification', 'Never allow', 'Submit results']

    def transport(argv, **kwargs):
        nonlocal stage, url, token, filename, seed, cleaned, forwarded
        assert argv[:3] == ['fixture', '-t', 'offline']
        command = argv[3:]
        output = ''
        if command == ['shell', 'param get const.product.model']:
            output = 'HAD-W32'
        elif command[:3] == ['shell', 'bm', 'dump']:
            output = '{"reqPermissions":[], "versionCode":49}'
        elif command[0] == 'rport':
            forwarded = True
        elif command[:2] == ['fport', 'rm']:
            forwarded = False
        elif command[:2] == ['file', 'send']:
            seed = Path(command[2]).read_bytes()
        elif command[:2] == ['file', 'recv']:
            if '-b' in command:
                Path(command[-1]).write_bytes(b'wrong' if mismatch else seed)
        elif command[0] == 'shell':
            words = shlex.split(command[1])
            if words[:2] == ['aa', 'start']:
                url, = json.loads(words[-1]); token = url.split('/')[-2]; filename = 'ladybird-'+token+'.txt'
                with urlopen(url) as response:
                    assert b'Download first' in response.read()
                with urlopen(url+filename) as response:
                    assert response.read() == ('Ladybird-'+token+'\n').encode()
            elif words[0] == 'mkdir':
                if mkdir_failure:
                    return subprocess.CompletedProcess(argv, 1, 'LB_MKDIR_RC=1\n', 'mkdir: Permission denied\n')
                output = 'LB_MKDIR_RC=0'
            elif words[0] == 'rmdir':
                cleaned = True
                output = 'CLEAN'
            elif words[0] == 'sha256sum':
                output = hashlib.sha256(seed).hexdigest()
            elif words[0] == 'hidumper':
                owner = 'filepicker' if stage in (3,5,6,7) else 'ladybird0'
                output = owner+' 0 22 3 1 [0 0 500 500]\nFocus window: 3'
            elif words[:3] == ['uitest','uiInput','click']:
                assert words[3:] == ['75','75']
                stage += 1
                if stage == len(labels()):
                    body = dict(selected='match',cancel='cancel',location='denied',microphoneState='denied',
                                microphone='NotAllowedError',camera='NotSupportedError',notification='default-denied')
                    origin = url.rsplit('/', 2)[0]
                    with urlopen(Request(url+'result', data=json.dumps(body).encode(), headers={'Origin':origin})) as response:
                        assert response.status == 204
            else:
                assert words[0] in ('snapshot_display','rm'), words
        else:
            assert command == ['fport','ls'], command
        return subprocess.CompletedProcess(argv, 0, output, '')

    def ocr(argv, **kwargs):
        expected = labels()[stage]
        return json.dumps(dict(regions=[dict(text=expected, bounds=[50,50,100,100]),
                              dict(text='File acceptance '+token[:6], bounds=[5,5,40,40]),
                              dict(text='send you notifications', bounds=[110,100,220,130])])).encode()

    output = root / ('mkdir.json' if mkdir_failure else 'bad.json' if mismatch else 'ok.json')
    argv = [str(ENTRY), '--device','offline','--hdc','fixture','--collect','--ocr',str(ENTRY),'--output',str(output)]
    clock = iter(range(100000))
    with patch.object(sys,'argv',argv), patch('subprocess.run',transport), patch('subprocess.check_output',ocr), patch('time.sleep'), patch('time.monotonic',side_effect=lambda: next(clock)*.1):
        try:
            status = runpy.run_path(str(ENTRY))['main']()
        except RuntimeError as error:
            assert mkdir_failure and 'pickerMkdir' in str(error)
            report = json.loads(output.read_text())
            receipt = report['pickerMkdir']
            assert receipt['hdcStatus'] == receipt['remoteStatus'] == 1
            assert receipt['stdout'] == 'LB_MKDIR_RC=1\n' and receipt['stderr'] == 'mkdir: Permission denied\n'
            assert not forwarded and not cleaned and not report['passed'] and not report['actions']
            return
    report = json.loads(output.read_text())
    assert cleaned and not forwarded and report['passed'] == (not mismatch) and status == int(mismatch)
    assert len(report['actions']) == 12 and len(report['downloads']) == 2
    assert len(report['downloadSha256']) == 2
    assert all((digest == report['sha256']) == (not mismatch) for digest in report['downloadSha256'].values())


with tempfile.TemporaryDirectory() as workspace:
    for mismatch in (False, True):
        replay(Path(workspace), mismatch)
    replay(Path(workspace), mkdir_failure=True)
print('自动采集主机回放通过，覆盖正常回执、错误下载内容及清理。')
