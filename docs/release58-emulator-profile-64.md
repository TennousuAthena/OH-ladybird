# 最终普通包与 GPU 包的模拟器热点（#64.1）

分析对象为 2026-11-26 的 ARM64 四核 2in1 模拟器。两个签名包的源码版本为 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。普通包 SHA-256 为 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`，GPU 包为 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`。下文的「GPU」标识安装包；绘制后端和实际启用的选项以本格 loader 回执为准。

## #65 滚动调用者与候选选择

**#66 上限估算。** 把目标调用在 QtMainThread 的样本占比，乘以该线程在同一页面时间窗占全系统非空闲 CPU 时间的比例。假设能省去该调用的全部工作，窗口矩形填底在普通包两轮的估算上限为 **2.62%–3.30%**，Qt backing store 清透明为 **3.20%–3.30%**。只取已识别项目进程作分母，分别为 4.64%–5.15% 和 5.15%–5.67%。这些是小样本的 CPU 预算，不能换算成 FPS；GPU 包默认态只有叶地址，无法按普通包比例拆分调用者。[两包、分母与复算命令](perf-candidates/65-cpu-ceilings.md) · [下一版 Qt 层候选评估](perf-candidates/66-opaque-surface.md)

在最终普通包的单进程 FP 录制中，程序化滚动第 30–210 帧覆盖 3.003 秒。QtMainThread 的 99 个窗内样本中，32 个 memcpy 分属两个操作：21 个在平台 backing store 刷新原生窗口，11 个在网页视图将位图绘入 Qt 绘图目标。23 个 qt_memfill32 则分为 Qt backing store 开始绘制时清理 10 个、BrowserWindow 显式填底 10 个、窗口圆角绘制 3 个。没有样本把这些填充归到网页控件的 autoFillBackground。FP 的相邻帧可能越过内联或无帧指针的函数。[逐样本复算与指令核验](release58-qt-stacks-65.md) · [源码与缓冲生命周期](release58-qt-paint-source-65.md)

另一次 3.002 秒的 DWARF 窗口有 97 个 QtMainThread 样本。25 个 memcpy 均核到了调用指令：10 个来自平台 flushImmediate 的复制回调，15 个来自网页视图绘制中的 blitImage。28 个 qt_memfill32 里，11 个在 backing store 开始绘制，9 个在窗口填底，8 个在圆角绘制。53 条目标栈均保留了无法命名的线程根部 musl 帧。两次独立采样的分母分别保留。

仅窗口自身同一次 paintEvent 的两次同色覆盖进入实验。候选保留圆角、边线和回退，仅在同一不透明纯色、单位变换和栅格画引擎等条件成立时跳过中央预填。其直接目标最多涉及上述 FP 10/99 或 DWARF 9/97 的部分 CPU 工作。窗口暴露、尺寸变化及非纯色背景仍需检查。平台复制还承担新缓冲及历史损伤补拷，网页视图绘制则把位图写到另一个目标，两个 memcpy 操作都缺少可安全删除的证据。[候选实现、适用条件与风险](perf-candidates/65-rounded-window-prefill.md)

早先两个默认态批次各有 8 次 mmap 拒绝，16 个对应 PID 均在页面时间窗内仍有调度。新批次的同一滚动窗口采到 Browser 99、Compositor 66、WebContent 7 个样本；另一个 WebContent 并发 mmap 失败，单独附加成功，三次读取的进程启动时间一致。可以排除该次失败由 PID 切换造成，具体内核限制仍未确认。各角色的叶排名只代表本批有样本的角色。[分批覆盖和缺样核验](release58-hiperf-64.md)

### 圆角窗口预填的实测结果

**模拟器相对值，不得与真机或系统浏览器比较。** 在同一二合一实例上，A 是最终普通包 a5a85388，B 是独立实验包 3c6ef70c。AB、BA 各五个有效对，均关闭周期 PNG，按同一页面窗与系统呈现栅栏复算。表内为中位数（最小至最大），最后一列先逐对取 B−A。

| 指标 | A 基线 | B 候选 | 配对差 |
|---|---:|---:|---:|
| 窗内栅栏完成数/秒（FPS） | 50.76（45.40 至 53.08） | 48.21（42.41 至 54.34） | −2.55（−7.97 至 +3.80） |
| 呈现间隔 P95（ms） | 35.00（32.13 至 44.95） | 38.37（30.58 至 46.39） | +1.80（−3.71 至 +9.46） |

AB 五对的 FPS 差中位数为 −2.66，P95 差为 +2.38 ms；BA 五对分别为 −2.44、+0.61 ms。两种顺序的中位数均未显示收益。十对终点正文均逐像素相同。首批第六、七对的 A 臂截图中浏览器窗呈灰白、窗外桌面可见，首次有效 8/10。两份原图已保留，再按原次序各重跑完整一对。单张终点图无法确定灰白窗口的原因，也不能证明逐帧绘制正确。主机 Qt 光栅另有 165 组像素对照通过。[像素对照](perf-candidates/65-prefill-raster.md) · [逐臂栅栏与像素回放](perf-candidates/paint-pair-replay.md)

本次保留实验补丁供复核，正式双包继续使用原实现。GPU 包和普通包默认均请求 CPU 绘制。评估 GPU 路径需在 HAD-W32 上用同一 GPU 包切换普通网页 GPU 绘制、冷启动并确认实际后端。历史真机的最大已知差距仍是滚动和 Speedometer，release58 仅有构建级优化，真机收益待测。[真机对照步骤](device-rerun-47.md#64-真机调优-ab待测)

另核对十对终点的四角与边带，每对 126,656 个像素全部一致。窗口截图记录了形态，未记录每次 paintEvent 的候选分支命中；因而这十对衡量两个包的端到端表现，不能将差值解释成一次填色的成本。[窗口外围、失败原图索引和逐对时间线](perf-candidates/65-window-edge-results.md)

**#67 窗口状态像素判据未通过。** 两包使用同一 URL 和页面。按包含浏览器工具栏的完整窗口比较，首个稳定画面、缩放后、还原、查找栏打开及关闭各有 2,173 个像素不同，最大化后为 2,150 个；这些稳定截图的差异均位于地址栏范围。两包在首文档响应放行前也有窗口截图，相差 3,462 个像素。上述差异均计入失败。合成后截图无法单独确定原因，现有候选仅作分析，不推荐采用。十对滚动终点正文和边带的相同比较保留为更窄的观察。[窗口状态与逐像素复算](perf-candidates/67-window-states.md)

## 默认态热点排序

按页面步骤总时长看，两包都应先查 React 图表缩放，再查 Todo 批量完成。两步都以 Sync 为主。News 三次导航和 React 平移则以 Async 为主。按线程 CPU 看，六个 Speedometer 窗口均为 WebContent 主线程第一，两个滚动窗口均为 Browser 的 QtMainThread 第一。八格 loader 的 paintingBackendRequested 都是 CPU。

下表取默认态首轮完整页面及 trace 的同批八格。每格为 **total / Sync / Async** 的中位数，单位 ms。

| 子项与步骤 | 普通包 | GPU 包 |
|---|---:|---:|
| React · ZoomTheChart | 151.58 / 149.07 / 2.31 | 145.38 / 143.04 / 2.13 |
| React · Render | 62.27 / 52.35 / 8.08 | 60.80 / 53.33 / 7.56 |
| React · PanTheChart | 55.15 / 10.53 / 44.28 | 53.49 / 8.46 / 43.32 |
| Todo · CompletingAllItems | 102.47 / 95.80 / 7.36 | 121.32 / 112.64 / 6.19 |
| Todo · Adding100Items | 85.79 / 80.87 / 5.39 | 79.70 / 72.82 / 6.23 |
| Todo · DeletingAllItems | 58.07 / 56.19 / 1.69 | 61.20 / 59.22 / 1.84 |
| News · NavigateToUS | 49.68 / 19.20 / 30.15 | 58.40 / 22.22 / 36.84 |
| News · NavigateToPolitics | 49.62 / 18.58 / 29.00 | 57.92 / 23.27 / 33.21 |
| News · NavigateToWorld | 48.98 / 19.55 / 29.80 | 56.97 / 24.59 / 32.74 |

下表按同一页面窗口重算调度 CPU，单位 ms，取整。表内三列分别累计该角色的全部线程。八格都被 trace 完整覆盖，窗内相邻切换的 TID 不匹配数均为零。

| 包与负载 | 窗口 | WebContent | Browser | Compositor | 第一线程及 CPU |
|---|---:|---:|---:|---:|---|
| 普通 React | 3174 | 3184 | 557 | 1072 | WebContent 主线程 2228 |
| GPU React | 2930 | 2780 | 513 | 1054 | WebContent 主线程 2116 |
| 普通 Todo | 5038 | 2595 | 670 | 785 | WebContent 主线程 2111 |
| GPU Todo | 4944 | 2613 | 609 | 750 | WebContent 主线程 2167 |
| 普通 News | 4224 | 2090 | 1163 | 743 | WebContent 主线程 1431 |
| GPU News | 4549 | 2330 | 1210 | 687 | WebContent 主线程 1567 |
| 普通滚动 | 3004 | 111 | 1000 | 678 | QtMainThread 946 |
| GPU 滚动 | 2998 | 128 | 1065 | 741 | QtMainThread 1008 |

默认态第二轮 052114 独立复现了第一线程排序。普通/GPU 的 WebContent 主线程在 React 为 2423/2156 ms，Todo 为 2630/2464 ms，News 为 1474/1462 ms；滚动的 QtMainThread 为 1005/927 ms。React 缩放 Sync 中位数为 186.18/145.41 ms，Todo 批量完成为 139.26/129.71 ms。两轮间的变幅说明单次八迭代不能代表包型收益。两轮分别计算，未拼接进程分母。

## 滚动呈现

两包都收到可信点击，同一页面视口 1193 × 776、DPR 约 1.9，从第 30 帧 y=480 到第 210 帧 y=3360，各有 180 个 rAF 间隔。页面 rAF P95 均为 16.670 ms。同时，应用窗口对应的呈现栅栏间隔 P95 均超过 31 ms。

| 包 | 焦点窗口 / Surface 节点 | 窗内取得 / 匹配栅栏 | 窗内等待完成数 | 完成数 / 窗长 | 栅栏间隔 P50 / P95 |
|---|---|---:|---:|---:|---:|
| 普通 | 71 / 12983686135843 | 164 / 164 | 163 | 54.26 FPS | 15.921 / 31.065 ms |
| GPU | 76 / 23055384444963 | 165 / 165 | 164 | 54.70 FPS | 15.850 / 31.361 ms |

第二轮 052114 用同一算法独立复算。普通窗口 72、节点 13112535154723，151/151 笔匹配，窗内完成 149 笔，47.54 FPS，栅栏间隔 P95 为 37.091 ms。GPU 窗口 76、节点 22806276341795，159/159 笔匹配，窗内完成 157 笔，50.94 FPS，P95 为 35.626 ms。这一轮的两个页面 rAF P95 仍约 16.67 ms。

用点击时的窗口号匹配 WindowScene_ladybird，再从同一 FLId 找到节点高 32 位等于本轮 Browser PID 的唯一 Surface。对 trace 中匿名的线程前缀，仅在同一 TGID/TID 的调度名唯一时还原 CompThread_0 或 PresentFence_0。原始文件保持逐字节可复核。复用既有分析器按 acquire 时间戳、提交 vsyncId、fence ID 和等待结束配对。最后一笔窗内 acquire 对应的等待在窗外结束，因此两行的完成数各少一。P50/P95 按全部匹配帧的相邻等待结束时间计算。此处测得模拟器合成管线的栅栏等待结束，物理屏幕扫描及输入到光子的延迟未测。

在仓库根目录离线回放，输出含逐帧 buffer、vsync、fence 和时间戳：

```sh
python3 docs/evidence/profile64-scroll-fences.py build/emulator-default-64/run-{051814,052114}/{normal,gpu}/scroll
```

## 窗内叶 PC 与修法条件

默认态归档提交 `cf6c3d1` 包含两轮 16 个页面窗口，逐 PID 附加和采样情况均可查。符号还原提交 `f421605` 将十秒录制的 3719 个样本裁到窗内 3531 个，其中 803 个未解析（790 个在内核）。有的 PID 缓冲映射失败，不能用零补值。核验入口见[默认态原件与哈希](evidence/emulator-default-64/README.md)和[逐 PID、TID 的完整符号排序](release58-hiperf-64.md)。

跨包重复出现的滚动叶是 **memcpy 和 qt_memfill32**。普通 051814 的 QtMainThread 分别为 **36/93、23/93**，GPU 052114 为 **30/89、19/89**，内核未解析分别为 30/93 和 35/89。两包 Compositor 还采到 Skia NEON 的装载、存储及填充。React 052114 的 WebContent 分别有 310/280 个窗内样本，其中 LibJS 汇编分派为 67/57 个，另可辨认 GetById、Call 标签及 Rust 属性描述符查找。该证据把解释器工作定位到整组 React 运行；具体缩放步骤仍需单独标时。

1. **滚动的拷贝与绘制。** 普通包 93 个 Browser 样本均来自 QtMainThread，36 个为 memcpy，23 个落在同一 Qt6Gui 偏移 0x6bba20，30 个为未展开的内核 PC。两包 Compositor 的 Skia 样本分别为 48/66、64/70。若调用栈和缓冲区标识证明同一帧、同一区域重复拷贝，可试作一次有边界的脏区更新。须覆盖窗口暴露、遮挡恢复、DPR 变化和缓冲复用，防止漏绘或读取旧像素。单个 memcpy 叶不能确定源、目的或可省字节数。
2. **React 与 Todo 的同步阶段。** React 两包首轮活跃 WebContent 附加均失败，但其调度 CPU 与缩放步骤的 Sync 分别可验证。普通 Todo 的 WebContent 窗内 241 个样本，159 个落在 liblagom-web.so，设备已识别的 rust_html_fragment_scan 有 4 个。News 两包 WebContent 样本中该库为 156/190、163/213。同一 ELF 含解释器与页面实现，不能按库名将其全部归为布局。只有按步骤取栈、重复命中同一属性查找、SVG 几何更新或 DOM 失效路径时，才试作该路径的缓存或合并。复核对象身份、失效条件、同步布局读取和事件可见顺序。
3. **News 导航与 React 平移的异步阶段。** 六个导航时间分解和两个平移时间分解均有较长 Async。只有把具体步骤与提交、唤醒、栅栏时间对齐，并看见重复的空转或错过提交时机，才考虑合并唤醒或改变提交时点。Async 内可包含框架等待及调度；改变时点可能增加输入延迟或漏帧。滚动的栅栏分布不能代替新闻导航的呈现证据。

## 取证口径

- 主排名取 `build/emulator-default-64/run-051814/{normal,gpu}/<子项>/`。每格核对 `case.json` 的包哈希、URL、runId，`loader.json` 的 initialUrl、diagnosticRunId、PID 和 `periodicSnapshotsEnabled=false`，以及对应的 `result.json`。保留 runId 只为关联当轮证据。
- Speedometer 3.1 的三个子集各自运行一次，每次八次迭代。每一步的 total、Sync、Async 各自取八次中位数，所以表内两相中位数相加可以与 total 中位数不同。Sync、Async 都是框架定义的经过时间。一个窗口包含整组八次迭代、迭代间隙及调度等待；页面未写出每步的绝对时标，不能把窗口里的 PC 指派给某一步。
- 将设备 trace 的 `trace_event_clock_sync: realtime_ts` 对齐到设备页面的 `startMs/endMs`，滚动用 `begin/end.wallMs`。在每个 CPU 上匹配相邻 `sched_switch` 的切入和切出 TID，仅累计和窗口相交的运行段。按当轮 TGID、`roles.json` 和 TID 汇总。多核运行时间可相加并超过墙钟时间；全系统还有其他进程。
- hiperf 按 PID 附加，`sw-cpu-clock`、99 Hz、monotonic 时钟，截取同一页面时间窗，分母为该 PID 在窗内的样本数。十秒整段报告还包含页前后活动。样本只有叶 PC；同一进程内的多个线程可以贡献样本。显式保留内核、无符号和附加失败。解析应用地址时，按该 PID 的 MMAP2 求文件偏移，再按匹配包 ELF 的可执行 PT_LOAD 转成虚拟地址；不把绝对 PC 或裸文件偏移送进另一包的符号表。

## 为什么诊断批次单列

`probes/browser/main.cpp` 的五秒 Qt 定时器在 `periodic_snapshots_enabled()` 成立时执行 `window->grab().save(..., "PNG")`，然后提交文件；同一实现把开关写入 loader 回执。诊断批 `build/emulator-profile-64/run-051030` 的六个子项及 `run-051314` 的双包滚动都记录了 true。后者 rAF P95 为普通 33.330、GPU 33.335 ms，最大间隔分别为 75.295、72.045 ms。它们记录了诊断条件下的结果。运行次序、采样开销和模拟器状态也可能变化，关闭前后的差值不能用来估算 PNG 自身耗时或产品优化收益。

`run-050440` 的六个单迭代子项整段 trace 均将 QtMainThread 排第一，但普通包页面放行至 POST 仅约 0.43–0.51 秒，trace 约十秒，旧 PID 使 hiperf 附加失败。该批两个滚动缺可信完成回执。`run-051659` 的 Browser 单独采样仍开周期 PNG。以上均排除在主排名之外。诊断原件归档于 `docs/evidence/emulator-profile-64/`，随附的 `verify.py --full` 可核验本机大文件。
