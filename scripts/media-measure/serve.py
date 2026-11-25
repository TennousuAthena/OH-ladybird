import re
import runpy
import time
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

Base = runpy.run_path(str(Path(__file__).resolve().parents[1] / 'serve-browser-acceptance.py'))['IsolatedPageHandler']


class MediaHandler(Base):
    def do_GET(self):
        release = re.fullmatch(r'/scroll-return/([a-f0-9]{32})', self.path)
        if release:
            marker = self.results_dir / ('return-' + release[1])
            for _ in range(600):
                if marker.exists():
                    break
                time.sleep(.2)
            self.send_response(204 if marker.exists() else 408)
            self.end_headers()
            return
        header = self.headers.get('Range')
        if not header or self.path not in ('/h264.mp4', '/hevc.mp4', '/av1.mp4'):
            return super().do_GET()
        path = Path(self.directory) / self.path[1:]
        size = path.stat().st_size
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', header)
        if match:
            start = int(match[1])
            end = min(int(match[2]), size - 1) if match[2] else size - 1
        if not match or not 0 <= start <= end < size:
            self.send_response(416)
            self.send_header('Content-Range', f'bytes */{size}')
            self.end_headers()
            return
        self.send_response(206)
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.end_headers()
        with path.open('rb') as stream:
            stream.seek(start)
            self.wfile.write(stream.read(end - start + 1))


def prepare_pages(output, samples):
    pages = output / 'pages'
    pages.mkdir()
    (pages / 'media.html').write_bytes(Path(__file__).with_name('media.html').read_bytes())
    for codec in ('h264', 'hevc', 'av1'):
        (pages / (codec + '.mp4')).symlink_to(samples.resolve() / (codec + '.mp4'))
    return pages


class BenchmarkHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128


def server(pages, results, *, benchmark=False):
    results.mkdir()
    server_type = BenchmarkHTTPServer if benchmark else ThreadingHTTPServer
    return server_type(('127.0.0.1', 0), partial(MediaHandler, directory=pages, results_dir=results))
