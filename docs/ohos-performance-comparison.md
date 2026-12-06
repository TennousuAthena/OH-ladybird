# HAD-W32 浏览器性能对照方法

## 七星浏览器 GPU 包对系统浏览器（2026-11-30）

同一台 HAD-W32，七星浏览器 GPU 包（默认设置：GPU 加速开启，JIT 关闭）对系统浏览器 HuaweiBrowser 6.11.2.300（ArkWeb 7.0.0.109）。两侧窗口均为 3120×2080，DPR 1.9，CSS 视口 1641×1010 和 1643×964；交流供电，电池 28–29°C。两侧交替先后，各 5 对，全部有效。

| 项目 | 七星浏览器 | 系统浏览器 | 逐对比值中位数（范围） |
|---|---|---|---|
| 程序化滚动呈现帧率（修复后 `c17f36c0…`） | 58.3 FPS（57.3–58.7） | 118.6 FPS（118.0–118.7） | 0.492（0.483–0.494） |
| 滚动帧间隔 P50 / P95（修复后） | 16.7 / 16.8 ms | 8.3 / 8.6 ms | — |
| 程序化滚动呈现帧率（修复前 `56add172…`） | 32.7 FPS（30.3–36.0） | 118.7 FPS（118.0–118.7） | 0.275（0.256–0.303） |
| 屏幕刷新率 | 60 Hz | 120 Hz | — |
| 网页 rAF 间隔 P95 | 16.7 ms | 8.4 ms | — |
| Speedometer 3.1 总分（`56add172…`） | 3.95（3.92–3.97） | 12.0（11.8–12.3） | 0.331（0.319–0.335） |

- 滚动用 `probes/browser/scroll-comparison.html`：真实点击后网页逐帧 `scrollTo` 共 210 帧，按浏览器网页表面（七星为 `Surface`，系统为 `RosenWeb`）统计第 30 至 210 帧之间系统实际呈现的帧。修复前七星浏览器只呈现约一半帧，原因是页面上方恢复会话卡片的阴影每帧重新模糊，以及绘图进程常在低频核上运行；修复后在 60 Hz 下基本每次刷新都出帧，剩下的差距来自刷新率。系统按应用包名把七星浏览器限在 60 Hz，系统浏览器跑在 120 Hz。排查过程、改动和 120 Hz 试验见[滚动丢帧排查与修复](scroll-shadow-qos-1130.md)。
- Speedometer 只测了修复前的包；这次的改动不涉及 JavaScript 引擎。
- Speedometer 用锁定的 WebKit 5343d7f4 版本（tree f67a67ef），默认 10 次迭代，载入后自动开始并回传成绩。七星浏览器每轮约 112 s，系统浏览器约 71 s。七星浏览器的 JavaScript 仍走解释器；与 0047 的 3.89 相比基本持平。系统浏览器同期从 6.1.9.351 升级，由 11.30 升到 12.0。
- 七星浏览器每臂先强制结束再冷启动，加载器回执须显示 GPU 绘制和图像共享生效，设置文件前后逐字节相同。系统浏览器沿用同一进程，每臂在已最大化的原窗口里新开标签，测完只用 Ctrl+W 关闭显示本轮编号的标签；窗口集合、PID 和矩形每臂核对不变。测试前系统浏览器未运行，恢复的唯一窗口含一个旧测试标签；结束时窗口已还原为原来的浮动尺寸，随后退出。
- 脚本与原件：`build/manual-1130/sys_compare.py`，修复前 `build/manual-1130/sys-scroll-5/`，修复后 `build/manual-1130/qos-sys-scroll-5/`，Speedometer `build/manual-1130/sys-speedo-5b/`（均未纳入版本控制）。首次 Speedometer 批次中，本地服务器没有为目录地址 `resources/perf.webkit.org/public/v3/` 返回 `index.html`，七星浏览器那一轮卡住，整批作废；修复后重跑。

## release58 最终双包的 HAD-W32 性能状态（2026-11-26）

最大已知差距是滚动和 Speedometer。HAD-W32 上，历史 0047 与系统浏览器各五对的滚动中位数为 43.87 / 113.20 FPS，帧间隔 P95 为 49.336 / 8.665 ms，Speedometer 3.1 总分中位数为 3.89 / 11.30。release58 目前能确认的只有构建级优化（Release、ThinLTO、Rust release），尚无实测收益。判断收益还需要在同一真机上将普通 release58 与 0047 配对；与系统浏览器的对照另行报告。[历史五对原表](final-performance-report.md) · [最终包构建核查](release58-build-member-audit.md)

| 项目 | 普通 a5a85388 | GPU aaa8fc85 |
| --- | --- | --- |
| 冷启动首帧（五次） | 待测 | 待测 |
| Go 暖导航（五对） | 待测 | 待测 |
| 其余镜像页、滚动 FPS/P95、Speedometer、0047 对照、JetStream 子集、静音视频及 OHAudio | 待测 | 待测 |
| MotionMark | 空缺，共享系统浏览器进程的六个用户窗口须保留 | 同左 |

设备锁屏期间未执行真机续跑。模拟器工作负载的 CPU 采样和绘制时序单列于[线下热点调查](release58-emulator-profile-64.md)。下列分代数据保留原包身份。最终包 SHA-256 和短复核步骤见[交付表](delivery-d8ecca134.md)与[真机续跑手册](device-rerun-47.md)。

**模拟器相对值，不得与真机或系统浏览器比较。** 关闭周期 PNG 后，两包各跑两轮，四个滚动窗口的页面 rAF P95 均约 16.67 ms，窗口呈现栅栏间隔 P95 为 31.07–37.09 ms。调优候选按以下顺序复核，效果均待 A/B 验证。

| 优先级 | 采样指向与修法草案 | 预期改善与风险 |
| --- | --- | --- |
| 1 | 滚动期间两包 Qt 主线程的 CPU 时间最高，其次为 Compositor。先关联拷贝、填充样本与具体提交的区域，只尝试省去已证实重复的搬运。 | 目标是降低主线程 CPU 和呈现间隔 P95。脏区失效判断有误会留下旧像素，须核对滚动、遮挡恢复和密度变化。 |
| 2 | React 图表缩放与 Todo 批量完成耗时集中在同步步骤。先将 WebContent 采样定位到具体操作，再判断是否能复用几何或属性查询。 | 目标是缩短同步步骤耗时。缓存须遵守 DOM 修改、样式失效及脚本同步读取的时序。 |
| 3 | News 导航与 React 平移的异步步骤较长。先将唤醒、提交与呈现对齐，只在确认存在冗余唤醒时试做合并。 | 目标是缩短交互到显示的等待。合并窗口过长可能增加输入延迟或错过一帧。 |

当前样本支持上述排查顺序，尚未确认哪次拷贝、查询或唤醒可安全删除。本轮未制作候选产品补丁。[逐包叶地址与样本覆盖](release58-hiperf-64.md)

## 中间双包 HAD-W32 性能状态（2026-11-26）

新普通包（`e36939d1`）和新 GPU 包（`96dad9bc`）的全部真机性能格当前均为空。短复核先测冷启动首帧与 Go 暖导航，两项均待测。空格表示尚无绑定该包 SHA 的真机结果。

| HAD-W32 测项 | 新普通 | 新 GPU |
| --- | --- | --- |
| 冷启动首帧（短复核） | | |
| Go 暖导航（短复核） | | |
| 其余真机性能项 | | |

新旧完整 SHA、源码和 HAP 路径见[交付身份表](delivery-d8ecca134.md#新旧签名双包身份2026-11-26)。下文保留旧包及 0047 的原始归属、数值和限制。

## 最终包内存告警单次采样（11 月 25 日）

两版均在测试页可见、像素匹配时按进程采样。下表为可归属的 8 个进程的 PSS 之和；每格只有一次观测。日志记录两版均收到 level 0 并分派缓存清理。告警后缺少新页面回执，故页面恢复仍待验证。

| 最终包 SHA-256 前缀 | 告警前 KiB | 告警后 KiB | 差值 KiB |
| --- | ---: | ---: | ---: |
| 普通 8efa6cab | 602250 | 602348 | +98 |
| GPU 2b89d444 | 618522 | 618624 | +102 |

原件位于 `build/acceptance-24-holder/live/functional/{normal,gpu}/memory/summary.json`。各次采样历时 1.856–2.262 秒。另在三页暖导航中取得最终普通包与系统各五次同轮 PSS。系统进程组多含原六窗，两侧不可直接比较。最终包与 0047 尚缺五对同条件 PSS。

最终包对系统浏览器、最终包对 0047 的离线验收见[汇总命令与采集索引格式](final-performance-report.md)。

无线 HDC 已通过 bm dump -a 查实系统浏览器为 com.huawei.hmos.browser，Ladybird 为 moe.kiwi.ladybird。原始包名记录在 build/upstream-device-browser-bundles.txt。下文分别给出测量协议、0047 历史基线及最终包各项实收结果。

同一台设备在充电保活、相同亮度、系统字号、刷新率和窗口尺寸下测试，记录版本、构建 SHA、GPU 开关、电源、温度和自由窗口几何。每对浏览器交替运行，交替改变先后顺序；每项至少五对有效样本。每条结果包含 runId、原始值、单位、证据文件和失败原因。报告中位数、最小和最大值，同时列启动失败、超时和测试无效的数量。两边保留原有数据；另记测试 URL、缓存、Cookie 和下载痕迹。

| 测项 | 计时边界与采样 |
| --- | --- |
| 冷启动 | 两包分别确认 UI 及专属子进程已退出。从发起启动到系统记录首个应用帧，再到本地页面首次处理测试输入并回显 runId。启动回归每包十次。系统共享服务的初始状态随条目保存。 |
| 加载 | Mac 以 hdc rport 提供同源镜像和本地固定资源，两个浏览器采集 PerformanceNavigationTiming 的导航、响应、DOMContentLoaded 和 loadEventEnd。外网常用站点单列，以相同入口采集 Navigation Timing，记录缓存、重定向和网络条件。 |
| 滚动 | 用相同 uitest 手势、位置、距离及速度滚动同一页。系统侧采集 RenderService/HiTrace，按窗口 surface 和刷新周期计算实际呈现间隔、丢失周期及卡顿占比。rAF 脚本间隔仅作辅助。 |
| 内存 | 同一页面和标签数，在交互后固定时刻采集进程树 PSS，包含页面、网络、媒体、GPU 及应用自有其他服务，保存 PID 与归属依据。系统共享进程无法归属的部分单列。 |
| 脚本和图形 | 本地锁定版本及内容哈希的 Speedometer 3、JetStream 2、MotionMark，逐轮保留分项和总分。WebGL 分别测绘制、读回、版本和错误。 |
| 媒体 | 两款浏览器使用相同分辨率、编解码器、帧率、时长与片段哈希。播放前记录媒体音量、静音状态和输出路由，设置媒体音量为零或静音并回读。播放中保留音轨，记录系统音频流、回调和采样帧数、实际播放时间、解码器、总帧、丢帧及各 PID 的 CPU 时间。切换路由后重新核实静音。结束或中断均恢复原值并回读，写入恢复回执。无法验证静音时延后媒体测试。 |

按基线中最大的三至五个可重复差距选择剖析项。每次改动记录开关、对应调用路径及样本；原条件重测系统浏览器、优化前和优化后版本，同时复跑显示、输入与前后台回归。现有旧包的 GPU 时间线只用于校准采集工具。

## 本地基准资源

测量批次开启前保存亮度开关与数值，固定后回读。批次退出时恢复并回读自动亮度和原先的前台。每次计划关闭浏览器时先保存 PID、窗口 ID 和 Last Refresh，确认进程与窗口消失后，连续四秒读数稳定才建立下一段基线。退出阶段一次活动变化连同前后读数记入 prior-exit/settled.json 或 suite-exit/settled.json。没有原窗口、出现第二次变化、稳定后再前进，均中止该轮。套件运行期间仍严格比较输入后的基线。15:34 的中断发生在运行中，缺少可归属的退出回执，该轮保持无效。主机复现入口为 python3 scripts/media-measure/test_exit_conditions.py。

### 2026-11-25 同机五对实测

同一台 HAD-W32、同一份含 200 行 DOM 的本地页面。每次计时前确认前台外窗均为 3120×2080 物理像素。系统浏览器版本为 6.1.9.351，Ladybird 为含输入法修复 0045 的普通候选包。各格为中位数（最小值–最大值）。

| 指标 | Ladybird | 系统浏览器 |
| --- | ---: | ---: |
| loadEventEnd，ms | 135.21（127.60–156.64） | 388.15（382.39–398.67） |
| DOMContentLoaded 结束，ms | 26.83（23.02–45.25） | 104.12（102.49–113.51） |
| 可归属进程 PSS，KiB | 586995（573691–592125） | 1392495（1361468–1400778） |

系统浏览器保留原有标签和渲染进程，PSS 是测试现场的总量。两端网页视口分别为 1641×977 和 1643×964。屏幕亮度档位为 2。逐轮读数及 PID 归属见 build/accept-final-d8ecca134-device/navigation-0045-same-window。hostReceiptMs 包含引导页操作，不能用于推算首帧。此处结论仅适用于该本地页面。

本地加载页 navigation-comparison.html 使用 Navigation Timing，并在首次真实输入被处理时记录同一页面时间轴。运行 scripts/serve-browser-acceptance.py 时以 --results-dir 指定静态资源目录外的证据目录，以 ?run=32位十六进制编号打开页面。点击“记录首次交互”后服务器按编号原子写入 JSON，重复编号会被拒绝。首次输入包含注入前的等待；启动至首帧仍需系统时间线。主机 Chromium 已走通，样本在 build/local-timing-transport-smoke。鸿蒙两端实测另列。

scripts/collect-browser-pss.py --device 192.168.2.121:40679 --bundle moe.kiwi.ladybird --output-dir 新目录 读取 ps 和各 PID 的 hidumper --mem。按主应用 UID、带包名前缀的隔离进程和可证明的子进程归属；集合变动或缺失 PSS 时样本无效。系统浏览器换用 com.huawei.hmos.browser。共享系统服务及无法归属的渲染服务另外说明。旧包预检抓到了主进程和五个子进程，结果仅用于校验采集器。

两端复用 WebKit 仓库提交 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e 的 Websites/browserbench.org 已发布资源。Speedometer3.1、JetStream2.2、MotionMark1.2 的 Git tree 分别为 f67a67ef89ac4fd2bd53febfabfc0a326951da4c、632d159c8832b3c7c2996fe100ca9de243ef5d89、22541e7199ba3d0df0846b68bbbac28f66cfe2a7。可在 Mac 如下准备数据目录并启动服务。

```sh
bench=.local/src/ohos-browserbench-webkit
git clone --filter=blob:none --no-checkout https://github.com/WebKit/WebKit.git "$bench"
git -C "$bench" sparse-checkout set Websites/browserbench.org/Speedometer3.1 Websites/browserbench.org/JetStream2.2 Websites/browserbench.org/MotionMark1.2
git -C "$bench" checkout --detach 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e
python3 scripts/serve-browser-acceptance.py --directory "$bench/Websites/browserbench.org" --port 18785
```

在另一终端执行 `hdc -t 192.168.2.121:40679 rport tcp:18785 tcp:18785`，两端均访问设备回环地址 127.0.0.1:18785 下对应的套件目录。结束时移除本轮建立的反向转发。三套资源均已检出；设备分数仍待实测。
## Speedometer 3.1 五对真机基线（2026-11-25）

HAD-W32 上的 0047 普通候选包 SHA256 为 3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62。系统浏览器为 com.huawei.hmos.browser 6.1.9.351。两个窗口均为 3120×2080 物理像素，亮度档位 2，电池温度 27–28°C。两端交替改变先后顺序，使用相同本地套件的默认工作量，每次回传十个内部迭代。覆盖安装时两份用户设置逐字节一致，见 build/ipc-0047/device-install。

| 浏览器 | 五次得分（按轮次） | 中位数 | 范围 |
| --- | --- | ---: | --- |
| Ladybird | 3.93、3.89、3.90、3.77、3.80 | 3.89 | 3.77–3.93 |
| 系统浏览器 | 11.3、11.2、11.1、11.3、11.4 | 11.3 | 11.1–11.4 |

旧候选在展示结果时发生 IPC 断连。0047 的五次运行都返回了分数与逐项明细。按子项先取单轮十个内部迭代的耗时中位数，再跨五轮取中位数，绝对耗时差距最大的三项为 React-Stockcharts-SVG（743.9 对 170.4 ms）、NewsSite-Next（625.8 对 220.8 ms）与 TodoMVC-jQuery（639.3 对 273.2 ms）。这些数字包含脚本、布局和绘制工作，定位具体开销需要进一步的跟踪数据。

原始启动环境、运行标识与结束截图在 build/speedometer-ipc0047-five，各 runId 对应的原始网页 JSON 在 build/accept-final-d8ecca134-device/results。按以下命令复核配对样本、范围和中位数。

    python3 scripts/summarize-paired-benchmark.py build/speedometer-ipc0047-five/summary.json

## JetStream、MotionMark 与 JIT 的补测记录

0047 普通包首次运行 JetStream 2.2 时，截图在本轮 URL 下显示 “This tab crashed”，网页没有回传成绩。原轮截图位于 `build/accept-closeout-11/0047-bench/JetStream2.2/1-ladybird/early-inspection.jpeg`。后续冻结 Release 主机单独运行 `bomb-workers`，记录了进入、返回和完成。在平板模拟器上，同项进入后，WebContent PID 7353 的多个线程在 `AK/Rust/src/region.rs:45` 因地址空间映射失败而中止。OHOS 修复候选将每个 JS 解析工作区的一次性初始预留由 16 GiB 降为 32 MiB，并保留按需扩展和原总上限。单项退出原因取自诊断包，0047 真机原轮缺少同等详细的断言。正式五对成绩仍待最终包。原始主机阶段与模拟器 HiLog 保存在 `build/jetstream-0047-diagnosis/supervision14-3OKXVI/`。[JetStream 诊断](jetstream-0047-diagnosis.md)

0047 使用解释器。验签回执表明该 debug profile 的 allowed-acls 为空，因而也没有自带 LibJS 所需的 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY`。签名授权和网页进程实际启用情况需分别核对。精简记录在 `build/accept-closeout-11/0047-jit-signing.json`。后续候选 9c1009cd 查询的是旧权限名，仅证明其无授权回退和网页执行行为。

该主机记录已归为 Sanitizer 诊断，原收益结论撤回。Qt 浏览器已用同一构建完成 Speedometer 3.1 的 JIT 开关三对。开启／关闭的总分比分别为 0.848、1.169、0.968，中位数 0.968。主机同期有编译负载，三对结果跨过 1，尚无法据此给出鸿蒙设备的收益预测。各子项、执行顺序和机器码核验见[主机 JIT 对照](speedometer-jit12.md)。

2026 年 11 月 25 日，0047 和系统浏览器的 MotionMark 1.2 均完成五轮。逐轮以 run-id 匹配网页回传，十份均有总分。第三对两次启动时的亮度不同，整批排除出固定条件性能基线。以下分数仅供诊断。

| 对次 | Ladybird | 系统浏览器 | 两端启动亮度（Ladybird／系统） |
| --- | ---: | ---: | --- |
| 1 | 1.93 | 1372.60 | 68／68 |
| 2 | 1.53 | 1435.22 | 68／68 |
| 3 | 1.77 | 1469.04 | 68／36 |
| 4 | 1.85 | 1561.94 | 36／36 |
| 5 | 2.19 | 1377.67 | 36／36 |

十份启动快照均记录交流供电、接电熄屏时间为永不、自动亮度开启。13:52 的单独回读才记录到电池供电、熄屏超时 15 分钟，无法据此认定第三对因断电而变暗。采集器已归还音量并移除转发。逐轮条件、网页回传及恢复回执分别见 `MotionMark1.2/*/conditions.txt`、`results/` 和 `recovery.json`，均在 `build/accept-closeout-11/0047-motion/` 下。后续电源回读在 `build/accept-closeout-11/brightness-control/`。

## 冷启动首帧与首次点击（窗口尺寸不同的诊断样本）

HAD-W32 接电、固定亮度 73。0047 签名普通包 `3e612f90` 与系统浏览器按轮交替先后，各有五次有效的 HiTrace 呈现栅栏和网页 DOM 点击回执。下表为中位数（最小–最大），单位毫秒。

| 浏览器 | 首个应用帧呈现 | 首次实际处理点击 | 实际外窗，物理像素 |
| --- | ---: | ---: | --- |
| Ladybird 0047 | 1946.00（1891.67–1984.02） | 2639（2548–2660） | 2280×1710，窗口上边缘为 0 或 75 |
| 系统浏览器 | 2695.18（2622.73–2743.43） | 3237（3170–3259） | 3120×2080，窗口上边缘为 0 |

两端首帧的表面像素数不同，故从正式性能对照中排除本批。ThinLTO 同样发现几何不一致，首对后中止。原始逐轮呈现栅栏、窗口和点击回执位于 `build/had-fixed16.qkvvEaA5/21-cold-0047-measure/summary.json` 和同目录的 `21-cold-thinlto-measure/summary.json`。

## 本地导航页滚动与内存（五对）

同机交替改变两端先后顺序，十次外窗均为 3120×2080，亮度档位 2，电池温度 27°C。各格按 Ladybird / 系统浏览器排列。FPS 为手势计时区间内归属目标 surface 的帧数除以区间时长，P95 为该轮呈现帧间隔的第 95 百分位。PSS 为该次可归属进程的合计。

| 轮次 | 滚动 FPS | 帧间隔 P95（ms） | PSS（KiB） |
| --- | ---: | ---: | ---: |
| 1 | 43.87 / 113.20 | 49.336 / 8.669 | 579160 / 1502440 |
| 2 | 45.28 / 113.00 | 34.004 / 8.665 | 598572 / 1504210 |
| 3 | 45.41 / 113.07 | 34.198 / 8.746 | 564769 / 1510630 |
| 4 | 31.18 / 113.51 | 50.107 / 8.656 | 584476 / 1518815 |
| 5 | 30.55 / 114.35 | 50.457 / 8.654 | 580525 / 1497914 |
| 五轮中位数 | 43.87 / 113.20 | 49.336 / 8.665 | 580525 / 1504210 |
| 五轮最小–最大 | 30.55–45.41 / 113.00–114.35 | 34.004–50.457 / 8.654–8.746 | 564769–598572 / 1497914–1518815 |

逐对计算 Ladybird 与系统浏览器的比值后取中位数，FPS 为 38.8%，帧间隔 P95 为 5.69 倍，PSS 为 38.5%。五轮轨迹中两端记录的刷新率分别为 60 Hz 和 120 Hz；即使按 Ladybird 自身的 16.67 ms 刷新周期衡量，其 P95 也跨越约 2–3 个周期。现场 PSS 包含系统浏览器既有标签和进程，无法由此推算单标签成本或内存告警可释放量。

逐轮数值见 `build/device-batch-scroll-baseline/summary.json`。同目录的 `paired-stats.json` 保存未舍入的中位数、范围及配对比值，可用 `python3 scripts/summarize-paired-benchmark.py build/device-batch-scroll-baseline/summary.json` 复算。

## #34 最终普通包对系统浏览器：滚动与冷启动缺项

| 项目 | 有效配对 | 缺项原因 |
| --- | ---: | --- |
| 滚动呈现 FPS、帧间隔 P95 | 0/5 | 第 1 对普通臂在第二次滑动中触发输入守卫，整对被拒收。没有可报告的 FPS 或帧间隔，两种产品的滚动性能差距仍未知。 |
| 进程冷启动首帧 | 0/5 | 系统浏览器项目窗 658 与原有六窗 605–610 同属 PID 22533。正式入口要求目标进程及窗口全部退出；为保留六窗，本轮未执行冷启动对照。 |

第一次守卫修复（`dc33ae7`）按设备时间关联已登记点击的注入按下、目标投递与首次广播，并限时等待乱序日志。真机重试中点击已完整结算，随后固定滑动的按下和目标投递分别早于广播 7 ms、4 ms，旧滑动判据仍然中止。第二次修复（`1a503ef`）把同一窄因果窗用于已登记的固定滑动。主机回放使用两次真机日志中的点击和滑动前缀，补全结算的测试事件为合成数据。守卫回归 15 项通过。[守卫判据与回放夹具](had-input-guard.md#点击与固定滑动的首条广播34)

末次真机重试中，第一次滑动的首次广播与目标投递同毫秒，迟发广播在 1000 ms 后出现。第二次滑动的首次广播出现在移动途中，距注入按下 328 ms、距目标按下投递 326 ms，均超出 0–15 ms 归属窗，守卫随即中止。原始事件见 `build/acceptance-24-holder/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard/events.jsonl`，同批 `final-performance.json` 记录 0 对有效、1 对不完整。冷启动窗口归属见 `build/acceptance-24-holder/resume33/exclusive-status-1795615482/receipt.json`。

### #35 主机回放与普通包单臂冷启动原件复核

手指滚动仍为 **0/5 对**。主机复核上述 309 行事件原件（SHA-256 `aa2914ef4fb86b1d4b35262ae4b3ac33e27c251278125ab657148f928c2b326c`），以守卫修订 `9ccd70a` 回放两次已登记滑动。第一次有 232 个注入点、两条目标 MMI 投递（按下、抬起）和两次广播，可独立结算。第二次有 49 个注入点、一条目标 MMI 按下投递和一次广播；广播距最近移动点 7 ms，新判据可归属该广播。原件到此中止，缺抬起、命令结束和迟发广播，整轮无法结算或报告 FPS。

MMI 的 SendMsg 行提供目标 PID、动作与序号，缺少坐标及与注入点一一匹配的标识。上述 2 条和 1 条只是日志中可见的投递数，不能据此计算移动事件的投递率或丢失率。主机守卫回归 20 项通过。[滑动回放与日志限制](had-input-guard.md#登记滑动内的广播35)

**独立冷启动绝对值：旧原件 0/10 次可计时。** 最终普通版的十次新进程均到达欢迎页。逐轮核对 `build/acceptance-24-holder/live/functional/normal/startup/attempt-*`，每轮只有启动成功回执、启动日志和加载器报告，缺少 HiTrace 时钟同步、主 PID 表面的首个 AcquireBuffer 和对应 PresentFence 等待结束记录。窗口就绪上界不能换算为首帧毫秒数。**对系统仍为 0/5 对**：系统项目窗与原有六窗同属一个进程，保留六窗时无法按正式入口执行进程冷启动。

### #35 最终普通包单臂冷启动首帧（五轮真机实测）

HAD-W32 最终普通包五轮均取得首个应用缓冲区的呈现栅栏，**中位数 2057.77 ms，范围 2045.45–2139.09 ms**。这是普通包的绝对耗时。系统浏览器保留原有六窗，本批无系统对照。五轮外窗均为 2280×1710，刷新率 60 Hz，启动前后设备亮度读数均为 73。安装输入 HAP SHA-256 为 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`。

| 轮次 | 新主 PID | 启动时刻（轨迹秒） | PresentFence 编号 | 等待结束（轨迹秒） | 应用首帧（ms） |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 21370 | 357958.092435 | 28486 | 357960.231528 | 2139.09 |
| 2 | 22935 | 357982.079295 | 28576 | 357984.148381 | 2069.09 |
| 3 | 25467 | 358007.190683 | 28643 | 358009.248448 | 2057.77 |
| 4 | 25954 | 358031.693273 | 28705 | 358033.748616 | 2055.34 |
| 5 | 27735 | 358056.319940 | 28770 | 358058.365391 | 2045.45 |

原件位于 `build/acceptance-24-holder/resume35/cold-normal/`。逐轮核对 `capture/` 中的退出稳定回执，以 `launch.txt` 中 aa start 前的设备时间和 `startup.trace` 的 realtime 同步点定位启动时刻，再按 `tree.txt` 中新主 PID 的表面匹配首次 AcquireBuffer 与对应 PresentFence 等待结束。五次复算均与 `capture/summary.json` 一致。外层 `guard/events.jsonl` 中五个目标 PID 的输入均已结算，末条为 finished、returncode 0，批次 `exit.json` 状态为 0。此指标衡量应用表面首次呈现，网页内容绘制与首次可交互时间另计。

## #39 最终普通包对系统浏览器：暖 Speedometer 与程序化滚动

首轮固定亮度空闲检查未通过。两次采样相隔约 302 秒，设备均接电、保持唤醒、亮度读数均为 61，但 Last Refresh 从 103898831 变为 104069754，第二次回执的 ready 和 scrollReady 均为 false。活动来源未确认。

| 项目 | 本次准入中断时的有效配对 | 原件与计分状态 |
| --- | ---: | --- |
| 暖 Speedometer 3.1 | 0/5 | `build/speedometer-audited-39.1h1kp5m7/admission-interruption.json` 记录 benchmarkStarted=false，两侧均无本次跑分。 |
| 程序化滚动呈现 FPS、帧间隔 P95 | 0/5 | `build/acceptance-24-holder/programmatic37/priority39.json` 记录调度器已停、scoringStarted=false。同期 `queue39.json` 仅登记入口与项目目录，`fixed-idle/1795620596087/result.json` 记录准入失败。本次无完整测量臂。 |

随后 `fixed-idle/1795620898486/result.json` 记录新的空闲区间通过（ready、scrollReady 均为 true）。Speedometer 开跑前的音频守卫仍拒绝准入：AudioPolicy 将最高优先输出列为 BLUETOOTH_A2DP，暂停的 Music 流策略设备类型为 8；AudioDistributed 的活动输出为 2（SPEAKER）。两处未共同证实 SPEAKER，`build/speedometer-audited-39.1h1kp5m7/admission-audio/summary.json` 记录 ok=false，原始读数在相邻的 `before/`。程序化队列随后进入项目窗口交还（`programmatic37/close39.log`、`programmatic37/batch-end/`），未生成计分目录回执。

本批结束采集时，**暖 Speedometer 0/5 对，程序化滚动 0/5 对**，两项均为普通版 0 臂、系统 0 臂。两侧均无可计算的中位数、范围或配对差。

### #40 程序化滚动的音频验收口径

七个固定串的静态审计覆盖冻结的 Speedometer 3.1（20 套）、MotionMark 1.2（默认 8 项）、三个本地镜像和两个滚动页。零命中结论只适用于已审核的资源版本。程序化滚动入口只向本臂提供锁定的滚动页，重新扫描待发送字节，并以 runId 和 SHA-256 核对供页回执。[冻结输入与七式搜索](browserbench-audio-37.md)

持机者在现有程序化滚动命令上加 `--renderer-mode audited-zero-hit` 显式启用新模式，省略参数沿用严格模式。新模式记录实际输出路由和前后表变化，不以 SPEAKER 作为准入条件，也不切换路由或发送音量键。运行前、滚动中和项目页回程后均须有可归属的渲染流记录。发现项目渲染流、未知流或取证中断即停止工作负载、拒收该臂。

每臂验收按 `renderer-guard/` 的 before、连续 during 和 after 回执，分别用主机单调时钟和设备时钟复算从上次采样开始到本次采样结束的间隔。两种时钟的最大值均须 **≤1 秒**，且与 `summary.json` 的 `maxIntervalNs` 一致，才能写入 `arm.json`。首个样本以自身开始时间起算。即使每次观测均通过，完全落在两次采样之间的短流仍可能漏检，不能由此证明全设备绝对静音。

**视频、OHAudio 和 JetStream 诊断子集仍须验证全设备静音。** JetStream #38 的 60 项按实际调用语境筛选，共享资源仍含静态命中；其子集资格不构成零命中豁免。[JetStream 命中归属](jetstream-audio-38.md)

#40 首次计分前预检以 Speedometer 审计输入运行守卫，主机实测间隔为 1,405,100,583 ns，设备为 1,325,382,500 ns。两者均超限，守卫拒绝准入。此时 Speedometer 和程序化滚动均未启动，各 0/5 对。该次预检回执见 `build/acceptance-24-holder/resume40/admission-status.json`。

11 月 25 日 23:50，播放流专用查询通过真机预检。主机与设备时钟复算的最大间隔为 890.513417 ms，前后路由表和音量表相同。原件位于 `build/acceptance-24-holder/resume40/ordered-preflight/summary.json`。

11 月 25 日 23:57，最终普通包（SHA-256 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`）在程序化滚动第一臂点击启动。PowerSvc 两次广播分别出现在 23:57:09.985 和 23:57:10.974，间隔 989 ms，低于规定的 990 ms。该臂作废，未取得可计分的 FPS 或 P95。渲染流采样最大间隔为 923.316125 ms。原件位于 `build/programmatic-scroll-40.qjgauxuy/holder-receipt.json`。

11 月 26 日 00:02:53 的补采入场回读显示设备已转为电池供电，熄屏超时从常亮变为 900000 ms。本批程序化滚动 0/5 对，暖 Speedometer 0/5 对。断电时的只读回执位于 `build/acceptance-24-holder/resume40/unplug-handback/state.json`。

断电交还进行中。00:12:17 的三列回执见 `build/acceptance-24-holder/resume40/return44/receipt.md`。本批入场实读自动亮度 ON、61，断电时和本次回读均为 OFF、61。持机者在电池供电下打开设置，但系统浮层 684 持有焦点，未能点击自动亮度开关。六个用户窗口均在，恢复原焦点 605、关闭项目窗 682 及回读自动亮度 ON 仍待完成。GPU 包、两份设置文件、日志流控和项目转发已恢复。三次完整音量表相同，MUSIC 为 11，路由原表的变化已在回执中列出。

## #36 视频与 OHAudio

第 33 批交还和第 35 批进入时，系统均列出三个本地可用输出。最高优先级为 SPEAKER（id 1），进入时命名 MUSIC 为 11、mute 为 0。同一副 FreeClip 2 以 A2DP（id 8）和 SCO（id 6）两条路由出现，服务记录的 MUSIC 各为 5。路由可用性和音量表均无法证明每个设备已独立静音。单输出预检返回 `ready=false`，音量键计数为 0。

| 验收项目 | 最终普通版 | 系统浏览器 |
| --- | --- | --- |
| H.264、HEVC、AV1 视频的实际解码器、CPU、总帧与掉帧 | 未播放，无实机数字 | 未播放，无实机数字 |
| OHAudio 播放的音频流、回调与采样帧数 | 未播放，无实机数字 | 未播放，无实机数字 |

本轮未修改蓝牙。上述实机项目需用户在场接管音频输出后完成。主机预检仅核对最终普通 HAP 的 SHA-256 与 0046b 事件格式，以及三份视频的文件哈希和 AAC 音轨（48 kHz，各检查 48,000 个采样，RMS 均非零）。实际解码器和音频回调仍须由设备播放回执确认。

原件位于 `build/acceptance-24-holder/`：两份路由快照为 `resume33/batch-end-33/returned-routes.txt` 和 `resume35/entry-routes.txt`，音量与单输出预检见 `resume35/entry-volume.txt`、`resume35/speedometer-preflight.json`，主机媒体验证见 `resume33/normal-media-preflight.json`。

## 三个真实站点的本地镜像（0047，旧夹具）

同一 0047 HAP、设备及外窗条件下，两端均用 Navigation Timing Level 2 回传 loadEventEnd。下列数值为五轮中位数（最小–最大），单位 ms。镜像使用锁定的文档正文与本地静态资源，结果适用于这三份页面。

| 页面 | Ladybird | 系统浏览器 |
| --- | ---: | ---: |
| Go 语言规范 | 699.2（666.6–797.3） | 1070.5（1062.6–1083.2） |
| Lua 手册 | 879.1（840.6–913.5） | 1161.3（1149.6–1174.0） |
| Python 教程 | 627.1（618.0–636.9） | 879.6（876.0–892.6） |

build/device-batch-mirror-{go,lua,python}/paired-stats.json 保存汇总。Python 第五对首次启动遇到恢复标签提示，未到达测试入口；该次没有计时。补采在 build/device-batch-mirror-python-pair5，combined.json 将前四对与补采的第五对合并。三个页面的原始回传在 build/device-batch-mirrors-results，文件名标出页面、轮次和浏览器。系统浏览器保留本轮访问的本机测试 URL 与既有标签。

## #19 0054 解析工作区的普通包前后对照

2026-11-25，持机者已完成 HAD-W32 两份诊断包的镜像页对照。最终同源码普通签名包另列回归。0054 将初始虚拟地址预留从 16 GiB 调到 32 MiB，进程组 PSS 单独从每轮存活进程读回。

### 诊断包现场镜像结果

A 为 tablet-log，B 为 tablet-fixed，包哈希见下节。每个包每页五对 Ladybird / 系统浏览器，共 60 条有效记录。两批均固定亮度 73、关闭自动亮度、接交流电，外窗 3120×2080；Ladybird 与系统 CSS 视口分别为 1641×977、1643×964。每格为中位数（最小–最大），Navigation Timing L2 以导航起点为零，PSS 为同轮应用进程组合计。

| 镜像 | 浏览器及批次 | responseStart (ms) | DOMContentLoaded 结束 (ms) | loadEventEnd (ms) | PSS (KiB) |
| --- | --- | ---: | ---: | ---: | ---: |
| go | Ladybird A | 19.92（15.08–103.76） | 590.85（562.82–770.88） | 771.88（730.05–819.55） | 667519（666071–675345） |
| go | Ladybird B | 20.81（13.80–29.09） | 571.92（556.60–830.59） | 738.75（712.90–831.70） | 672146（668593–674828） |
| go | 系统 A | 30.80（22.60–65.30） | 186.10（180.00–239.00） | 1065.20（1061.70–1113.10） | 1415757（1413421–1424805） |
| go | 系统 B | 38.50（33.50–73.00） | 190.50（180.70–225.60） | 1071.90（1063.70–1106.60） | 1422179（1416386–1428521） |
| lua | Ladybird A | 21.02（10.95–57.37） | 594.93（538.35–598.22） | 893.67（822.60–965.22） | 685110（682766–691221） |
| lua | Ladybird B | 23.75（22.11–53.72） | 587.64（556.27–652.52） | 919.17（911.64–992.42） | 687385（683799–694010） |
| lua | 系统 A | 31.40（30.90–35.20） | 310.60（305.60–315.40） | 1162.20（1153.30–1182.00） | 1423050（1416946–1428069） |
| lua | 系统 B | 29.20（24.20–53.80） | 329.20（299.50–398.80） | 1171.50（1154.30–1184.90） | 1437101（1435950–1441433） |
| python | Ladybird A | 22.98（14.88–27.91） | 554.78（534.30–631.20） | 631.91（597.58–642.17） | 628111（627626–629642） |
| python | Ladybird B | 19.12（12.72–24.38） | 561.08（533.38–646.91） | 637.92（589.48–658.28） | 632059（627903–633850） |
| python | 系统 A | 26.00（25.40–30.40） | 170.70（167.10–173.00） | 873.90（870.40–877.20） | 1391639（1389242–1392943） |
| python | 系统 B | 26.20（22.40–31.90） | 170.20（164.90–196.50） | 880.50（864.80–910.80） | 1403842（1402121–1408132） |

Ladybird 的加载中位数在 Go 下降 33.13 ms，在 Lua 和 Python 分别增加 25.50、6.01 ms。三页的 PSS 中位数分别增加 0.69%、0.33%、0.63%。现场先整批测 A，再整批测 B，轮号只对应各批内的位置；缓存、温度、既有标签及时间顺序可能影响结果。系统浏览器在两批的三页 PSS 中位数也都上涨。五对数据描述本次现场波动，无法单独估计 0054 的因果效应。

已将现场 19-report.json 的前后六组加载和 PSS 中位数及极值与原始回执逐项复核；网页、采样、安装和条件文件的 SHA-256 见[逐轮指标与输入清单](evidence/jetstream-0047/parser-0054-device-mirrors.json)。首个未完成的窗口定位尝试排除。Speedometer 3.1 初次修前预检报“路由音量与流音量不一致”，修后初批记录跳过；完整前后得分待持机者的严格静音补采。

### 0047 普通包历史参考

对 30 份镜像原始回传逐项核对页面、轮次、浏览器、视口和 Timing，对 10 份 Speedometer 原始回传核对 runId、得分及十次内部迭代。下表每格为五对样本的中位数，顺序为 Ladybird 0047 / 系统浏览器，时间单位 ms。两端物理外窗为 3120×2080，CSS 视口分别为 1641×977、1643×964。Python 第五对沿用已归档的补采。旧镜像采集未记录同页进程 PSS。

| 镜像 | responseStart | DOMContentLoaded 结束 | loadEventEnd | 两端同页 PSS 有效对数 |
| --- | ---: | ---: | ---: | ---: |
| Go 规范 | 19.06 / 33.40 | 542.57 / 194.50 | 699.17 / 1070.50 | 0/5 |
| Lua 手册 | 24.21 / 33.80 | 556.01 / 313.80 | 879.06 / 1161.30 | 0/5 |
| Python 教程 | 24.55 / 28.10 | 558.67 / 169.10 | 627.15 / 879.60 | 0/5 |

同一 0047 基线的 Speedometer 3.1 五对得分依次为 **3.93 / 11.3、3.89 / 11.2、3.90 / 11.1、3.77 / 11.3、3.80 / 11.4**。同轮得分比的中位数为 0.347。上述两侧使用不同引擎；这些观察不估计 0054 的收益。滚动页和 200 行 DOM 页的 PSS 只适用于各自的工作负载。[原始回传与摘要哈希](evidence/jetstream-0047/parser-0054-control.json)

### 包身份与构建入口

在主机 build 目录筛查含 LibWeb 的 62 份非 unsigned 命名 HAP，按 ZIP 条目名、大小和 CRC 去重得到 46 个内容清单。对通过引擎差异筛选的诊断对另行复算 SHA-256，逐项解包比对全部 264 项。tablet-log.hap 为 `2ec2d683ff939640d8930b8db08b997736fa1e7bb259be21851cc5f6a1d7032f`，tablet-fixed.hap 为 `5a70c74b93f66ec0ac4c8daa2943b9729f57c61983600ac35530abe7a9a2bdd6`，仅 liblagom-web.so 和生成的 .pages.info 变化。修后两个 Rust 源文件均与 0054 应用结果逐字节相同。这对包启用了服务日志并复用了平板 Qt 插件，支持 bomb-workers 模拟器诊断。现有普通签名专项包 `3544f092…` 的两个文件名对应同一份 0056 JIT 包，不能组成解析器前后对照。[诊断包与单项证据](jetstream-0047-diagnosis.md)

最终回归以统一构建的普通 HAP 为 B。A 使用同一移植仓提交、同一冻结上游、同一 Qt kit 和普通签名，只从独立源码树的补丁列表移除 0054，保留 0055、0056。此次主机从 d8ecca134 重放得到 A 47 个补丁、B 48 个补丁，A 补回 0054 后完整 Git tree 等于 B。在冻结的最终构建工作区运行以下入口；FINAL_RELEASE 指向 build-browser-release-pair.sh 的输出。省略 --release 可只复验源码，不构建 HAP。

    python3 scripts/parser-0054-control.py build/parser-0054-control --release "$FINAL_RELEASE"

sources.json 记录源码树及补丁哈希，build-options.json 记录编译配置，packages.json 记录两包真实路径、SHA-256、解包差异和 matchedForMeasurement。构建入口校验最终普通包的上游补丁状态、证书、profile、Qt 插件和诊断配置。两包任一其他库或资源变化时保留差异清单，暂不发给持机者计分。

### 持机者交接

packages.json 的 matchedForMeasurement 为 true 后再安排同一台 HAD-W32 的空档。A、B 均按普通 Ladybird 采集。用 install-browser-preserving-settings.sh 覆盖安装，每臂证据根目录分别为 without 和 with0054，安装记录放在本臂的 install/。保留设备型号、系统版本、前后台、供电、固定亮度、温度、设置文件、JIT 启动状态与每次实际包哈希。按相同冷启动和窗口条件取样；重做时保留失败记录，为两臂选择相同的新轮次。多对复测交替 A/B 的先后。

每臂使用单独的入口目录 pages（含 probes/browser/benchmark-launcher.html），由 serve-browser-acceptance.py 提供入口并写入本臂 results/。镜像使用 benchmarks/offline-navigation/serve.py 的独立端口，将回传写入本臂新的 mirror-results/。两个服务均绑定回环。以下仅供持机者运行，ARM 指本臂目录，PORT 和 MIRROR_PORT 指对应服务端口；OCR 为既有截图识别程序，BENCH 为已锁定的 browserbench.org 资源根目录。

    for site in go lua python; do
        python3 scripts/collect-paired-navigation.py --browser ladybird --pairs 5 --device "$DEVICE" --ocr "$OCR" --port "$PORT" --suite mirror --mirror "$site" --mirror-port "$MIRROR_PORT" --mirror-pss --results "$ARM/mirror-results" --output-dir "$ARM/$site" || exit 1
    done

Speedometer 沿用持机者的严格静音流程。先在同一签名安装回执下用 media-measure/quiet-browserbench.py 的 Session 核实机型并静音，调用采集器 main 时传入 before_start=session.before、after_result=session.after，在 finally 中恢复。两臂参数均为 --browser ladybird --suite Speedometer3.1 --pairs 1，输出到本臂 speedometer/ 和 results/。若预检未过，保留原始错误，在本臂 speed-skipped.txt 填原因；汇总器仍可输出已完成的镜像配对。单轮只作筛查。

收齐后在主机运行以下命令。每页输出 A、B 和 B−A 的 responseStart、DOMContentLoaded 结束、loadEventEnd（ms）及同轮进程组 PSS（KiB）。Speedometer 输出两侧得分及分差。不同轮次、缺原始回传、PSS 进程集合变化、安装或设置回执不匹配均保留为缺项。首轮一对仅作回归筛查；固定本地文档与一个综合套件不能代表所有站点。

    python3 scripts/report-parser-0054-pairs.py build/parser-0054-control/packages.json without with0054 > parser-0054-pairs.json

## #30 最终包三镜像实测（2026-11-25）

**load 事件的资源复核。** 按有效 runId 匹配 30 次导航，服务端记录显示两款浏览器逐页请求了相同的静态文件，均返回 HTTP 200。Go 和 Python 每次请求 HTML、一份 CSS 和一份延迟执行的 JS；Lua 另有一份手册 CSS。含 HTML 的文件正文分别合计 290,276、81,178、361,167 字节（Go、Python、Lua）。页面采用本机字体，日志未见图片、网络字体或第三方资源请求。由此可以排除系统浏览器额外下载此类资源的解释。HTTP 日志以秒计时，未记传输字节；服务端返回相同文件仍无法确定 load 触发时客户端已完成哪些资源，或哪个浏览器先显示内容。复核原件为三页的有效导航回执及同批 HTTP 日志，目录见各页表后。

补充诊断的 20 分钟窗口内，真机发生日志丢失，恢复固定亮度和空闲条件的最早时刻为 21:57，晚于截止时间 21:55。真机补采为 0 轮，原因为 `build/acceptance-24-holder/resume33/diagnostic-timebox.json`。最终 Ladybird 源码实现了 Resource Timing、FCP 和 LCP；两款设备浏览器在这三页的实际绘制时刻仍缺。单独的主机 Chromium 回放已采到资源、图片、字体、FCP/LCP 和两次 rAF 的记录，回执位于 `build/mirror-diagnostic-33/host-verified/`。

本批采用夹具提交 43576cb。每次导航携带唯一 runId，暖进程测量完成后通过该 runId 确认返回项目页。仓库中的镜像目录树为 1ccc7d1f64c04d8bb7f7102bbcd2721d0d95f442，启动页 Git 对象为 8662cdbc56fe5a252eed3bffe6f6865568fc0f66。两端使用同版夹具，逐项记录实际工作负载 SHA-256。旧夹具的 Go 699.2 ms、Lua 879.1 ms、Python 627.1 ms 仅供查阅历史结果。

### Go 规范：最终 GPU 版与 0047

20:11 首次尝试的有效加载配对为 **0/5**，同轮 PSS 配对也为 **0/5**。第 1 对的 GPU 臂在启动网页前读取字号参数 `persist.sys.font_scale_for_user0`，设备返回错误 1002。该臂未生成网页 runId，0047 臂未执行。这次尝试没有加载时间、PSS 或配对差值可报告。归档见 `build/acceptance-24-holder/resume30/gpu-go-0047/queue.log` 和 `archive/final-performance.json`（同目录）。

20:14 第二次尝试生成 GPU 臂 runId `3aac458ef1ed4c0890008af4157b2336`，输入守卫随后报「无法归属的日志丢失或限流」，采集退出码为 1。汇总器拒绝第 1 对，加载与 PSS 仍各为 **0/5**。持机者在下一批交接回执中确认取消此次 GPU 补采、成功配对数为 0。第 30 批未落盘 Lua 或 Python 的测量臂，三页均无五对中位数或范围。第二次归档见 `build/acceptance-24-holder/resume30/gpu-go-0047-v2/archive/final-performance.json`；交接见 `build/acceptance-24-holder/resume31/handover.json`。

### Go 规范：最终普通版与系统浏览器（暖进程）

采用 `warm-project-v1`，奇数对普通版先跑，偶数对系统先跑。导航和同轮进程组 PSS 各收齐 **5/5 对**，拒绝 0 对。两侧列为中位数（最小–最大），末列为逐对计算普通版减系统所得差值的中位数。三个导航时刻均相对导航起点。

| 指标 | 最终普通版 | 系统浏览器 6.1.9.351 | 配对差中位数 |
|---|---:|---:|---:|
| responseStart（ms） | 31.4（14.8–36.9） | 49.7（33.8–88.6） | −18.3 |
| DOMContentLoaded 结束（ms） | 355.8（242.7–623.1） | 208.6（123.3–325.7） | +84.0 |
| loadEventEnd（ms） | 460.8（309.1–625.8） | 743.4（656.9–758.7） | −223.5 |
| 暖态进程组 PSS（KiB） | 573,958（565,754–577,210） | 2,559,545（2,535,167–2,582,555） | 系统侧含原有六窗，不可比 |

**PSS 两侧不可直接比较。** 系统浏览器保留原有六窗，再加测试窗；普通版仅有测试窗。进程组 PSS 包含这些窗口，无法从差值推断 Go 页自身的内存开销。

普通版的 DOMContentLoaded 结束时刻较晚，load 事件结束时刻较早。逐轮计算这两个时刻的间隔，中位数分别为 **82.3 ms 和 533.6 ms**。普通版的 load 事件最晚在第 1 轮（625.8 ms），最早在第 4 轮（309.1 ms），相差约两倍。系统浏览器五轮均在 656.9–758.7 ms。首轮没有主机负载升高标记。三页共十五对原始回执仅记录导航时序，未采集 load 时刻的子资源字节、图片和字体状态或内容首次绘制时间。

第 1 对按 responseStart、DCL 结束、load 结束顺序，普通版为 32.8、623.1、625.8 ms，系统为 38.8、131.8、749.8 ms，配对差为 −6.0、+491.3、−124.0 ms。首对主机一分钟平均负载在普通臂为 12.83 → 13.17，系统臂为 12.06 → 11.81。十臂均有前后读数，普通版 0/5、系统 0/5 触发升高标记（同时增加至少 1.0 和 25%）。

夹具提交 `43576cb4a3d709136b2886fb45505a57b4720f9d`，Go 工作负载 SHA-256 为 `177efdf660ca89f5f5bd07a1928816bb6250c3f4ac34fd95e5b02b4cc2129235`，最终普通 HAP SHA-256 为 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`。回执见 `build/acceptance-24-holder/resume31/go-five-receipt.json`，各臂 `source` 路径相对同目录下的 `normal-system/`。

### Lua 手册：最终普通版与系统浏览器（暖进程）

导航和同轮 PSS 均收齐五对。采纳第 1、2、3、6、7 对，依次由普通、系统、普通、系统、普通版先跑。第 4 对普通臂的输入守卫命令退出码为 1，该对被拒收。第 5 对无运行目录。两侧列为中位数（最小–最大），导航时刻相对导航起点，配对差按每对普通版减系统计算。

| 指标 | 最终普通版 | 系统浏览器 6.1.9.351 | 配对差中位数 |
|---|---:|---:|---:|
| responseStart（ms） | 17.2（11.4–23.6） | 45.8（33.1–93.1） | −31.9 |
| DOMContentLoaded 结束（ms） | 331.6（236.9–748.9） | 327.2（300.3–412.9） | +31.3 |
| loadEventEnd（ms） | 532.4（449.2–750.1） | 762.7（748.3–930.5） | −282.4 |
| 暖态进程组 PSS（KiB） | 618,656（597,504–624,901） | 2,592,644（2,568,256–2,611,237） | 系统含原有六窗，普通版仅测试窗，不可比 |

第 1 对的 responseStart、DCL 结束、load 结束，普通版分别为 23.6、252.9、465.9 ms，系统分别为 33.1、327.2、748.3 ms。十个有效臂均有主机负载标记，普通版和系统均为 0/5 升高。

夹具提交 `43576cb4a3d709136b2886fb45505a57b4720f9d`，工作负载 SHA-256 为 `177efdf660ca89f5f5bd07a1928816bb6250c3f4ac34fd95e5b02b4cc2129235`，最终普通 HAP SHA-256 为 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`。回执见 `build/acceptance-24-holder/resume31/lua-continued-receipt.json`。

### Python 镜像页：最终普通版与系统浏览器（暖进程）

第 1 至 5 对全部采纳，导航和同轮 PSS 均为 **5/5 对**，拒收 0 对。奇数对普通版先跑，偶数对系统先跑。两侧列为中位数（最小–最大），导航时刻相对导航起点，末列为逐对计算普通版减系统所得差值的中位数。

| 指标 | 最终普通版 | 系统浏览器 6.1.9.351 | 配对差中位数 |
|---|---:|---:|---:|
| responseStart（ms） | 18.5（11.7–39.4） | 46.8（34.8–101.8） | −28.3 |
| DOMContentLoaded 结束（ms） | 282.6（96.5–398.5） | 160.5（123.0–259.5） | +32.0 |
| loadEventEnd（ms） | 283.1（166.5–447.3） | 460.1（447.2–573.5） | −279.3 |
| 暖态进程组 PSS（KiB） | 594,825（594,453–596,408） | 2,568,996（2,553,865–2,576,431） | 系统含原有六窗，普通版仅测试窗，不可比 |

第 1 对的 responseStart、DCL 结束、load 结束，普通版分别为 27.4、284.8、285.1 ms，系统分别为 42.8、133.3、457.5 ms。十臂均有主机负载标记，普通版和系统均为 0/5 升高。

夹具提交 `43576cb4a3d709136b2886fb45505a57b4720f9d`，工作负载 SHA-256 为 `177efdf660ca89f5f5bd07a1928816bb6250c3f4ac34fd95e5b02b4cc2129235`，最终普通 HAP SHA-256 为 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`。回执见 `build/acceptance-24-holder/resume31/python-continued-receipt.json`。
