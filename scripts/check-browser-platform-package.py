#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check(args):
    libraries = {f'lib{name}-ladybird.so': args.ffmpeg / 'lib' for name in ('avcodec', 'avformat', 'avutil', 'swresample')}
    libraries['libqohos.so'] = args.qt / 'plugins/platforms'
    report = {'hapSha256': digest(args.hap), 'libraries': {}}
    with zipfile.ZipFile(args.hap) as archive, tempfile.TemporaryDirectory() as temporary:
        module = json.loads(archive.read('module.json'))['module']
        report['deviceTypes'] = module['deviceTypes']
        ability = next(item for item in module['abilities'] if item['name'] == 'QAbility')
        report['orientation'] = ability['orientation']
        expected_devices = {'2in1', 'tablet'} if os.getenv('OH_LADYBIRD_JIT_SIGNING_PROFILE') else {'2in1', 'phone', 'tablet'}
        if set(module['deviceTypes']) != expected_devices or ability['orientation'] != 'auto_rotation_restricted':
            raise ValueError('签名包的设备声明或旋转支持与预期不符')
        work = Path(temporary)
        for name, prefix in libraries.items():
            packaged = work / name
            packaged.write_bytes(archive.read('libs/arm64-v8a/' + name))
            if name == 'libavcodec-ladybird.so':
                data = packaged.read_bytes()
                for decoder in (b'h264_ohcodec', b'hevc_ohcodec'):
                    if decoder + bytes(1) not in data:
                        raise ValueError(f'包内缺少 {decoder.decode()} 解码器名称')
            source = prefix / name
            images = []
            for binary in (source, packaged):
                output = work / 'loadable.bin'
                subprocess.run([args.objcopy, '-O', 'binary', binary, output], check=True)
                images.append(digest(output))
            if images[0] != images[1]:
                raise ValueError(f'{name} 打包前后加载内容不一致')
            report['libraries'][name] = {'prefixFile': str(source.resolve()), 'prefixSha256': digest(source),
                                         'packagedSha256': digest(packaged), 'loadableSha256': images[0]}
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='从签名 HAP 核对设备声明、OHCodec 和五个库的实际加载内容')
    parser.add_argument('hap', type=Path)
    parser.add_argument('--ffmpeg', type=Path, required=True)
    parser.add_argument('--qt', type=Path, required=True)
    sdk = Path(os.getenv('OHOS_SDK_ROOT', '/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony'))
    parser.add_argument('--objcopy', type=Path, default=sdk / 'native/llvm/bin/llvm-objcopy')
    print(json.dumps(check(parser.parse_args()), indent=2, ensure_ascii=False))
