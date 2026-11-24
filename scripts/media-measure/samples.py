#!/usr/bin/env python3
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path


def generate(root):
    root.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(Path(__file__).with_name('media.html'), root / 'media.html')
    clips = {}
    for codec, options in [('h264', ['libx264', '-preset', 'veryfast']),
                           ('hevc', ['libx265', '-preset', 'fast', '-tag:v', 'hvc1', '-x265-params', 'pools=2:log-level=error']),
                           ('av1', ['libsvtav1', '-preset', '10', '-svtav1-params', 'lp=2'])]:
        path = root / (codec + '.mp4')
        subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=30',
                        '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '30', '-pix_fmt', 'yuv420p',
                        '-c:v', *options, '-threads', '2', '-g', '30', '-b:v', '500k', '-c:a', 'aac', '-b:a', '64k',
                        '-movflags', '+faststart', str(path)], check=True)
        streams = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)]))['streams']
        video, audio = streams
        if video['codec_name'] != codec or video['pix_fmt'] != 'yuv420p' or int(video['nb_frames']) != 900 or audio['codec_name'] != 'aac' or float(audio['duration']) < 29.9:
            raise ValueError('样本轨道不符合预期')
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path), '-map', '0:v', '-map', '0:a', '-f', 'null', '-'], check=True)
        clips[codec] = dict(file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), streams=streams)
    (root / 'samples.json').write_text(json.dumps(clips, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    generate(parser.parse_args().directory)
