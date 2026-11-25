# 0050 · 冻结版滚动剖析与软件窗口刷新率实验

该实验对应最终候选的 Qt 补丁 `0006-ohos-window-vsync-rate-hint.patch`。下文 0050 为原实验编号。

两次独立滚动采集中，Ladybird 连续呈现的中位周期为 33.39 ms，系统浏览器为 8.34 ms。最大的可见差异出现在生产者收到 VSync 到它再次请求 VSync 的区间。Ladybird 中位耗时 26.20 ms，系统浏览器为 0.27 ms。0050 针对另一段可独立调节的等待，即窗口已经请求下一次 VSync 后，系统何时交付回调。

## 完整 trace 的测量

在移植仓库根目录运行 `python3 scripts/profile-scroll-traces.py build/accept-final-d8ecca134-device`。脚本读取两份原始 `trace.txt`，重新关联指定 Surface 的 acquire、合成提交及 present fence 完成时间。同步区间按线程配对嵌套 B/E；跨线程 VSync 以同名接收器的请求与下一次接收配对。统计覆盖整份采集。下表每格为中位 / P95（毫秒），括号为样本数。阶段允许嵌套或跨帧流水，分位数不能求和还原总帧时长。

| 区间 | Ladybird | 系统浏览器 |
|---|---:|---:|
| 相邻呈现栅栏完成 | 33.395 / 50.085（102） | 8.336 / 8.751（562） |
| 同一窗口接收器的回调周期 | 33.332 / 50.070（106） | 8.328 / 8.556（579） |
| 回调到下一次请求进入 RS | 26.198 / 40.402（106） | 0.268 / 0.489（580） |
| 请求进入 RS 到回调接收 | 7.937 / 13.474（107） | 8.068 / 8.323（580） |
| 请求 VSync 的 RS IPC 服务端处理 | 0.005 / 0.021（107） | 0.004 / 0.009（581） |
| 生产者 NativeWindowFlushBuffer | 0.225 / 0.400（104） | 0.313 / 0.365（566） |
| 目标队列 FlushBuffer 的 RS IPC 服务端处理 | 0.058 / 0.083（104） | 0.043 / 0.056（566） |

Ladybird 的 104 次 acquire 中匹配 103 次呈现，平均 27.57 fps，关联提交全部标为 60 Hz。系统浏览器 565 次中匹配 563 次，平均 117.27 fps，关联提交全部标为 120 Hz。平均 fps 使用首末匹配栅栏的时间差计算。两次采集时长、实际刷新档与合成路线不同，系统浏览器仅供定位差异。

**绘制与合成。** Ladybird 的 Qt 主线程从 release fence 已就绪到开始 flush，共 104 段，2.965 / 5.158 ms；这段包含映射、像素搬运及可能的调度。RS 的 `RenderFrame` 共 105 段，3.619 / 5.835 ms。系统浏览器有 563 段 `DoDirectComposition`，0.281 / 0.513 ms，另有 7 段 `RenderFrame`；生产进程的 574 段 `vkQueueSubmit` 为 1.133 / 1.195 ms。它们分别计量线程上标记的墙钟区间，GPU 执行、网页布局和 Qt paintEvent 的独占 CPU 时间仍未知。

**IPC 与生产节奏。** Ladybird 有 100 轮能在回调和下次请求之间定位到 Qt flush 完成；从完成到下次请求仍有 17.784 / 33.862 ms。系统浏览器能在前一帧提交完成前请求下一次回调。两边可见的 RS IPC 服务端处理均远小于上述空档。采集缺少冻结版网页绘制、Ladybird 内部跨进程消息及调度唤醒的逐帧关联标记，无法把这 17.784 ms 再分摊给 WebContent、Compositor、Qt 或 IPC 往返。

## 独立开关及回退

在性能设置中勾选“软件窗口优先请求 120 Hz（需使用 VSync 提交）”，完全退出并重启。默认关闭。Qt 在创建与软件窗口关联的原生 VSync 接收器时，一次性请求 30–120 Hz、期望 120 Hz，仍按有待提交内容时才请求下一帧。系统决定实际档位。关闭后重启即可恢复。启用已有的立即提交路径时，绕开 VSync 的窗口不会使用此提示。API 缺失或返回错误时记录告警并继续常规提交。

107 次 Ladybird 请求中，有 44 次从请求进入 RS 到回调接收超过当次通告周期的一半。若请求时刻和刷新相位不变，这些请求有机会利用中间的刷新槽。提示能否改变系统档位、是否减少等待，以及更高刷新率的功耗代价，均需后续同设备 A/B 验证。该实验直接针对约 8 ms 的请求后等待，较长的生产侧区间仍待进一步归因。

## 主机与交叉编译边界

使用 `--painting high-refresh` 在软件窗口 VSync 路径采集开启组，对照组使用相同参数并追加 `--high-refresh-window off`。两组均可加 `--scroll`。采集器给每轮 Ladybird 传入唯一的 `--diagnostic-run-id` 和一次性参数 `--performance-high-refresh=on|off`，记录启动、结束时的保存值、有效值和两者是否有差异。首尾分别计算 `browser-performance-options.json` 和 `browser-experimental.json` 的原始字节 SHA-256，明确缺失单独记录。changedSettings 为空代表两次快照相同，文件状态变化或无法核实均使验证失败。

每个 Ladybird 行的 `windowRefresh0050` 保存 run ID、请求值、前后哈希、首尾 PID、启动器实际值、用户保存值与软件窗口 VSync 状态。报告 run ID 不匹配、进程变化、窗口绕过 VSync 或哈希变化时该轮不能通过。此处有效值指启动器配置与窗口提交路径；实际呈现刷新档位见滚动样本的 `scroll.refreshHz`。

- 主机输入为 `scroll-ladybird-trace/trace.txt`（SHA-256 `4f5b2f07a7afd7bea5650a35b2e677b45d5ff156a28560d6efefe1db26918816`）与 `scroll-system-probe/trace.txt`（`ac1a504f74bd1655b8080c492a0c7a7001b1ac3af181a906dc744c2b05af2ef8`）。
- 基于移植仓库 `8f165a5` 和冻结 Qt `025bdad181de241e81bf853c8a2d7bf3d19261a9`，在独立源树重放 4 个已提交 Qt 补丁与 0050，并比对重放后的改动源文件。
- 读取现有 Qt 和普通包 Ninja 参数，独立编译改动的 Qt VSync 与浏览器启动器翻译单元，复用只读生成头、未改对象和依赖，重新链接 `libqohos.so` 和 `libqt_widgets_probe.so`。两者均为 AArch64 ELF；插件保留原生 RequestFrame 依赖，可选刷新率 API 通过运行时符号查询调用。
- 主机 Qt 离屏设置布局测试通过。另抽取实际提示代码，使用主机 Qt 与 SDK 声明，在可选符号存在或缺失、开关关闭或开启、API 接受或拒绝的 6 组组合中检查调用次数、参数和回退告警。系统档位选择及真实设备行为超出替身覆盖范围。本次未制作 HAP，未操作真机，也未获得优化后 FPS。
