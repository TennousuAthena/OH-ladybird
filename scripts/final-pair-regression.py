"""正式双包功能回归，或在主机复核历史双包的安装与启动证据。"""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread


SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
SIGNED = 'hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap'
SETTINGS = ('browser-experimental.json', 'browser-performance-options.json')
MANUAL = {'proxy': 'collect-proxy-0048.py 需要专用 SSID、持机设置与恢复',
          'physical-gamepad': '连接实体手柄，核对系统标识、网页连接事件、按键及轴值',
          'physical-touchpad': '用物理触控板核对滚动、缩放与系统手势避让',
          'clipboard': '跨应用剪贴板需要可覆盖原内容的测试账户',
          'media-volume': 'media-measure/suite.py 涉及系统音量与输出路由，需确认基准'}


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(value, reason):
    if not value:
        raise ValueError(reason)


def settings(directory):
    for name in SETTINGS:
        require(isinstance(read(directory / name), dict), f'设置格式异常 {directory / name}')
    return {name: digest(directory / name) for name in SETTINGS}


def installed(directory, sha):
    require((directory / 'package.sha256').read_text().split()[0] == sha, '安装包摘要不符')
    require('install bundle successfully' in (directory / 'install.log').read_text(), '缺少安装回执')
    baseline = settings(directory / 'before')
    require(baseline == settings(directory / 'after'), '覆盖安装改变设置')
    return baseline


def startup(directory, sha, baseline, device):
    record = read(directory / 'summary.json')
    require(record['device'] == device and record['suppliedHapSha256'] == sha, '启动记录目标或包不符')
    require(record['observationChecksPassed'] is True and record['readyCount'] == record['attemptCount'] == 10,
            '冷启动未全部就绪')
    for side in ('before', 'after'):
        require(settings(directory / ('settings-' + side)) == baseline == record['settings' + side.title()],
                '冷启动两份设置与安装基准不符')


def commands(args, edition, hap, directory):
    target = ['--device', args.device, '--hdc', args.hdc]
    common = [*target, '--hap', hap, '--conditions', args.conditions]
    gpu = edition == 'gpu'
    def step(name, script, *flags, output='--output-dir'):
        return name, [sys.executable, SCRIPTS / script, *flags, output, directory / name]
    return dict([
        ('install', ['bash', SCRIPTS / 'install-browser-preserving-settings.sh', args.device, hap, args.conditions, directory / 'install']),
        step('startup', 'collect-browser-startup.py', *common, '--runs', '10', '--service-model', 'site-isolated', '--expected-title', 'Welcome - Ladybird'),
        step('jit', 'libjs-jit-0052/accept.py', 'run', *target, '--hap', hap, '--ui-ocr', args.ocr, output='--output'),
        step('titlebar', 'window-acceptance/titlebar.py', *target),
        step('geometry', 'collect-responsive-window.py', *target),
        *([step('native-image', 'collect-native-image-sharing.py', *target, '--hap', hap, '--isolation', 'shared'),
           step('gpu-loss', 'collect-page-gpu-recovery.py', *target, '--hap', hap, '--fault', 'loss')] if gpu else []),
        step('pages', 'collect-upstream-device-pages.py', *common, '--source', args.source, '--ocr', args.ocr, *(['--expect-webgl'] if gpu else [])),
        step('https', 'collect-browser-https.py', *common, '--ocr', args.ocr),
        step('pixels', 'run-render-pixels.py', *common, '--webgl', 'on' if gpu else 'off'),
        step('ime', 'collect-chinese-input.py', *target, '--ocr', args.ocr),
        step('touch', 'collect-touch-gestures.py', *target),
        step('tabs', 'collect-navigation-tabs.py', *target, '--ocr', args.ocr, '--new-tab'),
        step('files.json', 'check-platform-io-0049.py', *target, '--collect', '--ocr', args.ocr, output='--output'),
        step('window', 'window-acceptance/run.py', *target, output='--output'),
        step('web-wake-lock', 'window-acceptance/run.py', *target, '--web-lock', output='--output'),
        step('memory', 'memory-pressure-0051/accept.py', *target, output='--output'),
    ])


def execute(command, log, hdc):
    with log.open('xb') as output:
        return subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output,
                              stderr=subprocess.STDOUT, env={**os.environ, 'HDC': str(hdc)}).returncode


def execute_ime(command, directory, hdc):
    public = directory / 'ime-pages'
    receipts = directory / 'ime-results'
    public.mkdir()
    receipts.mkdir()
    for name in ('ime-acceptance.html', 'submit-acceptance.js'):
        shutil.copyfile(ROOT / 'probes/browser' / name, public / name)
    handler = runpy.run_path(str(SCRIPTS / 'serve-browser-acceptance.py'))['IsolatedPageHandler']
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(handler, directory=public, results_dir=receipts)) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            return execute([*command, '--port', str(server.server_port), '--results', receipts], directory / 'ime.log', hdc)
        finally:
            server.shutdown()
            thread.join()


def audit_settings(args, directory, baseline):
    directory.mkdir()
    for name in SETTINGS:
        result = subprocess.run([args.hdc, '-t', args.device, 'file', 'recv', '-b', 'moe.kiwi.ladybird',
                                 '/data/storage/el2/base/files/' + name, directory / name],
                                capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        require(result.returncode == 0 and b'[Fail]' not in result.stdout + result.stderr, '设置回读失败 ' + name)
    require(settings(directory) == baseline, '设置与安装前不同')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('run', 'replay'))
    parser.add_argument('--pair', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--history', type=Path)
    parser.add_argument('--conditions', type=Path)
    parser.add_argument('--device')
    parser.add_argument('--source', type=Path)
    parser.add_argument('--ocr', type=Path, default=ROOT / 'build/read-device-screenshot')
    parser.add_argument('--hdc', type=Path, default=Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc'))
    args = parser.parse_args()
    live = args.mode == 'run'
    if live:
        if args.history or not all((args.conditions, args.device, args.source)):
            parser.error('run 需要 --device IP:端口 --conditions JSON --source 源码目录')
        host, _, port = args.device.rpartition(':')
        ipaddress.ip_address(host.removeprefix('[').removesuffix(']'))
        require(port.isdecimal() and 0 < int(port) <= 65535, '无线端口无效')
        conditions = read(args.conditions)
        require(conditions['device'] == args.device and conditions['deviceClass'] in ('pc', '2in1') and
                conditions['keepAwakeVerified'] is True and conditions['idleForProject'] is True, '目标或保活授权不符')
        args.source = args.source.resolve()
        require((args.source / 'Tests/LibWeb/Layout/input/pdf-viewer.pdf').is_file(), '缺少 PDF 样本')
        for key in ('ocr', 'hdc'):
            path = getattr(args, key).resolve(strict=True)
            require(os.access(path, os.X_OK), f'{path} 无法执行')
            setattr(args, key, path)
    elif not args.history:
        parser.error('replay 需要 --history')
    os.umask(0o077)
    output = args.output.resolve()
    output.mkdir(parents=True)
    packages = {}
    report = {'mode': args.mode, 'pair': str(args.pair.resolve()), 'device': args.device, 'packages': {}}
    def save():
        temp = output / 'summary.tmp'
        temp.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        temp.replace(output / 'summary.json')
    for edition, preset in [('normal', 'ohos-browser'), ('gpu', 'ohos-browser-webgl-shared-gpu')]:
        root = args.pair.resolve() / preset
        hap = root / SIGNED
        directory = output / edition
        directory.mkdir()
        try:
            if live:
                hap = Path(shutil.copyfile(hap, directory / 'entry-default-signed.hap'))
                hap.chmod(0o400)
            sha = digest(hap)
            report['packages'][edition] = dict(hapSha256=sha, steps={})
            if live:
                proof = root / 'qt-plugin.json'
                require(read(proof)['hapSha256'] == sha, f'{edition} 实包与正式构建回执不符')
                shutil.copyfile(proof, directory / proof.name)
            require(not any(other == sha for _, other in packages.values()), '两包字节相同')
        except (OSError, ValueError, KeyError) as error:
            report['preflight'] = dict(status='失败', edition=edition, reason=str(error))
            save()
            raise
        packages[edition] = (hap, sha)
    if live:
        args.conditions = output / 'conditions.json'
        args.conditions.write_text(json.dumps(conditions))
    blocked = None
    for edition, (hap, sha) in packages.items():
        directory = output / edition
        rows = {}
        report['packages'][edition] = dict(hapSha256=sha, steps=rows)
        for name, reason in MANUAL.items():
            rows[name] = dict(status='待手工', reason=reason, hapSha256=sha)
        rows['appearance'] = dict(status='待专项' if live else '未执行', hapSha256=sha,
                                  reason='浏览器正常退出且系统设置前台后运行双包系统外观专项',
                                  argv=[sys.executable, str(SCRIPTS/'final-pair-appearance.py'), str(output), '--device', args.device])
        work = commands(args, edition, hap, directory)
        for name in work:
            rows[name] = dict(status='未执行', hapSha256=sha)
        save()
        for name, command in work.items():
            row = rows[name]
            evidence = directory / name if live else args.history / f'device-batch-{edition}-regression' / f'{edition}-{name}'
            if blocked or (not live and name not in ('install', 'startup')):
                row['reason'] = blocked or '本次历史回放仅重验安装与冷启动原件'
                continue
            row['evidence'] = str(evidence.resolve())
            try:
                if live:
                    row['argv'] = list(map(str, command))
                    code = execute_ime(command, directory, args.hdc) if name == 'ime' else execute(command, directory / (name + '.log'), args.hdc)
                    row['exitCode'] = code
                    if name != 'install':
                        try:
                            audit_settings(args, directory / ('settings-after-' + name), baseline)
                        except Exception:
                            blocked = '设置回读或完整性检查失败，停止后续设备操作'
                            raise
                    if name == 'memory' and code == 2 and read(evidence / 'summary.json')['status'] == 'targeted-injection-unsupported':
                        row.update(status='待手工', reason='系统不支持定向注入，需要独立内存压力条件')
                        continue
                    require(code == 0, f'采集器退出 {code}')
                if name == 'install':
                    baseline = installed(evidence, sha)
                    if edition == 'normal':
                        original = baseline
                    elif live:
                        require(original == baseline, '两包安装之间设置有变化')
                    row['settings'] = baseline
                elif name == 'startup':
                    device = args.device if live else read(evidence / 'summary.json')['conditions']['device']
                    startup(evidence, sha, baseline, device)
                    row['device'] = device
                elif name == 'jit':
                    result = read(evidence / 'acceptance.json')
                    require(result['passed'] is True and result['uiClicks'] is True and result['hapSha256'] == sha
                            and result['device'] == args.device and result['restored'] == baseline, 'JIT 界面或恢复回执不符')
                elif name == 'geometry':
                    samples = read(evidence / 'summary.json')
                    require(len({tuple(sample['rect'][2:]) for sample in samples}) >= 5 and
                            all(min(sample['qt']) > 0 and sample['fontHeight'] > 0 and sample['dpr'] > 0 and
                                len(sample['safeArea']) == 4 and min(sample['safeArea']) >= 0 for sample in samples),
                            '实际窗口尺寸不足五档或缺少 Qt 几何、字号、密度和避让区')
                row['status'] = '通过'
            except Exception as error:
                row.update(status='失败', reason=str(error))
                if name == 'install':
                    blocked = '缺少本包安装或原始设置证据'
            finally:
                save()
        save()
    statuses = [row['status'] for package in report['packages'].values() for row in package['steps'].values()]
    report['counts'] = {status: statuses.count(status) for status in sorted(set(statuses))}
    save()
    print(output / 'summary.json', report['counts'])
    return 1 if '失败' in statuses else (2 if live and '待手工' in statuses else 0)


if __name__ == '__main__':
    raise SystemExit(main())
