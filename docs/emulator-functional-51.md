# 最终双包在二合一模拟器上的 Screen Wake Lock 验收

2026-11-26，API 26 的 `Ladybird_2in1_26`，目标 `127.0.0.1:15285`。最小化使用 Qt 标题栏横线，唤回使用原窗口矩形。标签场景先打开另一张无媒体页面，再在探针页申请锁、点另一标签、点回探针页。每个场景重新安装对应的签名 HAP，独立生成 runId。包身份、安装回执与进程启动报告分别见包内 `identity.json`、各场景的 `install.json` 和 `loader.json`。

| 操作 | 普通包模拟器 | GPU 包模拟器 | HAD-W32 真机 |
|---|---|---|---|
| 最小化 → 唤回 | 网页通过。窗口 93 → 焦点 7 → 原窗 93 | 网页通过。窗口 87 → 焦点 7 → 原窗 87 | 本轮未测 |
| 切换标签 → 切回 | 网页通过，前后为同一窗口 | 网页通过，前后为同一窗口 | 本轮未测 |
| Home 失焦（沿用 #49） | 焦点转移，网页回执仅见 visible | 焦点转移，网页回执仅见 visible | 本轮未测 |
| 系统保持亮屏 | 四个新场景中属于普通包的两项，申请后、离开、返回均无活动 SCREEN 锁 | GPU 包两项的三个时点也均为零 | 本轮未测 |

普通 HAP SHA-256 为 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`。GPU HAP SHA-256 为 `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27`。

## 网页与系统证据

W3C 固定版本是 2026 年 11 月 24 日的 *Screen Wake Lock API* 工作草案。§11.3 要求文档进入 hidden 时释放该文档活动的 screen 锁。本探针在离开后首次重新可见时由页面调用 `request('screen')`。见 [W3C 工作草案 §11.3](https://www.w3.org/TR/2026/WD-screen-wake-lock-20261124/#handling-document-loss-of-visibility)。

四份 `events.json` 均保留旧、新 sentinel 各自的引用和同一 documentId 的连续序号。最小化轮次的旧对象在第 4 条记录触发 release，此时 visibility 为 hidden、oldReleased 为 true、cleaning 为 false。第 8 条取得新对象，sameObject 为 false。标签轮次的预备开页动作发生在申请前，验收只取 old-acquired 之后的事件。最后真实点击清理按钮才写入 cleanup-start，随后新对象的 release 单列。

`acquired`、`away`、`returned` 三组原图、WindowManager 转储与 PowerManager 锁表可分别回查。最小化时原窗口 Z 值降至 −1；切标签时窗口保持聚焦，离开画面可读到 `Peer marker`，返回后由真实点击产生同文档 sample。系统锁表按窗口 ID 匹配活动的 `SCREEN windowLock_<id>`。三个时点均未观测到系统亮屏锁，实际持续亮屏效果未证实。

#49 的 Home 基线保留在原有精简包的两份 `wake2/summary.json` 中。页面取得过 sentinel，Home 后无 hidden 回执，最后显式清理才观察到一次释放。该基线无法判定隐藏时的自动释放。[#49 矩阵与原件](emulator-functional-49.md)

两个版本切标签均在序号 6 记录旧对象释放，序号 10 取得新对象，序号 12 才开始清理。普通版窗口为 97，GPU 版为 85。早期采集遇到 OCR 将清理按钮读成 Finisn、标签文字与旁边图标合并，以及切页后抓到上一帧。完整验收轮次取自 `build/emulator-functional-51/{normal-minimize-repeat,normal-tabs-verified,gpu-minimize-final,gpu-tabs-final}`；每个结论使用一次完整运行的原件。

2026-11-26 01:41:59（香港时间）交还模拟器。关机前浏览器 PID 为空，转发列表为空，两份设置文件均与 #49 的缺失基线一致，最后安装普通包。关机后库存 8 个实例均停止，15285 无监听，模拟器启动进程为空。见 `pre-stop.json`、`after.json` 和 `release.json`。

[独立原件包](evidence/emulator-functional-51.tar.gz) 共 1,578,860 字节，SHA-256 为 `4705c09597261a84ee67fa245d98b1923ca3665e8ecab6b4171aa246991d56db`，含 12 张原始截图。主机完整执行目录保留其他时点的截图和未完成轮次。

## 主机离线复核

在仓库根目录执行下列命令。回放仅使用 Python 标准库，核对包身份、事件顺序、清理边界、同文档标识、窗口和系统锁表。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-functional-51.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null && python3 replay.py)
~~~
