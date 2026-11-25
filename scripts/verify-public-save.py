#!/usr/bin/env python3
"""离线验证系统保存器授权的公共文件与本轮下载附件逐字节一致。"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def verify(directory):
    summary = json.loads((directory / 'summary.json').read_text())
    token = summary['run']
    if not re.fullmatch('[a-f0-9]{12}', token):
        raise ValueError('无法识别本轮测试名')
    filename = f'ladybird-{token}.txt'
    uri = f'file://docs/storage/Users/currentUser/Download/{filename}'
    picker = (directory / 'hilog.txt').read_text()
    if f'Called DocumentViewPicker.save() callback with result: ["{uri}"]' not in picker:
        raise ValueError('缺少本轮唯一目标的选择器回执')
    stat = (directory / 'stat-final.txt').read_text()
    target = '/storage/media/100/local/files/Docs/Download/' + filename
    expected = (directory / 'expected.bin').read_bytes()
    actual = (directory / 'public.bin').read_bytes()
    digest = hashlib.sha256(actual).hexdigest()
    if (f'File: {target}' not in stat or f'{digest}  {target}' not in stat or
            not expected or hashlib.sha256(expected).hexdigest() != summary['payloadSha256']):
        raise ValueError('公共路径、回读哈希或附件原件不匹配')
    if actual != expected:
        raise ValueError(f'{filename} 预期 {len(expected)} 字节，公共目标实读 {len(actual)} 字节')
    return f'{target} 与附件的 {len(actual)} 字节全部匹配，SHA-256 {digest}'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    try:
        print(verify(parser.parse_args().directory))
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, str(error) + chr(10))
