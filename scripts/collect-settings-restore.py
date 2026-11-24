#!/usr/bin/env python3
"""从 HAD-W32 主机导出生成设置恢复回执。"""
import argparse
import hashlib
import json
from pathlib import Path
import re


POLICY = {'接通电源，设备闲置时熄屏': '永不', '接通电源，设备闲置时睡眠': '永不',
          '电池供电，设备闲置时熄屏': '15分钟', '电池供电，设备闲置时睡眠': '30分钟'}
FILES = ('browser-experimental.json', 'browser-performance-options.json')


def policy(path):
    tree = json.loads(path.read_text())
    if 'attributes' not in tree:
        return {key: tree[key]['value'].replace(' ', '') for key in POLICY}
    rows = {}

    def visit(node):
        texts = [node['attributes'].get('text', '').replace(' ', '')]
        for child in node.get('children', []):
            texts.extend(visit(child))
        labels = [text for text in texts if text in POLICY]
        values = [text for text in texts if re.fullmatch(r'永不|[0-9]+(?:秒钟?|分钟|小时)', text)]
        if len(labels) == len(values) == 1:
            rows.setdefault(labels[0], set()).add(values[0])
        return texts

    texts = visit(tree)
    if any(texts.count(key) != 1 or len(rows.get(key, ())) != 1 for key in POLICY):
        raise ValueError('无法唯一配对四项电源策略与同行值')
    return {key: next(iter(rows[key])) for key in POLICY}


def match(pattern, text):
    values = re.findall(pattern, text, re.M)
    if len(values) != 1:
        raise ValueError(f'{pattern} 匹配 {len(values)} 项')
    return values[0]


def focus(path):
    text = path.read_text()
    window = match(r'^Focus window:[ 	]*([0-9]+)[ 	]*$', text)
    name = match(r'^([^ \t]+)[ 	]+[0-9]+[ 	]+[0-9]+[ 	]+' + window + r'[ 	]+[0-9]+\b', text)
    return dict(name=name, windowId=int(window))


def screen(path):
    text = path.read_text()
    return dict(state=match(r'^Current State: *([A-Z_]+)', text),
                lastOn=int(match(r'^Last Screen On: *([0-9]+)', text)),
                lastOff=int(match(r'^Last Screen Off: *([0-9]+)', text)))


def file_bytes(path):
    data = path.read_bytes()
    if not isinstance(json.loads(data), dict):
        raise ValueError('设置导出应为 JSON 对象')
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def audio(path):
    value = json.loads(path.read_text())
    for key, kind in [('route', str), ('deviceId', int), ('level', int), ('muted', bool)]:
        if type(value[key]) is not kind:
            raise ValueError(f'无效媒体字段 {key}')
    return {key: value[key] for key in ('route', 'deviceId', 'level', 'muted')}


def inventory(path):
    lines = path.read_text().splitlines()
    if not lines or lines[-1] != 'READ_OK' or any(re.search(r'\[Fail\]|permission denied|error:', line, re.I) for line in lines):
        raise ValueError('资源目录或转发列表回读未成功完成')
    return lines[:-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    for name in ('policy-before', 'policy-after', 'windows-before', 'windows-after', 'screen-before', 'screen-after',
                 'settings-before', 'settings-after', 'temp-list', 'forward-list'):
        parser.add_argument('--' + name, type=Path)
    parser.add_argument('--expected-window', help='约定交还的窗口名，默认与接管前相同')
    parser.add_argument('--temp-name', action='append', default=[], help='/data/local/tmp 下本轮创建的直接子项名，可重复')
    parser.add_argument('--port', type=int, action='append', default=[], help='本轮 TCP 转发端口，可重复')
    parser.add_argument('--media-dir', type=Path, action='append', help='各轮媒体回读目录，可重复')
    args = parser.parse_args()
    root = args.root
    checks = {}

    def check(name, paths, evaluate):
        item = checks[name] = dict(sources=[str(path) for path in paths])
        try:
            passed, detail = evaluate(*paths)
            item.update(status='pass' if passed else 'fail', detail=detail)
        except (OSError, KeyError, TypeError, AttributeError, ValueError) as error:
            item.update(status='unknown', reason=str(error))

    def compare(reader, accept=lambda before, after: before == after):
        def evaluate(first, last):
            if first.samefile(last):
                raise ValueError('前后回读指向同一文件')
            before, after = reader(first), reader(last)
            return accept(before, after), dict(before=before, after=after)
        return evaluate

    def model(path):
        value = json.loads(path.read_text())['model']
        return value == 'HAD-W32', value

    check('model', [root/'conditions.json'], model)
    check('powerPolicy', [args.policy_before or root/'power/settings-before.json', args.policy_after or root/'power/close-power.json'],
          compare(policy, lambda before, after: before == after == POLICY))
    check('foreground', [args.windows_before or root/'foreground-original.txt', args.windows_after or root/'power/close-windows.txt'],
          compare(focus, lambda before, after: after['name'] == (args.expected_window or before['name'])))
    check('finalScreenOff', [args.screen_before or root/'power/power-before.txt', args.screen_after or root/'power/close-power.txt'],
          compare(screen, lambda before, after: after['state'] in ('INACTIVE', 'STAND_BY', 'SLEEP', 'HIBERNATE')
                  and after['lastOff'] > max(before['lastOff'], after['lastOn'])))
    for name in FILES:
        check(name, [(args.settings_before or root/'settings-before-normal')/name,
                     (args.settings_after or root/'settings-after-normal')/name], compare(file_bytes))
    for index, folder in enumerate(args.media_dir or [root/'media']):
        check(f'media-{index + 1}', [folder/'original.json', folder/'restored.json'], compare(audio))

    def temp_files(path):
        listing = inventory(path)
        if not args.temp_name or any(name in ('', '.', '..') or '/' in name for name in args.temp_name):
            raise ValueError('需要本轮实际临时文件或目录名')
        remaining = sorted(set(args.temp_name).intersection(listing))
        return not remaining, dict(expectedAbsent=args.temp_name, remaining=remaining)

    def forwards(path):
        listing = inventory(path)
        if not args.port or any(not 0 < port < 65536 for port in args.port):
            raise ValueError('需要本轮实际转发端口')
        tokens = set(re.findall(r'tcp:([0-9]+)\b', ' '.join(listing)))
        remaining = [port for port in args.port if str(port) in tokens]
        return not remaining, dict(expectedAbsent=args.port, remaining=remaining)

    check('temporaryFiles', [args.temp_list or root/'close-tmp.txt'], temp_files)
    check('temporaryForwards', [args.forward_list or root/'close-forwards.txt'], forwards)
    passed = all(item['status'] == 'pass' for item in checks.values())
    print(json.dumps(dict(passed=passed, expectedWindow=args.expected_window, checks=checks), ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
