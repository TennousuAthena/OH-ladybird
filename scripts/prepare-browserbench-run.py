#!/usr/bin/env python3
import argparse
import json
import os
import shutil
import uuid
from pathlib import Path


parser = argparse.ArgumentParser(description='为原版 BrowserBench 建立一次带结果回传的本地运行目录')
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--directory', type=Path, required=True)
parser.add_argument('--suite', choices=['Speedometer3.1', 'JetStream2.2', 'MotionMark1.2'], required=True)
args = parser.parse_args()
suite = (args.source / args.suite).resolve(strict=True)
run_id = uuid.uuid4().hex
destination = args.directory.resolve() / run_id / args.suite
destination.mkdir(parents=True)
shutil.copyfile(Path(__file__).with_name('browserbench-launcher.html'), destination.parent / 'benchmark-launcher.html')
(destination.parent / 'start-state.json').write_text(json.dumps(dict(runId=run_id, suite=args.suite, ready=False)))
entry = (suite / 'index.html').read_text()
if entry.count('</body>') != 1:
    raise ValueError('无法识别锁定版本的基准入口')
if args.suite == 'JetStream2.2':
    initialized = 'await JetStream.initialize();'
    if entry.count(initialized) != 1:
        raise ValueError('无法识别 JetStream 初始化完成点')
    entry = entry.replace(initialized, initialized + '''
                if (allIsGood) {
                    window.jetStreamInitialized = true;
                    window.dispatchEvent(new Event('jetstream-initialized'));
                }''')
for path in suite.iterdir():
    if path.name != 'index.html':
        (destination / path.name).symlink_to(os.path.relpath(path, destination), target_is_directory=path.is_dir())
shutil.copyfile(Path(__file__).with_name('browserbench-result.js'), destination / 'browserbench-result.js')
(destination / 'index.html').write_text(entry.replace('</body>', '<script defer src="browserbench-result.js"></script></body>'))
print(f'/{run_id}/{args.suite}/index.html')
