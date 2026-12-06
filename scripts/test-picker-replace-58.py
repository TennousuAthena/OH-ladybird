"""Compile the shipped picker replacement helper and verify real files and failure diagnostics."""
import errno
import hashlib
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / 'patches/ladybird/0058-ohos-picker-replace.patch'
HEADER = 'Libraries/LibWebView/OhosPickerReplace.h'
ORIGINAL = bytes(range(256)) * 32
NEW = bytes(reversed(range(256))) * 128
CASES = ('success', 'shorter', 'backup', 'half', 'restore', 'changed', 'swapped', 'late-close')

BINDING = r'''
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <sys/stat.h>
#include <sys/resource.h>
#include <unistd.h>
static const char* scenario;
static struct stat selected;
static bool injected;
static off_t first_write_failure_offset = -1;
static ssize_t checked_write(int fd, const void* bytes, size_t size, off_t offset)
{
    auto count = pwrite(fd, bytes, size, offset);
    if (count < 0 && errno == EFBIG && first_write_failure_offset < 0)
        first_write_failure_offset = offset;
    if (count < 0 && errno == EFBIG && !injected && strcmp(scenario, "restore") == 0) {
        injected = true;
        struct rlimit limit;
        if (getrlimit(RLIMIT_FSIZE, &limit) < 0) abort();
        limit.rlim_cur = 4096;
        if (setrlimit(RLIMIT_FSIZE, &limit) < 0) abort();
        errno = EFBIG;
    }
    return count;
}
static int checked_close(int fd)
{
    struct stat info {};
    bool late = !injected && strcmp(scenario, "late-close") == 0 && fstat(fd, &info) == 0
        && info.st_ino == selected.st_ino && info.st_dev == selected.st_dev && (fcntl(fd, F_GETFL) & O_ACCMODE) == O_WRONLY;
    int result = close(fd);
    if (late && result == 0) {
        injected = true;
        errno = EIO;
        return -1;
    }
    return result;
}
#define pwrite checked_write
#define close checked_close
#include "OhosPickerReplace.h"
#undef close
#undef pwrite
int main(int argc, char** argv)
{
    if (argc == 2 && strcmp(argv[1], "messages") == 0) {
        int codes[] = { EACCES, EPERM, EBUSY, EWOULDBLOCK, ENOSPC, EDQUOT, EFBIG, EROFS, ESTALE, EEXIST, EIO, -1 };
        for (int code : codes) puts(WebView::picker_error_reason(code));
        return 0;
    }
    if (argc != 5) return 2;
    scenario = argv[1];
    WebView::PickerReplaceGrant grant;
    if (int error = grant.capture(argv[2])) return error;
    selected = grant.selected;
    if (strcmp(scenario, "changed") == 0) {
        int fd = open(argv[2], O_WRONLY | O_APPEND);
        if (fd < 0 || write(fd, "!", 1) != 1 || close(fd) < 0) return 3;
    }
    if (strcmp(scenario, "swapped") == 0) {
        if (rename(argv[2], "moved") < 0) return 3;
        int fd = open(argv[2], O_WRONLY | O_CREAT | O_EXCL, 0600);
        if (fd < 0 || write(fd, "replacement", 11) != 11 || close(fd) < 0) return 3;
    }
    int source = open(argv[3], O_RDONLY);
    if (source < 0) return 4;
    WebView::PickerReplaceResult result;
    WebView::replace_picker_file(grant, source, argv[2], argv[4], result);
    if ((strcmp(scenario, "half") == 0 || strcmp(scenario, "restore") == 0) && first_write_failure_offset != 16384)
        return 5;
    if (strcmp(scenario, "backup") == 0 && first_write_failure_offset != 4096)
        return 6;
    printf("%s\n%d\n%d\n%d\n%s\n", result.stage, result.error, result.restore_error, result.cleanup_error, result.backup);
    return close(source) == 0 ? 0 : 4;
}
'''


def run(case, program, work):
    target = work / '报告.bin'
    staged = work / 'download'
    private = work / 'files'
    private.mkdir(mode=0o700)
    target.write_bytes(ORIGINAL)
    inode = target.stat().st_ino
    data = NEW[:23] if case == 'shorter' else NEW
    staged.write_bytes(data)

    def set_limit():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        if case in ('half', 'restore', 'backup'):
            limit = 4096 if case == 'backup' else len(NEW) // 2
            resource.setrlimit(resource.RLIMIT_FSIZE, (limit, resource.getrlimit(resource.RLIMIT_FSIZE)[1]))

    run = subprocess.run([program, case, target, staged, private], cwd=work, preexec_fn=set_limit,
                         capture_output=True, text=True, check=True)
    stage, write_error, restore_error, cleanup_error, retained = run.stdout.splitlines()
    expected = {'backup': errno.EFBIG, 'half': errno.EFBIG, 'restore': errno.EFBIG,
                'changed': errno.ESTALE, 'swapped': errno.ESTALE, 'late-close': errno.EIO}.get(case, 0)
    assert int(write_error) == expected and int(restore_error) == (errno.EFBIG if case == 'restore' else 0)
    assert int(cleanup_error) == 0
    if case == 'restore':
        backup = Path(retained)
        assert list(private.iterdir()) == [backup] and backup.read_bytes() == ORIGINAL
        assert backup.stat().st_mode & 0o777 == 0o600
        assert target.read_bytes() == ORIGINAL[:4096] + data[4096:16384]
    else:
        assert not retained and list(private.iterdir()) == []
        expected_bytes = {'success': data, 'shorter': data, 'changed': ORIGINAL + b'!', 'swapped': b'replacement'}
        assert target.read_bytes() == expected_bytes.get(case, ORIGINAL)
    if case == 'swapped':
        assert (work / 'moved').read_bytes() == ORIGINAL
    else:
        assert target.stat().st_ino == inode
    print(case, stage, write_error, restore_error, 'backup retained' if retained else '')


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    subprocess.run(['git', 'apply', '--include=' + HEADER, str(PATCH)], cwd=root, check=True)
    program = root / 'verify'
    subprocess.run(['c++', '-include', 'cstdlib', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-I',
                    (root / HEADER).parent, '-x', 'c++', '-', '-o', program], input=BINDING, text=True, check=True)
    messages = subprocess.check_output([program, 'messages'], text=True).splitlines()
    assert messages == ['permission denied', 'permission denied', 'the file is in use', 'the file is in use',
                        'not enough free space', 'not enough free space', 'the file is too large for this storage',
                        'the storage location is read-only', 'the selected file has changed; choose it again',
                        'the target already exists or can’t be replaced safely; choose again',
                        'an error occurred while reading or writing the file', 'the file operation didn’t finish; try again']
    downloader = '\n'.join(line[1:] for line in PATCH.read_text().splitlines() if line.startswith('+'))
    ui_lines = [line for line in downloader.splitlines() if 'picker_message(' in line and '“{}”' in line]
    assert len(ui_lines) == 5 and all('errno' not in line and 'reason' in line for line in ui_lines)
    assert any('complete backup' in line and 'result.backup' in line and 'picker_error_reason(result.restore_error)' in line for line in ui_lines)
    assert 'download_storage_error(download, true, "selection",' in downloader
    assert 'download_storage_error(*download, active->may_replace_destination, "save",' in downloader
    print('12 项失败原因、选择授权、空目标和恢复正文检查通过')
    for case in CASES:
        work = Path(temporary) / case
        work.mkdir()
        run(case, program, work)
    print('original SHA-256', hashlib.sha256(ORIGINAL).hexdigest())
