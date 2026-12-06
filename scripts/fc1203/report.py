#!/usr/bin/env python3
"""Render an acceptance evidence directory into the report template sections."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()

    directory = args.evidence_dir
    acceptance = {}
    acceptance_path = directory / 'acceptance.json'
    if acceptance_path.exists():
        acceptance = json.loads(acceptance_path.read_text())
    steps = []
    steps_path = directory / 'steps.json'
    if steps_path.exists():
        steps = json.loads(steps_path.read_text())

    lines = []
    lines.append(f"# 验收结果：{directory.name}")
    lines.append('')
    lines.append(f"- 设备：{acceptance.get('device', '?')}（{acceptance.get('deviceType', '?')} / {acceptance.get('model', '?')}）")
    lines.append(f"- HAP：{acceptance.get('hap') or '（未重新安装）'}")
    if acceptance.get('hapSha256'):
        lines.append(f"- SHA-256：`{acceptance['hapSha256']}`")
    lines.append(f"- 权限声明：{acceptance.get('reqPermissions')}")
    lines.append('')
    lines.append('## 检查结果')
    lines.append('')
    for item in acceptance.get('checks', []):
        detail = json.dumps(item.get('detail'), ensure_ascii=False) if item.get('detail') is not None else ''
        lines.append(f"- [{'x' if item['status'] == 'PASS' else ' '}] **{item['name']}** {detail[:240]}")
    lines.append('')
    lines.append('## 步骤证据')
    lines.append('')
    for step in steps:
        payload = json.dumps({k: v for k, v in step.items() if k not in ('name', 'at')}, ensure_ascii=False)
        lines.append(f"- `{step.get('at', '')}` **{step.get('name', '?')}** {payload[:220]}")
    lines.append('')
    files = sorted(p.name for p in directory.glob('*.png'))
    if files:
        lines.append('## 截图')
        lines.append('')
        for name in files:
            lines.append(f"- `{name}`")
    output = '\n'.join(lines) + '\n'
    if args.output:
        args.output.write_text(output)
    else:
        print(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
