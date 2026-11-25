"""Run the signed scroll candidates on the explicitly selected test target."""
import argparse
from contextlib import ExitStack
import functools
import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import threading
import fcntl
from http.server import ThreadingHTTPServer
from pathlib import Path
from swipe_pairs import collect_pairs, summarize, schedule


def main():
    with ExitStack() as resources:
        return run(resources)


def run(resources):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'timeline', 'swipe', 'summary', 'restore'])
    parser.add_argument('edition', choices=['normal', 'gpu'])
    parser.add_argument('device')
    parser.add_argument('--early-pairs', action='store_true', help='六对提前请求交错对照，刷新和复制固定关闭')
    parser.add_argument('--frame-ids', action='store_true', help='显式采集应用 HiTrace 帧号')
    parser.add_argument('--conditions', type=Path, help='当前设备的空闲保活回执；断电恢复需 --scroll 的五分钟回执')
    parser.add_argument('--package-dir', type=Path, help='含签名候选与 final-verification 的目录')
    parser.add_argument('--session', type=Path, help='继续已有的 swipe 采集，或离线重算汇总')
    parser.add_argument('--pair', choices=list(schedule()) + list(schedule(True)), help='仅补采这一对，两臂一起重跑')
    args = parser.parse_args()
    if args.action != 'summary' and not args.conditions:
        parser.error('设备操作需要 --conditions，离线 summary 可省略')
    here = Path(__file__).resolve().parent
    root = (args.package_dir or here).resolve()
    scripts = here.parent if here.name == 'scroll-ab' else here / 'scripts'
    fixtures = scripts.parent / 'probes/browser' if here.name == 'scroll-ab' else root / 'fixtures'
    if args.session and args.action not in ('summary', 'swipe') or args.pair and (args.action != 'swipe' or not args.session):
        parser.error('--session 用于 swipe/summary；--pair 需要已有 swipe 会话')
    if args.pair and args.pair not in schedule(args.early_pairs):
        parser.error('补采编号不属于当前配对计划')
    if args.action == 'summary' and not args.session:
        parser.error('summary 需要 --session')
    edition = args.edition
    hap = root / (edition + '.hap')
    evidence = json.loads((root / edition / 'final-verification/comparison.json').read_bytes())
    if args.action == 'restore':
        preset = 'ohos-browser' if edition == 'normal' else 'ohos-browser-webgl-shared-gpu'
        hap = root.parent / 'device-batch-release' / preset / 'hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap'
    with hap.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if digest != evidence['baseSha256' if args.action == 'restore' else 'candidateSha256']:
        raise ValueError('HAP digest mismatch')
    selection = dict(device=args.device, edition=edition, hap=str(hap), sha256=digest)
    if args.action in ('swipe', 'summary'):
        selection.update(schema=4, earlyPairs=args.early_pairs, frameIds=args.frame_ids, pairs=schedule(args.early_pairs), fixtureSha256={name: hashlib.sha256((fixtures/name).read_bytes()).hexdigest()
                         for name in ('benchmark-launcher.html', 'navigation-comparison.html')})
    output = args.session.resolve() if args.session else Path(tempfile.mkdtemp(prefix=f'{edition}-{args.action}-', dir=root))
    print(output, flush=True)
    selection_path = output / 'selection.json'
    if args.action != 'summary':
        lock_path = root / ('scroll-device-' + hashlib.sha256(args.device.encode()).hexdigest() + '.lock')
        device_lock = resources.enter_context(lock_path.open('a'))
        fcntl.flock(device_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gates = runpy.run_path(str(scripts / 'scroll_conditions.py'))
        gate = gates['open_gate'](root, args.device, args.conditions)
        evidence_dir = Path(tempfile.mkdtemp(prefix='gate-', dir=output))
        (evidence_dir / 'idle-proof.json').write_bytes(args.conditions.read_bytes())
        current = gates['checkpoint'](gate, evidence_dir / 'start.txt')
        os.environ['OH_LADYBIRD_SCROLL_CONDITIONS'] = str(gate)
        resources.callback(os.environ.pop, 'OH_LADYBIRD_SCROLL_CONDITIONS', None)
        if args.action == 'swipe':
            selection['brightness'] = current['brightness']
    elif args.session:
        recorded = json.loads(selection_path.read_bytes())
        if recorded.get('schema') == 3:
            selection['schema'] = 3
            print('历史会话使用旧条件，汇总仅供回顾。', file=sys.stderr)
        else:
            selection['brightness'] = recorded['brightness']
    if args.session:
        if json.loads(selection_path.read_bytes()) != selection:
            raise ValueError('设备、HAP、页面或配对计划与会话不符')
    else:
        selection_path.write_text(json.dumps(selection, indent=2))
    if args.action in ('install', 'restore'):
        subprocess.run(['bash', scripts / 'install-browser-preserving-settings.sh', args.device, hap, args.conditions, output / 'receipt'], check=True)
        gates['checkpoint'](gate, evidence_dir / 'end.txt')
        return
    states = [('off', 'off'), ('on', 'off'), ('off', 'on')]
    sequence = states + list(reversed(states))
    page_gpu = 'on' if edition == 'gpu' else 'off'
    common = ['--device', args.device]
    if args.action == 'swipe' and args.frame_ids:
        common.append('--frame-ids')
    if args.action == 'timeline':
        for index, (hint, copy) in enumerate(sequence):
            gates['checkpoint'](gate, evidence_dir / f'{index}-before.txt')
            subprocess.run([sys.executable, scripts / 'collect-browser-performance.py', *common,
                            '--hap', hap, '--mode', 'quiet', '--workload', 'scroll', '--frame-timeline',
                            '--partial-repaint', 'on', '--page-gpu', page_gpu, '--gpu-image-sharing', 'off',
                            '--frame-scheduling', 'off', '--high-refresh', hint, '--stride-copy', copy,
                            '--output-dir', output / f'{index}-{hint}-{copy}'], check=True)
            gates['checkpoint'](gate, evidence_dir / f'{index}-after.txt')
        return
    with (output / 'session.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action == 'summary':
            return summarize(output)
        return swipe(output, scripts, fixtures, edition, common, args.pair)


def swipe(output, scripts, fixtures, edition, common, pair):
    if not (output / 'ocr').is_file():
        subprocess.run(['swiftc', scripts / 'read-device-screenshot.swift', '-o', output / 'ocr'], check=True)
    results = output / 'results'
    results.mkdir(exist_ok=True)
    handler = runpy.run_path(str(scripts / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
    with ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(handler, directory=str(fixtures), results_dir=results)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            def capture(dest, hint, copy):
                capture_result = subprocess.run([sys.executable, scripts / 'collect-paired-navigation.py', *common,
                                '--scroll', '--pairs', '1', '--port', str(server.server_port), '--results', results,
                                '--ocr', output / 'ocr', '--painting', 'gpu' if edition == 'gpu' else 'high-refresh',
                                '--high-refresh-window', hint, '--stride-copy', copy,
                                '--early-vsync', 'on' if dest.name == 'early' else 'off',
                                '--output-dir', dest])
                if json.loads(Path(os.environ['OH_LADYBIRD_SCROLL_CONDITIONS']).read_bytes())['blocked']:
                    raise InterruptedError(f'设备门槛中断，已停止后续配对，见 {dest}')
                capture_result.check_returncode()
            collect_pairs(output, capture, pair)
            return summarize(output)
        finally:
            server.shutdown()


if __name__ == '__main__':
    sys.exit(main())
