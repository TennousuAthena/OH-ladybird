# #69 持机者历史可达性与设备身份

系统设置“关于本机”留有可复核的硬件序列号。原始控件树在 `build/accept-closeout-11/fixed-brightness/settings-entry.json` 第 1 行，唯一控件 `AboutDevice.version_info_group.serial_number.result` 的 `text` 与 `originalText` 相等，相邻标题为“序列号”。按 UTF-8 对控件值直接取 SHA-256，不追加换行。下方复算命令仅访问主机文件。

**结论**　存在可用的历史单机标识。系统序列号指纹为 `0ff5d3482c0aa0ca4aee26c8aa470ebb225a4f50d98486c81c4c83a96e4159fc`。2026-11-17 的 USB 连接键与该字段逐字一致。它可作为认回设备的历史基准。现有断连回执没有返回设备身份，不能据此绑定任何当前网络端点。下列时间均为香港时间。

| 身份原件（仓库相对路径） | 行与字段 | 完整文件 SHA-256 |
|---|---|---|
| build/accept-closeout-11/fixed-brightness/settings-entry.json | 1，系统设置控件树的序列号结果 | ca290e28630d1e3b1902e7f83ec3d88f2a40a45943850e0affeb6318177bf255 |
| build/maintenance-20261117/hdc-targets.txt | 2，USB Connected 行第一列 | 06882c1507cdf5a5837ee60b134e8e7f0df65f1b12da5e17e13971b054b5bc71 |
| build/pc-20261117-0206/identity.json | 2–9，时间、target、USB、型号回读 | a8bdb5306b02ccc4a0ad91233f9385ddea56b25713351fba8fba88d84b2db16b |

## 最近一次成功回读

以下简写路径以 `build/acceptance-24-holder/resume40/` 为根。持机者记录的最后一次完整成功回读从 **2026-11-26 00:22:29.902564 到 00:22:32.284461**。设备电池服务自身的时间为 00:22:30.456。00:27 的交接记录仅核对主机轮询进程。首次失败观测为 00:57:30；两次观测之间的实际断连时刻未知。

| 原件 | 行与内容 | 完整文件 SHA-256 |
|---|---|---|
| power43/status.json | 170–185，开始、原件目录、结束 epoch | aabaabe5941850405d0c48fe40c39d72adc8ac6cecd479797a1717f84b74c575 |
| power43/1795623749902/battery.txt | 6、11，服务时间、pluggedType 0 | dec4a4be0cc41313917f03e4a3b8c0247389f153e906031cc3a5f36e9243a754 |
| power43/1795623749902/power.txt | 7、11，INACTIVE 与上次熄屏时间 | 64ad766c55460e650d2daee4cca9ea38e77a1e23c20ea6f365b8733b51c94280 |
| power43/1795623749902/windows.txt | 82，焦点窗口 18 | 730bcfac165d3de9b07e0f619bf5236d32caaba3ad656408d9f15feb36f20b43 |
| return44/receipt.md | 3、5，现场回读与随后主机交接 | ceabf24601dc103b6b5612e38badcfad2b63c1e7091fd417c7d97dd64e428299 |

## 连续失败原件

截至 2026-11-26 06:57:31 轮次，连续 **13 轮，22 份错误输出**。每份第 1 行均为 `[Fail][E001005] Device not found or connected`。它表明轮询当时无法通过所选目标取得响应；原因和设备当前电源状态未由这些回执确定。

| 批次 | 主机轮次时间（11 月 26 日） | 原件位置与完整文件 SHA-256 |
|---|---|---|
| power47，9 轮，各两份 | 00:57:30、01:27:30、01:57:30、02:27:30、02:57:30、03:27:30、03:57:30、04:27:31、04:57:31 | 每轮目录为 power47/20261126-HHMMSS/，BatteryService.txt、PowerManagerService.txt 均为 9d9106989ff933feaf82414cff73d9e4539168f2d690b7ebd24b0a14cfa47fea；第 2 行 exitCode= 0，服务正文缺失 |
| power64，4 轮，各一份 | 05:27:31、05:57:31、06:27:31、06:57:31 | power64/{1795642051,1795643851,1795645651,1795647451}/hidumper.txt 均为 3e489d6a1cd9d1367a7a088591678ca5400f514141b8062426c38932a4574e94 |

power64 同名 epoch.json 第 6–13 行依次记录 ready=false、deviceReads 1 至 4、sample=null。轮次时间取自归档目录；错误正文没有设备时间。交接原件 `docs/evidence/had-w32-holder64-handoff.json` 第 7–12、22–31 行记录 1800 秒调度、旧目标地址、接管时读取次数为零（SHA-256 `6cdf5a5b6c40198ec80be3a8f721321e72d3733c57ae216ece0f6e84a1456b24`）。

## 离线复算

从仓库根目录运行。输出序列号指纹、成功回读时间，以及逐份错误原件的路径和指纹。

```python
# python3 - （将本代码块作为标准输入）
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path

root = Path('build/acceptance-24-holder/resume40')
read = lambda p: json.loads(p.read_bytes())
tree = read(Path('build/accept-closeout-11/fixed-brightness/settings-entry.json'))
def attributes(node):
    yield node['attributes']
    for child in node.get('children', []):
        yield from attributes(child)
serial_node, = (a for a in attributes(tree) if a.get('id') == 'AboutDevice.version_info_group.serial_number.result')
serial = serial_node['text']
assert serial and serial == serial_node['originalText']
usb, = (line.split()[0] for line in Path('build/maintenance-20261117/hdc-targets.txt').read_text().splitlines() if line.split()[1:3] == ['USB', 'Connected'])
assert serial == usb == read(Path('build/pc-20261117-0206/identity.json'))['target']
print('serial SHA-256', sha256(serial.encode()).hexdigest())
zone = timezone(timedelta(hours=8))
latest = read(root/'power43/status.json')['latest']
for key in ('start','end'):
    print(key, datetime.fromtimestamp(latest[key], zone).isoformat())
old = [root/'power47'/('20261126-'+t)/f for t in '005730 012730 015730 022730 025730 032730 035730 042731 045731'.split() for f in ('BatteryService.txt','PowerManagerService.txt')]
new = [root/'power64'/str(1795642051+1800*i)/'hidumper.txt' for i in range(4)]
for i,p in enumerate(new, 1):
    status = read(p.parent.with_suffix('.json'))
    assert status['deviceReads'] == i and status['ready'] is False and status['sample'] is None
    print(datetime.fromtimestamp(int(p.parent.name), zone).isoformat())
for p in old+new:
    data = p.read_bytes()
    assert data.splitlines()[0] == b'[Fail][E001005] Device not found or connected'
    digest = sha256(data).hexdigest()
    assert digest == ('9d9106989ff933feaf82414cff73d9e4539168f2d690b7ebd24b0a14cfa47fea' if p in old else '3e489d6a1cd9d1367a7a088591678ca5400f514141b8062426c38932a4574e94')
    print(digest, p)
```
