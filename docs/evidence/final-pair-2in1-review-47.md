# 最终双包在 2in1 模拟器的功能回执复核

**后续复核（第 49、51 批）。** 下表保留第 47 批首轮。随后双包通过 JIT 权限拒绝与恢复、同名下载和选文件，GPU 版通过基础中文输入。内存轮点击取样确认同文档、滚动位置和像素，Home 可见性链仍缺回执。双包另存为在系统保存器确认后报 rename 错误，公共文件均为 0 字节。网页亮屏锁在两包的最小化和标签切换场景共四项通过，系统实际持续亮屏仍未证实。[第 49 批功能矩阵](../emulator-functional-49.md) · [第 51 批亮屏锁矩阵](../emulator-functional-51.md)

2026-11-26，主机只读核对 `build/emulator-functional-47/`。下列路径相对此目录。`ready.json` 记录型号 emulator、类型 2in1；`identity.json` 记录回环目标 127.0.0.1:15285。普通、GPU 两份安装输入重算 SHA-256，分别与交付页的 `8efa6cab…`、`2b89d444…` 相符。两份 `install.log` 均有覆盖安装成功回执。

| 专项 | 普通版与 GPU 版的实测 | 判定依据 |
| --- | --- | --- |
| 标题栏 | 两版通过。普通版 PID 4363／窗 77，GPU 版 PID 7147／窗 82。每版都在同一窗完成最大化、还原、最小化、重新激活。 | `{normal,gpu}/window/` 六阶段的窗口转储、截图和 summary。最小化时 Z 序为 −1，重新激活后目标窗重新获焦。 |
| 网页亮屏锁 | 两版均在同一文档取得网页锁，随后释放 1 次。申请时两份 PowerManager 转储均为 SCREEN 0；切后台后没有 returned 页面回执，系统锁与返回后重新申请未通过。 | `{normal,gpu}/wake/` 的三份 runId 页面原件与 summary 逐项一致；系统侧见 `acquired-power.txt`。此轮使用网页锁测试页。 |
| 定向内存告警 | 普通版 PID 3980、GPU 版 PID 6278 均取得 ready 与匹配像素，并记录 level 0 cache trim 派发。告警前后进程组 PSS 分别为 467798→460272、486909→478212 KiB。每版一次，均缺页面返回回执。 | `{normal,gpu}/memory/summary.json` 和各自的 `pss-before/`、`pss-afterNotice/`。数值仅覆盖模拟器该次采样，内存恢复整项未通过。 |
| JIT | 两包签名均无受限授权。读取原始设置时缺 `browser-experimental.json`，首轮止于确认框之前。两版第二次均已打开菜单，随后在 settings-off 阶段未能唯一识别「JavaScript即时编译」。 | `{normal,gpu}/jit/signing.json`、`jit.log`、`jit2.log` 和 `jit2/off-clicks.json`。缺同包确认、重启后的实际状态及恢复回执。 |
| 下载、选文件与权限 | 两包均读到相机、麦克风和两种定位权限未声明。专用 Download 子目录创建失败，网页回执、下载结果和动作列表均空。 | `{normal,gpu}/files.json`。网页权限拒绝、选择与下载字节均未证实。 |
| GPU 中文输入 | 测试页与脚本请求均返回 HTTP 200，最后一次 OCR 可见「中文输入验收」。采集器未能在焦点窗核实本轮 URL，未取得组合提交与输入值。普通版未排此项。 | `suites.log`、`gpu/ime.log`、`gpu/ime/launch-7.json`。 |

以上是 2in1 模拟器专项。HAD-W32 的双包功能主回归另按 44 项计数，普通版中文输入通过，GPU 版仍缺真机组合输入回执。[HAD-W32 分项原件](../delivery-d8ecca134.md#43-未过功能项的归档复核)
