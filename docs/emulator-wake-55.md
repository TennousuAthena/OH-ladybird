# 修订双包亮屏锁实测

2026-11-26 在 API 26 二合一模拟器 Ladybird_2in1_26（127.0.0.1:15285）实测。普通 HAP SHA-256 为 e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520，GPU 为 96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957。以下仅列模拟器。真机需持机者单独验收。

| 包 | 操作 | UI PID / 窗口 ID | 初始 → 申请 → 隐藏 → 返回并新申请 → 收尾 |
| --- | --- | --- | --- |
| 普通 | 切换标签、切回、关闭持锁标签 | 3199 / 72 | 0 → 1 → 0 → 1 → 0 |
| 普通 | 最小化、唤回、从持锁页导航 | 4137 / 77 | 0 → 1 → 0 → 1 → 0 |
| GPU | 切换标签、切回、关闭持锁标签 | 10616 / 103 | 0 → 1 → 0 → 1 → 0 |
| GPU | 最小化、唤回、从持锁页导航 | 11687 / 107 | 0 → 1 → 0 → 1 → 0 |

表中 1 表示 PowerManagerService 原始锁表中本窗口的 SCREEN 记录处于活动状态。四次分别按完整窗口号匹配系统代持的锁，五个采样点保持同一 UI PID 和窗口。每次隐藏后，同一 documentId 的旧 sentinel 都收到 release，当时未进入清理。返回时页面重新 request，取得与旧对象不同的新 sentinel。关页前的页面采样或导航前的事件均记录新对象仍持锁；导航目的页另以新 documentId 回报已到达。

普通包第一次关页后显示相邻的 Welcome 页，保留了 Peer 标签。初版采集器只接受 Peer 页进入前台，在此步退出。原始截图中 Probe 标签已消失，原窗口仍在前台，锁表已恢复。下列离线入口同时核对这组原图 OCR、页面事件与锁表，可复核四行结果。旧包的网页及系统表现见 [#51](emulator-functional-51.md)，同平台的原生正对照见 [#53](emulator-wake-control-53.md)。

[原始事件、原始锁表、窗口与收尾截图](evidence/emulator-wake-55.tar.gz) 共 1,120,250 字节，SHA-256 为 0fadcfc00055736755ca3fdd43cc92f5627bb3c4bb4dbdcd9a212478ffb8efca。完整未裁剪工作目录为 build/verified-57-run。在仓库根目录运行以下命令，四行末尾均应为 0 1 0 1 0。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-wake-55.tar.gz -C "$d" && python3 scripts/window-acceptance/replay-emulator-wake-55.py "$d"
~~~
