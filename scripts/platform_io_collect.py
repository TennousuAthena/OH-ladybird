import hashlib
import json
import re
import shlex
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath


def collect(server, hdc, raw_hdc, ocr, picker_directory, report, timeout):
    if not ocr.is_file():
        raise ValueError('缺少主机 OCR 程序 ' + str(ocr))
    token = server.prefix.strip('/')
    folder = PurePosixPath(picker_directory) / ('LB-' + token[:8])
    if not folder.is_absolute() or '..' in folder.parts:
        raise ValueError('文件选择器目录必须是绝对路径')
    seed = folder / server.filename
    digest = hashlib.sha256(server.payload).hexdigest()
    actions = report['actions'] = []
    deadline = time.monotonic() + timeout

    def shell(*words):
        return hdc('shell', shlex.join(list(map(str, words)))).strip()

    def focused():
        dump = shell('hidumper', '-s', 'WindowManagerService', '-a', '-a')
        match = re.search(r'^Focus window: (\d+)', dump, re.M)
        if match:
            for line in dump.splitlines():
                window = re.match(r'^(\S+)\s+\d+\s+\d+\s+' + match[1] + r'\s+.*?\[\s*(-?\d+)\s+(-?\d+)\s+(\d+)\s+(\d+)\s*\]', line)
                if window:
                    return window[1].lower(), tuple(map(int, window.groups()[1:]))
        return '', (0, 0, 0, 0)

    def click(labels, context, guards=(), optional=False):
        until = min(deadline, time.monotonic() + (3 if optional else 20))
        while time.monotonic() < until and not server.finished.is_set():
            owner, rect = focused()
            browser = owner.startswith('ladybird')
            picker = any(name in owner for name in ('filepicker', 'filemanager', 'filedialog', 'documentpicker', 'docpicker'))
            if not ((context == 'page' and browser) or (context == 'picker' and picker)
                    or (context == 'deny' and (browser or 'permission' in owner or 'grant' in owner))):
                time.sleep(.25)
                continue
            shell('snapshot_display', '-f', screenshot)
            hdc('file', 'recv', screenshot, str(local_image))
            regions = json.loads(subprocess.check_output([ocr, local_image], timeout=10))['regions']
            left, top, width, height = rect
            inside = [item for item in regions if left <= item['bounds'][0] < item['bounds'][2] <= left + width
                      and top <= item['bounds'][1] < item['bounds'][3] <= top + height]
            normalize = lambda value: ''.join(value.lower().split())
            texts = [normalize(item['text']) for item in inside]
            if guards and not any(normalize(word) in text for word in guards for text in texts):
                time.sleep(.25)
                continue
            for label in labels:
                matches = [item for item in inside if normalize(item['text']) == normalize(label)]
                if len(matches) == 1 and focused() == (owner, rect):
                    x1, y1, x2, y2 = matches[0]['bounds']
                    shell('uitest', 'uiInput', 'click', (x1+x2)//2, (y1+y2)//2)
                    actions.append(dict(context=context, label=label))
                    return True
            time.sleep(.25)
        if not optional:
            raise RuntimeError('未找到可唯一定位的控件 ' + '/'.join(labels))
        return False

    def page(label):
        click([label], 'page', ['File acceptance ' + token[:6]])

    screenshot = '/data/local/tmp/ohlb-io-' + token + '.jpeg'
    with tempfile.TemporaryDirectory() as temporary:
        local = Path(temporary) / server.filename
        local.write_bytes(server.payload)
        local_image = Path(temporary) / 'view.jpeg'
        mkdir = 'mkdir ' + shlex.quote(str(folder)) + '; rc=$?; echo LB_MKDIR_RC=$rc; exit "$rc"'
        reply = raw_hdc('shell', mkdir)
        marker = re.search(r'^LB_MKDIR_RC=([0-9]+)$', reply.stdout, re.M)
        receipt = report['pickerMkdir'] = dict(command=mkdir, path=str(folder), hdcStatus=reply.returncode,
                                             remoteStatus=int(marker[1]) if marker else None,
                                             stdout=reply.stdout, stderr=reply.stderr)
        if reply.returncode or receipt['remoteStatus'] != 0 or '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError('无法创建本轮专用选择目录，见 pickerMkdir 原始输出 ' + str(folder))
        report['pickerSample'] = str(seed)
        try:
            hdc('file', 'send', str(local), str(seed))
            if shell('sha256sum', seed).split()[:1] != [digest]:
                raise RuntimeError('候选文件摘要不符')
            page('Download first')
            page('Download copy')
            page('Cancel picker')
            click(['取消', 'Cancel'], 'picker')
            page('Select sample')
            if not click([folder.name], 'picker', optional=True):
                click(['下载', 'Downloads', 'Download'], 'picker')
                click([folder.name], 'picker')
            click([server.filename], 'picker')
            click(['打开', '确定', '选择', 'Open', 'Select'], 'picker', optional=True)
            page('Check sensors')
            for labels in (['麦克风', 'microphone', '定位', 'location'], ['相机', 'camera']):
                click(['拒绝', '不允许', 'Deny', "Don't allow", 'Never allow', 'Not now'], 'deny', labels, optional=True)
            page('Check notification')
            click(['Never allow', '阻止', '拒绝', 'Block', 'Deny'], 'deny', ['通知', 'notification'], optional=True)
            page('Submit results')
            if not server.finished.wait(max(0, deadline-time.monotonic())):
                raise TimeoutError('本轮回执超时')
        finally:
            shell('rm', '-f', screenshot)
            if shell('sha256sum', seed).split()[:1] == [digest]:
                shell('rm', str(seed))
            if hdc('shell', 'rmdir ' + shlex.quote(str(folder)) + ' && echo CLEAN').strip() != 'CLEAN':
                raise RuntimeError('专用选择目录未清理 ' + str(folder))
