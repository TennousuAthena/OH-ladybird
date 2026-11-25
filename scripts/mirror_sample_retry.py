"""保留单臂镜像样本的失败现场，在新的守护会话内核对空闲。"""
from argparse import ArgumentParser, Namespace
from contextlib import ExitStack
from http.server import HTTPServer
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent


class LogLoss(InterruptedError):
    pass


def mirror_sample(command):
    if len(command) < 3 or Path(command[1]).resolve() != HERE/'collect-paired-navigation.py':
        return None
    parser = ArgumentParser(add_help=False, allow_abbrev=False)
    for flag in ('suite','mirror','pairs','browser','results','output-dir','port','mirror-port','device','hdc'):
        parser.add_argument('--'+flag)
    parser.add_argument('--first-pair', default='1')
    sample, _ = parser.parse_known_args(command[2:])
    if (sample.suite == 'mirror' and sample.mirror in ('go','lua','python') and sample.pairs == '1'
            and sample.browser in ('ladybird','system') and all(vars(sample).values())):
        return sample
    return None


def wait_idle(args, check):
    read_conditions = runpy.run_path(str(HERE/'media-measure/conditions.py'))['read_conditions']
    def shell(*words):
        return subprocess.check_output([args.hdc,'-t',args.device,'shell',shlex.join(words)], text=True, timeout=30)
    folder = args.output/'idle'
    folder.mkdir()
    check()
    initial = read_conditions(shell, folder/'first.txt', None)
    start = time.monotonic()
    count = 0
    while time.monotonic()-start < 300:
        time.sleep(min(5, max(0,300-(time.monotonic()-start))))
        check()
        count += 1
        read_conditions(shell, folder/f'{count}.txt', initial, idle_since=initial['lastRefresh'])
    check()


def run_mirror(args, sample, supervise):
    if args.device != sample.device or Path(args.hdc).resolve() != Path(sample.hdc).resolve():
        raise ValueError('镜像与守护目标不一致')
    capture = Path(sample.output_dir)
    filename = f'{sample.mirror}-{sample.first_pair}-{sample.browser}.json'
    receipt = Path(sample.results)/filename
    if receipt.exists() or capture.exists() or args.output.exists():
        raise FileExistsError('镜像样本或守护目录已存在')
    used_ports = {int(sample.port), int(sample.mirror_port)}
    for index in range(3):
        command = list(args.command)
        guard = args.output if index == 0 else args.output/f'retry-{index}'
        with ExitStack() as stack:
            current = receipt
            if index:
                mirror = runpy.run_path(str(HERE.parent/'benchmarks/offline-navigation/serve.py'))
                results = args.output/f'retry-{index}-results'
                results.mkdir()
                server = stack.enter_context(HTTPServer(('127.0.0.1',0), mirror['Handler']))
                while server.server_port in used_ports:
                    server = stack.enter_context(HTTPServer(('127.0.0.1',0), mirror['Handler']))
                used_ports.add(server.server_port)
                server.assets, server.results = mirror['load_assets'](), results
                server.origin = f'http://127.0.0.1:{server.server_port}'
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                stack.callback(thread.join)
                stack.callback(server.shutdown)
                command[command.index('--mirror-port')+1] = str(server.server_port)
                command[command.index('--results')+1] = str(results)
                current = results/filename
            try:
                child = [command[0], str(Path(__file__).resolve()), *command[1:]]
                code = supervise(Namespace(**{**vars(args), 'command':child,'output':guard}), idle_before=bool(index))
            except LogLoss as error:
                invalid = args.output/f'invalid-{index+1}'
                invalid.mkdir()
                if capture.exists():
                    capture.rename(invalid/'capture')
                if current.exists():
                    current.rename(invalid/filename)
                (invalid/'invalid.json').write_text(json.dumps(dict(reason=str(error), attempt=index+1,
                    guard=str(guard.relative_to(args.output)), command=command),ensure_ascii=False,indent=2))
                if index == 2 or not (invalid/'capture').exists():
                    raise
                if '--warm-project' in command:
                    rows = json.loads((invalid/'capture/summary.json').read_bytes())
                    if len(rows) != 1 or rows[0].get('projectReturned') is not True:
                        raise RuntimeError('暖进程项目标签缺少本次交还回执') from error
                ports = subprocess.check_output([args.hdc,'-t',args.device,'fport','ls'],text=True,timeout=30)
                (invalid/'forwards-after.txt').write_text(ports)
                if '[fail]' in ports.lower() or any('tcp:'+command[command.index(flag)+1] in ports.split() for flag in ('--port','--mirror-port')):
                    raise RuntimeError('失败样本的转发尚未确认清理')
                continue
            if code == 0 and index:
                os.link(current, receipt)
            return code


if __name__ == '__main__':
    if Path(sys.argv[1]).resolve() != HERE/'collect-paired-navigation.py':
        raise SystemExit('需要镜像导航采集入口')
    sys.argv = sys.argv[1:]
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
    except InterruptedError as error:
        if not getattr(error, 'critical_log_loss', False):
            raise
        print(error, file=sys.stderr)
        raise SystemExit(75)
