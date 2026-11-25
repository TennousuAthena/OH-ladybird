#!/usr/bin/env python3
import argparse
import hashlib
import json
import runpy
import shlex
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from conditions import read_conditions
from serve import prepare_pages, server
from volume import write_record

HERE = Path(__file__).resolve().parent
SDK = Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony')


def main():
    parser = argparse.ArgumentParser(description='串行运行 0046 双模式及系统浏览器媒体对照')
    parser.add_argument('--device', required=True)
    parser.add_argument('--case', choices=[f'{codec}-{mode}' for codec in ('h264','hevc','av1') for mode in ('on','off','system')])
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--sdk', type=Path, default=SDK)
    parser.add_argument('--hap', type=Path, help='持机者已核对安装来源的签名包，保存主机包和音视频样本预检结果')
    parser.add_argument('--policy-arg', default='-v')
    parser.add_argument('--routes-arg', default='-d')
    parser.add_argument('--volume-backend', choices=('sdk', 'service'), default='sdk')
    parser.add_argument('--codec-service')
    parser.add_argument('--volume-method', choices=('toggle',), default='toggle')
    parser.add_argument('--plan', action='store_true', help='只校验样本并写入矩阵')
    parser.add_argument('--rounds', type=int, choices=range(1, 11), default=1, help='完整媒体矩阵的轮数，偶数轮反转执行顺序')
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    samples = args.samples.resolve()
    clips = json.loads((samples / 'samples.json').read_text())
    for codec in ('h264', 'hevc', 'av1'):
        if hashlib.sha256((samples / (codec + '.mp4')).read_bytes()).hexdigest() != clips[codec]['sha256']:
            raise ValueError('样本校验失败 ' + codec)
    if args.hap:
        with (out / 'preflight.json').open('w') as report:
            subprocess.run([sys.executable, HERE / 'preflight.py', '--hap', args.hap.resolve(), '--samples', samples],
                           stdout=report, check=True)
    pages = prepare_pages(out, samples)
    matrix = [dict(browser=browser, hardware=mode, codec=codec) for codec in ('h264','hevc','av1')
             for browser, mode in [('ladybird','off'), ('ladybird','on'), ('system',None)]]
    if args.case:
        matrix = [case for case in matrix if args.case == case['codec'] + '-' + (case['hardware'] or 'system')]
    cases = [dict(**case, round=number) for number in range(1, args.rounds + 1)
             for case in (matrix if number % 2 else reversed(matrix))]
    write_record(out / 'plan.json', dict(samples=clips, rounds=args.rounds, cases=cases))
    if args.plan:
        return 0
    hdc = str(args.sdk / 'toolchains/hdc')
    timeline = runpy.run_path(str(HERE.parent / 'command_timing.py'))['Timeline'](out, args.device)
    def device(*cmd):
        reply = timeline.run([hdc, '-t', args.device, *cmd], timeout=40)
        if '[Fail]' in reply.stdout + reply.stderr:
            raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout.strip()
    if device('shell','param get const.product.model') != 'HAD-W32':
        raise ValueError('型号不匹配')
    native = args.sdk / 'native'
    def shell(*words):
        return device('shell', shlex.join(words))

    initial = read_conditions(shell, out / 'conditions-initial.txt', None)
    reader = out / 'audio-read'
    remote = None
    if args.volume_backend == 'sdk':
        subprocess.run([native / 'llvm/bin/aarch64-unknown-linux-ohos-clang', '--sysroot=' + str(native / 'sysroot'),
                        HERE / 'audio-read.c', '-lohaudio', '-o', reader], check=True)
        remote = '/data/local/tmp/media-read-' + uuid.uuid4().hex
    results = out / 'results'
    rows = []
    hold_reader = False
    with server(pages, results) as http:
        port = http.server_port
        address = f'tcp:{port}'
        url = f'http://127.0.0.1:{port}'
        common = [sys.executable, str(HERE / 'measure.py'), '--device', args.device, '--hdc', hdc, '--volume-backend', args.volume_backend,
                  '--policy-arg=' + args.policy_arg, '--routes-arg=' + args.routes_arg, '--volume-method', args.volume_method]
        if address in device('fport','ls').split():
            raise RuntimeError('本轮端口已有转发')
        if remote:
            common.extend(['--reader', remote])
            device('file','send',str(reader),remote)
        volume_dir = out / 'volume'
        restore_volume = [*common, 'restore', '--output', str(volume_dir)]
        write_record(out / 'recovery.json', dict(device=args.device, restore=restore_volume, reader=remote))
        try:
            if remote:
                device('shell','chmod 700 ' + remote)
            subprocess.run([*common, 'mute', '--output', str(volume_dir)], check=True)
            device('rport',address,address)
            try:
                threading.Thread(target=http.serve_forever, daemon=True).start()
                for case in cases:
                    name = '-'.join(filter(None, (case['browser'], case['hardware'], case['codec'])))
                    folder = out / (f"{case['round']}-{name}" if args.rounds > 1 else name)
                    recovery = [*common, 'restore', '--output', str(folder)]
                    read_conditions(shell, out / (folder.name + '-conditions-before.txt'), initial)
                    write_record(out / 'current.json', dict(case=case, restore=recovery))
                    cmd = [*common, '--volume-parent', str(volume_dir / 'volume-session.json'), '--page', url+'/media.html', '--results', str(results), '--output', str(folder),
                           '--source', url+'/'+case['codec']+'.mp4', '--browser', case['browser'], '--codec', case['codec']]
                    if case['hardware']:
                        cmd += ['--hardware',case['hardware']]
                    if args.codec_service:
                        cmd += ['--codec-service', args.codec_service]
                    hold_reader = True
                    with (out / (folder.name+'.log')).open('w') as log:
                        status = subprocess.run(cmd, stdout=log, stderr=log).returncode
                    journal = folder / 'volume-session.json'
                    if journal.exists() and json.loads(journal.read_text())['status'] != 'restored':
                        subprocess.run(recovery, check=True)
                    hold_reader = False
                    read_conditions(shell, out / (folder.name + '-conditions-after.txt'), initial)
                    summary = folder / 'summary.json'
                    report = json.loads(summary.read_text()) if summary.exists() else dict(missing=['见 ' + folder.name + '.log'])
                    rows.append(dict(**case, status=status, directory=folder.name, missing=report['missing'],
                                     measurements=report.get('measurements', {})))
                    write_record(out / 'results-summary.json', rows)
                    if not journal.exists() or (status and not summary.exists()):
                        raise RuntimeError('音频采集被中止，停止后续播放，见本轮日志')
            finally:
                http.shutdown()
                device('fport','rm',address,address)
        finally:
            if (volume_dir / 'volume-session.json').exists():
                subprocess.run(restore_volume, check=True)
            if remote and not hold_reader:
                device('shell','rm -f ' + remote)
    return int(any(row['status'] for row in rows))


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    raise SystemExit(main())
