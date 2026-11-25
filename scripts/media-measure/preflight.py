#!/usr/bin/env python3
"""只读取主机样本和候选 HAP；不调用设备传输。"""
import argparse
import hashlib
import json
import math
import struct
import subprocess
import zipfile
from pathlib import Path


def inspect_samples(root):
    manifest = json.loads((root / 'samples.json').read_text())
    results = {}
    for codec in ('h264', 'hevc', 'av1'):
        path = root / (codec + '.mp4')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        stream_data = subprocess.check_output(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', path])
        streams = json.loads(stream_data)['streams']
        audio, = [stream for stream in streams if stream['codec_type'] == 'audio']
        video, = [stream for stream in streams if stream['codec_type'] == 'video']
        if (digest != manifest[codec]['sha256'] or video['codec_name'] != codec or audio['codec_name'] != 'aac'
                or int(audio['sample_rate']) != 48000 or audio['channels'] != 1):
            raise ValueError(f'{path} 样本摘要或音视频轨不一致')
        pcm = subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', '-ss', '4', '-i', path,
                                       '-map', '0:a:0', '-t', '1', '-c:a', 'pcm_s16le', '-f', 's16le', '-'])
        values = [value for value, in struct.iter_unpack('<h', pcm)]
        if len(values) != 48000 or min(values) >= 0 or max(values) <= 0:
            raise ValueError(f'{path} AAC 采样长度或振幅异常')
        results[codec] = dict(sha256=digest, audio=audio['codec_name'], rate=int(audio['sample_rate']),
                              samples=len(values), rms=round(math.sqrt(sum(value*value for value in values)/len(values)), 2))
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--hap', type=Path, required=True)
    args = parser.parse_args()
    with zipfile.ZipFile(args.hap) as package:
        library = package.read('libs/arm64-v8a/liblagom-mediacodecs.so')
        public_events = all(mark in library for mark in (b'OHVideoDecode\0', b'OH_LOG_Print\0', b'event=%{public}s id=%{public}u decoder=%{public}s decoded=%{public}llu output=%{public}llu'))
    print(json.dumps(dict(scope='host-only', hap=str(args.hap), hapSha256=hashlib.sha256(args.hap.read_bytes()).hexdigest(),
                          has0046bEventFormat=public_events, samples=inspect_samples(args.samples)), indent=2))
    raise SystemExit(0 if public_events else 1)
