"""Build the OHOS picker copy implementation from the product patch and exercise real files."""
import ctypes
from concurrent.futures import ThreadPoolExecutor
import errno
import fcntl
import hashlib
import os
from pathlib import Path
import resource
import signal
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]
PATCH = ROOT / 'patches/ladybird/0057-ohos-picker-save.patch'
HEADER = 'Libraries/LibWebView/OhosPickerDownload.h'


with tempfile.TemporaryDirectory() as workspace:
    root = Path(workspace)
    subprocess.run(['git', 'apply', '--include=' + HEADER, str(PATCH)], cwd=root, check=True)
    library = root / 'picker.so'
    binding = r'''
#include <cerrno>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <cstdio>
static thread_local int fault;
static thread_local const char* selected;
static int checked_stat(int fd, struct stat* metadata) {
    if (fault == 1) {
        fault = 0;
        errno = EIO;
        return -1;
    }
    return fstat(fd, metadata);
}
static int checked_close(int fd) {
    int result = close(fd);
    if (result == 0 && (fault == 2 || fault == 3)) {
        if (fault == 3) {
            if (unlink(selected) != 0) return -1;
            int replacement = open(selected, O_WRONLY | O_CREAT | O_EXCL, 0600);
            if (replacement < 0 || write(replacement, "replacement", 11) != 11 || close(replacement)) return -1;
        }
        fault = 0;
        errno = EIO;
        return -1;
    }
    return result;
}
#define fstat(fd, info) checked_stat(fd, info)
#define close(fd) checked_close(fd)
#include "Libraries/LibWebView/OhosPickerDownload.h"
extern "C" int save(int fd, const char* path, int mode) {
    fault = mode;
    selected = path;
    return WebView::copy_to_picker_file(fd, path);
}
'''
    subprocess.run(['c++', '-std=c++17', '-shared', '-fPIC', '-Wall', '-Wextra', '-Werror', '-I', str(root),
                    '-x', 'c++', '-', '-o', str(library)], input=binding, text=True, check=True)
    save = ctypes.CDLL(str(library)).save
    save.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    save.restype = ctypes.c_int
    private = root / 'private'
    private.mkdir()
    staged = private / 'payload.download'
    payload = bytes(range(256)) * 800
    staged.write_bytes(payload)
    public = root / 'Download'
    public.mkdir()
    target = public / '测试 #%.bin'

    def commit(fault=0):
        with staged.open('rb') as source:
            return save(source.fileno(), os.fsencode(target), fault)

    assert commit() == 0 and target.read_bytes() == payload
    target.write_bytes(b'existing data')
    assert commit() == errno.EEXIST and target.read_bytes() == b'existing data'
    target.unlink()
    target.symlink_to(staged)
    assert commit() == errno.ELOOP and target.is_symlink() and staged.read_bytes() == payload
    target.unlink()
    os.link(staged, target)
    assert commit() == errno.EEXIST and staged.read_bytes() == payload
    target.unlink()
    target.touch()
    inode = target.stat().st_ino
    with target.open('rb') as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        assert commit() in (errno.EAGAIN, errno.EWOULDBLOCK) and target.read_bytes() == b''
    public.chmod(0o555)
    try:
        assert os.geteuid() != 0, '请以普通用户运行以验证真实权限拒绝'
        assert commit() == 0 and target.stat().st_ino == inode and target.read_bytes() == payload
        target.chmod(0o444)
        assert commit() == errno.EACCES and target.read_bytes() == payload
    finally:
        public.chmod(0o755)
    target.unlink()
    public.chmod(0o555)
    try:
        assert commit() == errno.EACCES and list(public.iterdir()) == []
    finally:
        public.chmod(0o755)

    for fault in (1, 2):
        assert commit(fault) == errno.EIO and not target.exists()
        target.touch()
        inode = target.stat().st_ino
        assert commit(fault) == errno.EIO and target.stat().st_ino == inode and target.read_bytes() == b''
        target.unlink()
    for existing in (False, True):
        if existing:
            target.touch()
        assert commit(3) == errno.ESTALE and target.read_bytes() == b'replacement'
        target.unlink()

    limit = resource.getrlimit(resource.RLIMIT_FSIZE)
    previous = signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (70000, limit[1]))
        assert commit() == errno.EFBIG and list(public.iterdir()) == []
        target.touch()
        inode = target.stat().st_ino
        assert commit() == errno.EFBIG and target.stat().st_ino == inode and target.read_bytes() == b''
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, limit)
        signal.signal(signal.SIGXFSZ, previous)
    assert list(public.iterdir()) == [target] and staged.read_bytes() == payload
    target.unlink()
    reader, writer = os.pipe()
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(save, reader, os.fsencode(target), 0)
        try:
            os.write(writer, b'partial')
            deadline = time.monotonic() + 5
            while not target.exists() or target.stat().st_size == 0:
                assert time.monotonic() < deadline
                time.sleep(.005)
            target.rename(public / 'moved')
            target.write_bytes(b'replacement')
        finally:
            os.close(writer)
        try:
            assert result.result(timeout=5) == errno.ESTALE
            assert target.read_bytes() == b'replacement' and (public / 'moved').read_bytes() == b''
        finally:
            os.close(reader)
    print('通过：新建、既有空文件、非空保护、链接、锁冲突、不可写和中途失败；payload SHA-256', hashlib.sha256(payload).hexdigest())
