# 窗口亮屏与前后台验收

在仓库根目录运行。主机需 Python 3、ffmpeg（libvpx 和 libopus）。设备模式需已安装的统一构建、可调试的 ARM64 设备或 ARM64 模拟器、API 21 或更新版本的 GameControllerKit 和明确的 HDC 目标。让 Ladybird 处于可通过 QAbility 启动参数打开测试页的状态，解锁屏幕，拔掉或断开手柄。运行期间保持该窗口独占交互。

	python3 scripts/window-acceptance/run.py --device "$DEVICE_KEY" --output build/window-device-01

每次指定新的证据目录。可用 `--hdc`、`--native` 指定 HDC 和 OHOS SDK native 目录。脚本复用仓库的回环服务器，用随机端口反向转发本轮页面和静音视频，点击播放、回桌面、返回同一窗口并暂停。它临时推送只读手柄计数探针，结束时清理探针及本轮转发。测试页留在前台。应用会按自己的浏览历史策略处理这次访问。

| 检查项 | 通过条件 |
| --- | --- |
| 来源与播放 | 四份随机阶段回执来自同源回环页面，同一文档且均为 secure context。带静音音轨的 VP8/Opus 视频产生画面尺寸并推进播放时间。记录 `navigator.wakeLock` 是否存在；0041 走媒体亮屏路径。 |
| 前后台与系统锁 | 首次焦点窗口行属于 Ladybird PID。依次检查该 WinId 的 SCREEN 锁在播放前、播放、后台、返回、暂停后为关、开、关、开、关。后台焦点属于其他进程，返回时 PID 和窗口号一致。页面事件为 visible → hidden → visible。 |
| 权限 | 安装包权限列表不含 `ohos.permission.MICROPHONE`，安全上下文内查询麦克风权限得到 denied。仅查询授权状态；录音请求的错误映射另见 0049 验收。 |
| 无手柄 | GameControllerKit 成功枚举到零台设备，页面四个阶段的 `getGamepads()` 均有零个非空槽位。缺少接口、探针无权限或枚举失败均不能通过。 |

`summary.json` 记录运行模式、页面字段、阶段判定和错误。设备另存各阶段的窗口与电源原始 dump。锁名必须精确等于 `windowLock_<WinId>`；代持锁的系统服务可以有不同 PID。系统锁表缺行、截断和未知目标状态均报错。退出码 0 表示所选模式全部通过，1 表示运行或判定失败。

## 主机复验

主机模式需完整版 Chromium 或 Chrome for Testing 和 Python 包 `websockets`（提供 `websockets.sync.client`）。使用临时浏览器配置，针对本轮来源设置麦克风拒绝，通过切换两个真实标签页采集可见性。headless shell 在此环境下切换目标不会产生所需的可见性事件。

	python3 scripts/window-acceptance/test_evidence.py
	python3 scripts/window-acceptance/run.py --host "$CHROMIUM" --output build/window-host-01

主机通过覆盖页面与回执路径。单元测试另用合成系统输出覆盖同号前缀、不同锁类型、禁用锁、缺行和后台失败后的恢复清理。真机系统锁、实际包权限和 GameControllerKit 计数以设备模式的报告为准。

## 2in1 标题栏与精确恢复

主代理可用 --wake plain 保存不带位置参数的唤回结果，或用 --wake positioned 保存指定原矩形的结果。--system-settings 使用系统设置原生最小化按钮做同机对照。reactivated 为纠偏前的截图及窗口状态。[HAD-W32 复测命令与包对照](../../docs/had-appearance-titlebar.md)

API 26 的 2in1 模拟器实测中，窗口 91 从 2280×1710 最大化到 3120×1955，还原后最小化时 Z 序降至 −1。唤回后人为引入 75 px 纵向偏移，采集器将同一 PID 13610 的窗口拖回初始矩形 [0, 0, 2280, 1710]。目录内有六个状态的完整截图和窗口表。[模拟器记录](../../docs/evidence/2in1-cold-start-titlebar/titlebar/summary.json)

将 Ladybird 自由窗口置于前台后运行 `python3 scripts/window-acceptance/titlebar.py --device "$DEVICE" --output-dir "$NEW_EVIDENCE_DIR"`。需要 Python 3、Pillow 和 HDC。输出目录须为新目录。

采集器从系统窗口表取得焦点、主 PID、窗口 ID 和像素矩形，在截图中辨认 Qt 的最小化、最大化／还原和关闭图标，仅点击前两种。最小化后以初始矩形调用 `aa start --wl/--wt/--ww/--wh` 唤回原窗口。若同一自由窗口只有位置发生偏移，保留偏移截图及窗口表，再从标题栏空白区按坐标差反向拖回。最终截图前后均须满足初始 PID、窗口 ID、焦点、模式和完整矩形；缺项则以非零状态退出。
