#!/usr/bin/env python3
"""Drive one emulator through the files/clipboard acceptance flow.

The driver is device-shape aware: tablets paste through the long-press
context menu, 2in1 devices additionally exercise Ctrl+V. Every step writes
evidence (screenshots, layouts, page reports, file digests) into the output
directory so the final report can cite exact artifacts.

Usage:
  python3 scripts/fc1203/acceptance.py --device 127.0.0.1:5557 \
      --hap build/manual-1201/out/qtfix-gpu.hap \
      --output-dir build/files-clipboard-1203/tablet --phase prepare
"""

import argparse
import hashlib
import json
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import Device, DeviceError, BUNDLE, wait_for_process, wait_foreground, foreground_scenes
from fixture_server import FixtureServer

HDC_BIN = '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'


class HilogStream:
    """Continuously capture the device log so crash-time context survives the
    small on-device ring buffer."""

    def __init__(self, target, path):
        self.path = Path(path)
        self.process = subprocess.Popen(
            [HDC_BIN, '-t', target, 'shell', 'hilog'],
            stdout=open(self.path, 'wb'), stderr=subprocess.DEVNULL)

    def stop(self):
        try:
            self.process.terminate()
            self.process.wait(timeout=5)
        except (OSError, subprocess.SubprocessError):
            try:
                self.process.kill()
            except OSError:
                pass

KEY_CTRL_LEFT = 2072
KEY_V = 2038
KEY_C = 2019
KEY_A = 2017
KEY_ENTER = 2054
KEY_L = 2028

OCR = Path(__file__).resolve().parents[2] / 'build/read-device-screenshot'


def ocr_regions(image_path):
    output = subprocess.check_output([str(OCR), str(image_path)], timeout=30)
    return json.loads(output)['regions']


def ocr_find(image_path, needle):
    normalize = lambda value: ''.join(str(value).lower().split())
    target = normalize(needle)
    return [region for region in ocr_regions(image_path)
            if normalize(region['text']) == target or target in normalize(region['text'])]


def ocr_center(region):
    x1, y1, x2, y2 = region['bounds']
    return (x1 + x2) // 2, (y1 + y2) // 2


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Evidence:
    def __init__(self, directory):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.steps = []

    def record(self, name, **fields):
        entry = {'name': name, 'at': time.strftime('%H:%M:%S'), **fields}
        self.steps.append(entry)
        (self.dir / 'steps.json').write_text(json.dumps(self.steps, ensure_ascii=False, indent=1) + '\n')
        return entry

    def shot(self, device, name):
        path = self.dir / f'{name}.png'
        try:
            device.screenshot(path)
            return path.name
        except DeviceError as error:
            return f'error: {error}'

    def layout(self, device, name):
        path = self.dir / f'{name}.layout.json'
        try:
            return device.dump_layout(path), path.name
        except DeviceError:
            return None, None


def visible_texts(rows):
    return sorted({row['text'] for row in rows if row['text']})


def affine_from_pairs(pairs):
    """Solve screen = css * scale + offset from (css_point, screen_point) pairs."""
    if len(pairs) < 2:
        return None
    (cx1, cy1), (sx1, sy1) = pairs[0]
    (cx2, cy2), (sx2, sy2) = pairs[1]
    if cx2 == cx1 or cy2 == cy1:
        return None
    scale_x = (sx2 - sx1) / (cx2 - cx1)
    scale_y = (sy2 - sy1) / (cy2 - cy1)
    return {
        'scaleX': scale_x,
        'scaleY': scale_y,
        'offsetX': sx1 - cx1 * scale_x,
        'offsetY': sy1 - cy1 * scale_y,
    }


def find_row(rows, needle):
    matches = [row for row in rows if needle in (row['text'] or '')]
    return matches


def row_center(row):
    bounds = row['bounds']
    # "[x1,y1][x2,y2]"
    import re
    match = re.match(r'\[(\d+),(\d+)\]\[(\d+),(\d+)\]', bounds or '')
    if not match:
        return None
    x1, y1, x2, y2 = map(int, match.groups())
    return (x1 + x2) // 2, (y1 + y2) // 2


def run_full(device, fixture, evidence, report, check, args):
    """Complete acceptance flow. The device is already showing the fixture page."""
    out = evidence.dir

    def values():
        return fixture.reports().get('values', {})

    def cmd(code, wait=2.0):
        fixture.state.push_command(code)
        time.sleep(wait)

    def shot(name):
        return evidence.shot(device, name)

    def click_text(needles, shot_name, timeout=12, optional=False):
        """OCR-locate a label and click it. needles may be alternatives."""
        if isinstance(needles, str):
            needles = [needles]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            path = out / f'ocr-scan-{shot_name}.png'
            try:
                device.screenshot(path)
                for needle in needles:
                    matches = ocr_find(path, needle)
                    if matches:
                        x, y = ocr_center(matches[0])
                        device.click(x, y)
                        evidence.record(f'click-{shot_name}', needle=needle, x=x, y=y)
                        return True
            except (DeviceError, subprocess.SubprocessError, ValueError, KeyError) as error:
                evidence.record(f'ocr-error-{shot_name}', error=str(error)[:160])
            time.sleep(1.2)
        if not optional:
            evidence.record(f'click-missing-{shot_name}', needles=needles)
        return False

    def dismiss_restore_prompt():
        shot('00-restore-check')
        click_text(['Not now', '不恢复', '取消'], 'restore-dismiss', timeout=6, optional=True)
        time.sleep(1)

    def grant_startup_permission():
        """Patch 0072 asks once at startup for READ_WRITE_DOWNLOAD_DIRECTORY. The
        system dialog is native UI, so dumpLayout can see it even when OCR
        cannot reach page content; prefer layout rows, fall back to OCR."""
        deadline = time.monotonic() + 8
        granted = 'absent'
        while time.monotonic() < deadline:
            try:
                rows = device.layout_rows()
            except DeviceError:
                rows = []
            texts = visible_texts(rows)
            dialog_visible = any('下载' in t or 'Download' in t or 'download' in t for t in texts) and \
                any(t in ('允许', 'Allow') for t in texts)
            if dialog_visible:
                for row in rows:
                    if row['text'] in ('允许', 'Allow'):
                        center = row_center(row)
                        if center:
                            device.click(*center)
                            evidence.record('download-permission-granted', via='layout', at=center)
                            granted = 'layout'
                            break
                if granted != 'absent':
                    time.sleep(1.5)
                    return granted
            if click_text(['允许', 'Allow'], 'startup-permission', timeout=2, optional=True):
                evidence.record('download-permission-granted', via='ocr')
                time.sleep(1.5)
                return 'ocr'
            time.sleep(1)
        evidence.record('download-permission-dialog', state='not seen')
        return granted

    def hilog_slice(name):
        try:
            text = device.shell_text('hilog -x 2>/dev/null | tail -400', timeout=30)
        except DeviceError:
            text = ''
        path = out / f'hilog-{name}.txt'
        path.write_text(text)
        return text

    def return_to_browser():
        """Bring the browser back to the foreground. The Back key is NOT a
        cross-application return on this system: inside the file manager it is
        captured as in-app directory navigation, so the only reliable route is
        re-starting the ability, which reuses the warm instance (verified: the
        second aa start of a running Ladybird comes to front immediately)."""
        try:
            device.start_browser()
        except DeviceError as error:
            evidence.record('return-to-browser-error', error=str(error)[:160])
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            scenes = foreground_scenes(device)
            if any(BUNDLE in scene for scene in scenes):
                evidence.record('return-to-browser', scenes=scenes)
                time.sleep(1.5)
                return True
            time.sleep(0.8)
        evidence.record('return-to-browser-failed', scenes=foreground_scenes(device))
        return False

    # ---------- Phase 0: settle ----------
    dismiss_restore_prompt()
    evidence.record('startup-permission', granted=grant_startup_permission())

    # The authoritative fact for the download permission is the grant state
    # reported by the bundle manager (0 == granted), independent of whether
    # the harness managed to observe the dialog itself.
    try:
        dump = device.shell('bm', 'dump', '-n', BUNDLE)
        bundle = json.loads(dump[dump.index('{'):])
        reqs = bundle.get('reqPermissions') or []
        states = bundle.get('reqPermissionStates') or []
        perm_index = reqs.index('ohos.permission.READ_WRITE_DOWNLOAD_DIRECTORY') \
            if 'ohos.permission.READ_WRITE_DOWNLOAD_DIRECTORY' in reqs else -1
        download_granted = perm_index >= 0 and perm_index < len(states) and states[perm_index] == 0
        check('downloadPermissionGranted', download_granted,
              {'index': perm_index, 'states': states, 'reqPermissions': reqs})
    except (DeviceError, ValueError) as error:
        check('downloadPermissionGranted', False, str(error)[:160])

    # ---------- Phase A: clipboard ----------
    # JavaScript .focus() on web content is unreliable in this shell: the
    # chrome keeps keyboard focus unless a real pointer event lands inside the
    # input. TAB navigation is swallowed by the chrome as well, so the only
    # dependable focusing mechanism is a calibrated click. CSS coordinates are
    # mapped onto screen pixels with an affine transform fitted from two OCR
    # anchors (h1 and the finish button) against their DOM rects.
    def measure_rects():
        cmd('var b=function(e){var r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};'
            'window.scrollTo(0,0);JSON.stringify({h1:b(document.querySelector("h1")),'
            'm:b(document.getElementById("marker")),d:b(document.getElementById("destination")),'
            'fin:b(document.getElementById("finish")),dpr:window.devicePixelRatio})', wait=2.5)
        raw = values().get('cmdResult', '')
        try:
            return json.loads(raw)
        except ValueError:
            evidence.record('measure-rects-failed', raw=raw[:200])
            return None

    def fit_affine(rects, shot_path):
        if not rects:
            return None
        h1s = [r for r in ocr_find(shot_path, '文件与剪贴板验收') if r['bounds'][1] > 200]
        fins = ocr_find(shot_path, '提交本轮结果')
        if not h1s or not fins:
            evidence.record('affine-anchors-missing', h1=len(h1s), fin=len(fins))
            return None
        pairs = []
        for key, ocr_region in (('h1', h1s[0]), ('fin', fins[0])):
            rect = rects[key]
            css_center = (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)
            pairs.append((css_center, ocr_center(ocr_region)))
        affine = affine_from_pairs(pairs)
        evidence.record('affine', **{k: round(v, 3) for k, v in affine.items()} if affine else {'ok': False})
        return affine

    def element_screen_center(rects, affine, key):
        rect = rects[key]
        x = (rect[0] + rect[2] / 2) * affine['scaleX'] + affine['offsetX']
        y = (rect[1] + rect[3] / 2) * affine['scaleY'] + affine['offsetY']
        return int(x), int(y)

    def focus_input(element_key, element_id, label):
        for attempt in range(3):
            rects = measure_rects()
            path = out / f'affine-scan-{label}.png'
            device.screenshot(path)
            affine = fit_affine(rects, path)
            if affine:
                x, y = element_screen_center(rects, affine, element_key)
                device.click(x, y)
                time.sleep(1.8)
                if values().get('activeNow') == element_id or values().get('focusIn') == element_id:
                    evidence.record(f'focus-{label}', x=x, y=y, attempt=attempt, ok=True)
                    return True
                evidence.record(f'focus-retry-{label}', x=x, y=y, attempt=attempt,
                                activeNow=values().get('activeNow'))
            else:
                break
        # Degraded-rendering fallback: OCR calibration is impossible when the
        # content surface never attaches, but the page still executes and key
        # events still reach whichever element holds DOM focus.
        cmd(f'var e=document.getElementById("{element_id}"); e.focus(); '
            + ('e.select(); ' if element_id == 'marker' else '') + '"jsfocus"', wait=1.5)
        ok = values().get('activeNow') == element_id
        evidence.record(f'focus-{label}', method='js-fallback', ok=ok)
        return 'js-fallback'

    copy_focus_ok = focus_input('m', 'marker', 'copy-source')
    device.key_event(KEY_CTRL_LEFT, KEY_A)
    time.sleep(0.6)
    device.key_event(KEY_CTRL_LEFT, KEY_C)
    time.sleep(1.5)
    copied = values()
    evidence.record('copy-ctrl-c', values=copied, focusOk=copy_focus_ok)

    paste_focus_ok = focus_input('d', 'destination', 'paste-target')
    cmd('document.getElementById("destination").value=""; "clear"', wait=1.2)
    device.key_event(KEY_CTRL_LEFT, KEY_V)
    # Paste events can take tens of seconds to surface through the page's
    # report pipeline on a busy emulator (observed: injection at 17:05:51,
    # fixture POST lands 17:06:18), so poll generously instead of sampling
    # once.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        current = values()
        if current.get('pasteInput') or current.get('pasteEvent'):
            break
        time.sleep(0.8)
    shot('a1-after-ctrl-v')
    paste_state = dict(values())
    evidence.record('paste-ctrl-v', values=paste_state, focusOk=paste_focus_ok)
    layout, layout_name = evidence.layout(device, 'a1-after-ctrl-v')

    # Permission dialog may have appeared: try to allow it, then retry paste once.
    layout_texts = visible_texts(device.layout_rows(layout)) if layout else []
    permission_hint = any('粘贴' in t or 'paste' in t.lower() or '剪贴板' in t for t in layout_texts)
    allow_clicked = click_text(['允许', 'Allow', '始终允许'], 'permission-allow', timeout=4, optional=True)
    if allow_clicked:
        time.sleep(1.5)
        focus_input('d', 'destination', 'paste-retry')
        device.key_event(KEY_CTRL_LEFT, KEY_V)
        time.sleep(2.5)
        shot('a2-after-allow-paste')
        paste_state = dict(values())
        evidence.record('paste-after-allow', values=paste_state)

    paste_input = paste_state.get('pasteInput')
    paste_event = paste_state.get('pasteEvent')
    check('pasteInputMatches', paste_input == 'match',
          {'pasteInput': paste_input, 'pasteEvent': paste_event, 'permissionHint': permission_hint})

    # clipboard API read (diagnostic only)
    cmd('document.getElementById("readApi").click(); "read"')
    time.sleep(2.5)
    read_state = values()
    evidence.record('clipboard-read-api', readApi=read_state.get('readApi'))

    log_text = hilog_slice('clipboard')
    perm_errors = [line for line in log_text.splitlines() if 'pasteboard' in line.lower() and ('error' in line.lower() or '201' in line)]
    evidence.record('pasteboard-errors', lines=perm_errors[-8:])
    # Patch 0014 replaces the observer's unconditional GetData (error 201 on
    # every foreign copy without the ACL) with HasData/change-count probes, so
    # a healthy build must not spam pasteboard errors.
    check('noPasteboardErrorSpam', len(perm_errors) == 0, {'lines': len(perm_errors), 'sample': perm_errors[-3:]})

    # Cross-application paste (A2) cannot be automated: no shell channel can
    # write the system pasteboard, and READ_PASTEBOARD needs an AGC ACL the
    # debug signing profile does not carry. It stays a manual verification
    # item; the readApi diagnostic above is recorded for reference.
    evidence.record('cross-app-paste-manual-item',
                    note='A2 requires manual verification or ACL-signed build; see report template',
                    readApiDiagnostic=read_state.get('readApi'))

    # ---------- Phase B: downloads ----------
    token = fixture.state.token
    filename = fixture.state.filename
    marker = fixture.state.marker
    payload_sha = hashlib.sha256(fixture.state.payload).hexdigest()

    cmd(f'document.getElementById("download").click(); "dl"')
    time.sleep(6)
    shot('b1-after-download-click')

    # The download-confirmation dialog is a native QMessageBox ("<name> saved
    # to: <path>", OK / Open folder). It is the primary in-app evidence of
    # where the file landed, and its "Open folder" button is the direct test
    # of the user's original "打开下载目录" complaint.
    try:
        dl_rows = device.layout_rows()
    except DeviceError:
        dl_rows = []
    dl_texts = visible_texts(dl_rows)
    saved_rows = [t for t in dl_texts if 'saved to' in t or '已保存' in t or filename in t]
    evidence.record('download-confirmation-dialog', texts=dl_texts[:40], savedRows=saved_rows)

    open_folder_row = next((row for row in dl_rows
                            if row['text'] in ('Open folder', '打开文件夹', '打开目录')), None)
    if open_folder_row and saved_rows:
        center = row_center(open_folder_row)
        if center:
            device.click(*center)
            evidence.record('open-folder-clicked', at=center, via='confirmation-dialog')
            time.sleep(4)
            shot('b2-after-open-folder')
            fm_scenes = foreground_scenes(device)
            fm_visible = any('filemanager' in scene for scene in fm_scenes)
            fm_layout, _ = evidence.layout(device, 'b2-after-open-folder')
            fm_rows = device.layout_rows(fm_layout) if fm_layout else []
            fm_texts = visible_texts(fm_rows)
            error_dialog = any('No options' in t or '没有可打开' in t or 'AppGallery' in t for t in fm_texts)
            in_downloads = any(t in ('Download', '下载') for t in fm_texts)
            check('openFolderFromConfirmationDialog', fm_visible and not error_dialog,
                  {'fileManagerScene': fm_visible, 'scenes': fm_scenes,
                   'errorDialog': error_dialog, 'inDownloadRoot': in_downloads,
                   'texts': fm_texts[:30]})
            return_to_browser()
            # Dismiss the confirmation dialog so later phases see a clean page.
            ok_row = next((row for row in device.layout_rows() if row['text'] in ('OK', '确定', '好')), None)
            if ok_row:
                center = row_center(ok_row)
                if center:
                    device.click(*center)
                    time.sleep(1)
    else:
        evidence.record('open-folder-clicked', skipped=True,
                        reason='confirmation dialog not detected', texts=dl_texts[:30])

    candidates = {
        'public': f'/storage/media/100/local/files/Docs/Download/moe.kiwi.ladybird/{filename}',
        'publicRoot': f'/storage/media/100/local/files/Docs/Download/{filename}',
        'private': f'/data/storage/el2/base/files/Downloads/{filename}',
    }
    found = {}
    for where, remote in candidates.items():
        # The shell user cannot stat the app's private sandbox (Permission
        # denied even when the file exists), so existence is decided purely by
        # whether `hdc file recv` succeeds. Private files need the bundle view
        # (-b); public user files are pulled through the shared storage path.
        local = out / f'download-{where}.txt'
        try:
            if where == 'private':
                device.recv(remote, local, bundle=BUNDLE)
            else:
                device.recv(remote, local)
            found[where] = 'present'
            found[where + 'Sha256'] = sha256(local)
            found[where + 'Match'] = found[where + 'Sha256'] == payload_sha
        except DeviceError as error:
            found[where] = 'missing'
            found[where + 'RecvError'] = str(error)[:200]
    public_listing = device.shell_text(
        'ls -la /storage/media/100/local/files/Docs/Download/ 2>&1; '
        'ls -la /storage/media/100/local/files/Docs/Download/moe.kiwi.ladybird/ 2>&1').strip()
    # The picker-based cache file protocol was abandoned with patch 0013: the
    # final design writes straight into the public Download root after the
    # startup permission grant, so there is nothing to probe here beyond the
    # permission state already asserted above.
    cache_probe = 'not applicable (direct-write design)'
    evidence.record('download-probe', found=found, publicListing=public_listing,
                    cacheFile=cache_probe, expectedSha=payload_sha)
    public_match = found.get('publicMatch') is True or found.get('publicRootMatch') is True
    check('downloadInPublicDirectory', public_match, found)
    private_only = found.get('privateMatch') is True and not public_match
    evidence.record('download-private-only', privateOnly=private_only)

    # ---------- Phase C: about:downloads + open/show-in-folder ----------
    # Cold-starting onto an about: URL is unreliable: on the baseline build the
    # Download history is session-scoped by upstream design (completed
    # downloads are dropped from the store), so the downloads page must be
    # reached inside the SAME browser session that performed the download.
    # Cold-starting onto an about: URL is additionally broken in this build
    # (the main process exits with code 2), leaving omnibox navigation as the
    # only reliable route.
    # In-page JavaScript navigation is the one reliable route: cold-starting
    # onto about: URLs exits with code 2 by shim design, and omnibox keyboard
    # automation proved flaky on tablets. location.href = "about:downloads"
    # works in this engine (verified interactively) and keeps the session, so
    # the download entries stay visible. The fixture command channel dies with
    # the navigation, so everything below is input/OCR only.
    cmd('window.location.href = "about:downloads"; "nav"', wait=1.0)
    time.sleep(7)
    evidence.record('about-cold-start-process-alive', alive='untested-in-session-flow',
                    note='phase C navigates in-page by design; cold-start about: exits with code 2 by shim whitelist (return 2 for non-http URLs)')
    # about:downloads is rendered web content: invisible to dumpLayout, so the
    # "Show in folder" row must be located through OCR + screenshot evidence.
    shot('c1-about-downloads')
    layout, _ = evidence.layout(device, 'c1-about-downloads')
    rows = device.layout_rows(layout) if layout else []
    evidence.record('about-downloads-texts', texts=visible_texts(rows)[:40])

    # Exhaustive OCR inventory of the downloads page: the exact row labels are
    # implementation detail of the web UI, so capture everything for the report
    # and probe a broad set of candidates.
    try:
        ocr_all = [region['text'] for region in ocr_regions(out / 'c1-about-downloads.png')]
    except (subprocess.SubprocessError, ValueError, KeyError, OSError):
        ocr_all = []
    evidence.record('about-downloads-ocr', texts=ocr_all[:60])
    entry_visible = any(filename in text for text in ocr_all)
    evidence.record('download-entry-visible-in-page', visible=entry_visible, filename=filename)

    # The downloads popover auto-opens when the download completes and stays
    # overlaid exactly on top of the page's action buttons (Show in folder /
    # Open sit right underneath it). Dismiss it by clicking an empty area of
    # the page before probing the buttons; without this step the injected
    # clicks land on popover rows and the run degrades (observed in fix12:
    # the popover even swallowed the first Show-in-folder click).
    if any('Show all downloads' in text or 'Clear finished' in text for text in ocr_all):
        device.click(960, 600)
        time.sleep(1.2)
        shot('c1b-popover-dismissed')
        try:
            ocr_all = [region['text'] for region in ocr_regions(out / 'c1b-popover-dismissed.png')]
        except (subprocess.SubprocessError, ValueError, KeyError, OSError):
            ocr_all = []
        evidence.record('popover-dismissed', ocr=ocr_all[:40])

    show_needles = ['Show in folder', '在文件夹中显示', '在文件夹显示', 'Open folder',
                    '打开文件夹', '在文件夹中打开', '文件夹', 'folder']
    # uitest clicks occasionally miss web-content buttons, so treat the file
    # manager actually appearing as the success signal and retry the click a
    # few times before giving up.
    opened = False
    fm_scenes = []
    fm_scene_visible = False
    for attempt in range(3):
        opened = click_text(show_needles, 'show-in-folder', timeout=6, optional=True)
        if not opened:
            break
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            fm_scenes = foreground_scenes(device)
            fm_scene_visible = any('filemanager' in scene for scene in fm_scenes)
            if fm_scene_visible:
                break
            time.sleep(0.8)
        if fm_scene_visible:
            evidence.record('show-in-folder-filemanager-appeared', attempt=attempt)
            break
        evidence.record('show-in-folder-retry', attempt=attempt, scenes=fm_scenes)
    evidence.record('show-in-folder-clicked', clicked=opened)
    time.sleep(2)
    shot('c2-after-show-in-folder')
    fm_scenes = foreground_scenes(device)
    fm_scene_visible = any('filemanager' in scene for scene in fm_scenes)
    evidence.record('after-show-in-folder-scenes', scenes=fm_scenes, fileManagerScene=fm_scene_visible)
    layout, _ = evidence.layout(device, 'c2-after-show-in-folder')
    rows = device.layout_rows(layout) if layout else []
    texts = visible_texts(rows)
    fm_visible = fm_scene_visible or any(t in ('Browse', '浏览', 'Download', '下载') for t in texts)
    error_dialog = any('No options' in t or '没有可打开' in t or 'Go to AppGallery' in t for t in texts)
    check('showInFolderOpensFileManager', fm_visible and not error_dialog,
          {'fileManagerVisible': fm_visible, 'errorDialog': error_dialog, 'texts': texts[:30]})
    if fm_visible:
        bundle_visible = any('moe.kiwi.ladybird' in t or filename in t for t in texts)
        evidence.record('download-file-visible-in-manager', visible=bundle_visible, texts=texts[:30])
        check('downloadFileVisibleInFiles', bundle_visible, texts[:30])
        return_to_browser()

    # ---------- Phase D: "Open" button on about:downloads ----------
    # The user also complained that downloaded files cannot be opened from the
    # downloads UI. The "Open" action routes through QDesktopServices::openUrl
    # with a viewData want carrying the canonical docs URI, so success means a
    # scene other than the browser comes to the foreground OR the system
    # presents its own chooser/preview; a hard failure means the "No options
    # to open with" error dialog.
    if opened:
        open_clicked = click_text(['Open'], 'open-download', timeout=6, optional=True)
        evidence.record('open-download-clicked', clicked=open_clicked)
        if open_clicked:
            time.sleep(4)
            shot('d1-after-open-download')
            open_scenes = foreground_scenes(device)
            evidence.record('after-open-download-scenes', scenes=open_scenes)
            layout, _ = evidence.layout(device, 'd1-after-open-download')
            rows = device.layout_rows(layout) if layout else []
            open_texts = visible_texts(rows)
            error_dialog = any('No options' in t or '没有可打开' in t or 'Go to AppGallery' in t for t in open_texts)
            browser_still_front = any(BUNDLE in scene for scene in open_scenes)
            something_opened = not browser_still_front and not error_dialog
            try:
                ocr_texts = [region['text'] for region in ocr_regions(out / 'd1-after-open-download.png')]
            except (subprocess.SubprocessError, ValueError, KeyError, OSError):
                ocr_texts = []
            # The in-app preview/chooser may also be part of the browser scene;
            # treat visible content of the file (the marker text) or any
            # non-browser foreground scene as the positive signal.
            content_visible = any(marker in text or filename in text for text in ocr_texts)
            check('openDownloadResolvesToHandler', something_opened or content_visible,
                  {'scenes': open_scenes, 'errorDialog': error_dialog,
                   'browserStillFront': browser_still_front, 'contentVisible': content_visible,
                   'ocr': ocr_texts[:30], 'texts': open_texts[:30]})
            if not browser_still_front:
                return_to_browser()

    evidence.record('done', values=values())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', required=True)
    parser.add_argument('--hap', type=Path, help='HAP to install before validating')
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--phase', choices=('prepare', 'probe', 'full'), default='probe',
                        help='prepare: install only; probe: baseline behavior; full: complete acceptance')
    parser.add_argument('--skip-install', action='store_true')
    parser.add_argument('--expect-pasteboard-declared', action='store_true',
                        help='set when validating an ACL-signed build that declares READ_PASTEBOARD')
    parser.add_argument('--timeout', type=int, default=420)
    args = parser.parse_args()

    evidence = Evidence(args.output_dir)
    device = Device(args.device)
    fixture = FixtureServer(args.output_dir / 'fixture').start()
    hilog = HilogStream(args.device, args.output_dir / 'hilog-stream.txt')
    report = {
        'device': args.device,
        'hap': str(args.hap) if args.hap else None,
        'startedAt': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'checks': [],
    }

    def check(name, passed, detail=None):
        report['checks'].append({'name': name, 'status': 'PASS' if passed else 'FAIL', 'detail': detail})
        print(('PASS ' if passed else 'FAIL ') + name + ((' :: ' + json.dumps(detail, ensure_ascii=False)[:240]) if detail else ''), flush=True)

    try:
        report['deviceType'] = device.device_type()
        report['model'] = device.model()

        if args.hap and not args.skip_install:
            digest = sha256(args.hap)
            evidence.record('install', hap=str(args.hap), sha256=digest)
            output = device.install(args.hap)
            evidence.record('installResult', output=output.strip()[-300:])
            report['hapSha256'] = digest

        try:
            dump = device.shell('bm', 'dump', '-n', BUNDLE)
            bundle = json.loads(dump[dump.index('{'):])
            report['reqPermissions'] = bundle.get('reqPermissions')
            report['reqPermissionStates'] = bundle.get('reqPermissionStates')
            report['versionCode'] = bundle.get('versionCode')
        except (DeviceError, ValueError) as error:
            check('bundleInstalled', False, str(error)[:200])
            raise SystemExit(1)

        declared = set(report.get('reqPermissions') or [])
        # READ_PASTEBOARD is a restricted permission that needs an AGC ACL the
        # debug signing profile does not carry, so the acceptance HAP is built
        # without the declaration on purpose. PASS simply records which of the
        # two valid configurations this build has; the consequences for
        # cross-app paste are covered by the manual A2 item.
        pasteboard_declared = 'ohos.permission.READ_PASTEBOARD' in declared
        check('pasteboardPermissionAsExpected', pasteboard_declared == args.expect_pasteboard_declared,
              {'readPasteboardDeclared': pasteboard_declared,
               'expected': args.expect_pasteboard_declared,
               'note': 'debug builds omit the ACL-restricted permission by design',
               'reqPermissions': sorted(declared)})

        if args.phase == 'prepare':
            print('prepare done')
            return 0

        device.force_stop()
        port = fixture.port
        device.rport_remove(port)
        device.rport(port)
        try:
            device.start_browser(fixture.url)
            wait_for_process(device, timeout=60)
            scenes = wait_foreground(device, BUNDLE, timeout=40)
            evidence.record('initial-foreground', scenes=scenes,
                            browserVisible=any(BUNDLE in scene for scene in scenes))
            time.sleep(6)
            shot = evidence.shot(device, '01-fixture-loaded')
            evidence.record('fixtureLoaded', url=fixture.url, screenshot=shot)

            # The page only posts on interaction; nudge it through the command
            # channel and treat any recorded value as proof of life.
            fixture.state.push_command('"alive"')
            deadline = time.monotonic() + 30
            page_alive = False
            while time.monotonic() < deadline:
                if fixture.reports().get('values'):
                    page_alive = True
                    break
                time.sleep(0.5)
            evidence.record('pageAlive', alive=page_alive, values=fixture.reports().get('values'))

            layout, layout_name = evidence.layout(device, '01-fixture')
            rows = device.layout_rows(layout) if layout else []
            evidence.record('fixtureRows', texts=visible_texts(rows)[:60], rowCount=len(rows))

            if args.phase == 'probe':
                report['probeRows'] = len(rows)
                report['probeTexts'] = visible_texts(rows)[:80]
            elif args.phase == 'full':
                run_full(device, fixture, evidence, report, check, args)
        finally:
            device.rport_remove(port)
    finally:
        fixture.stop()
        hilog.stop()
        report['finishedAt'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        passed = bool(report['checks']) and all(item['status'] == 'PASS' for item in report['checks'])
        report['passed'] = passed
        (args.output_dir / 'acceptance.json').write_text(
            json.dumps(report, ensure_ascii=False, indent=1) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
