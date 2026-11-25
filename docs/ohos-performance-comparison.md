# HAD-W32 浏览器性能对照方法

最终包对系统浏览器、最终包对 0047 的离线验收见[汇总命令与采集索引格式](final-performance-report.md)。

无线 HDC 已通过 bm dump -a 查实系统浏览器为 com.huawei.hmos.browser，Ladybird 为 moe.kiwi.ladybird。原始包名记录在 build/upstream-device-browser-bundles.txt。本文为测量协议，基线数据待采集。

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

## 三个真实站点的本地镜像

同一 0047 HAP、设备及外窗条件下，两端均用 Navigation Timing Level 2 回传 loadEventEnd。下列数值为五轮中位数（最小–最大），单位 ms。镜像使用锁定的文档正文与本地静态资源，结果适用于这三份页面。

| 页面 | Ladybird | 系统浏览器 |
| --- | ---: | ---: |
| Go 语言规范 | 699.2（666.6–797.3） | 1070.5（1062.6–1083.2） |
| Lua 手册 | 879.1（840.6–913.5） | 1161.3（1149.6–1174.0） |
| Python 教程 | 627.1（618.0–636.9） | 879.6（876.0–892.6） |

build/device-batch-mirror-{go,lua,python}/paired-stats.json 保存汇总。Python 第五对首次启动遇到恢复标签提示，未到达测试入口；该次没有计时。补采在 build/device-batch-mirror-python-pair5，combined.json 将前四对与补采的第五对合并。三个页面的原始回传在 build/device-batch-mirrors-results，文件名标出页面、轮次和浏览器。系统浏览器保留本轮访问的本机测试 URL 与既有标签。

