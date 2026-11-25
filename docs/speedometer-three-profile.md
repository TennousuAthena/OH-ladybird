# Speedometer 3.1 三项剖析与回退实验（主机部分为 Sanitizer 诊断）

主机耗时、采样与 A/B 均来自 Sanitizer 诊断构建，原优化收益判定已撤回。冻结 0047 真机的历史墙钟单列保留。

2026-11-25。0047 已存的五对真机结果把最大差距定位到 SVG 的缩放、NewsSite 的三个导航步骤和 jQuery 的完成待办步骤。主机原生 Qt 的解释器剖析进一步区分了三者。SVG 的滚轮回调和 NewsSite 的菜单切换都在同步读几何时付出明显代价。jQuery 的主要可见路径是脚本反复替换列表的 HTML，再解析片段并构造 DOM。显示列表接收和合成器栅格化在三项都可观测，现有数据不足以把真机与系统浏览器的差距分摊给四个子系统。

## 冻结 0047 的已存墙钟

每端五轮，每轮十次。各列先取轮内中位数，再取五轮中位数，单位 ms。步骤中位数不能相加复原整项中位数。

| 子项 | 整项 Ladybird / 系统 | 差距集中处（Ladybird / 系统） |
|---|---:|---|
| React-Stockcharts-SVG | 743.9 / 170.4 | ZoomTheChart Sync 461.5 / 71.8，单个步骤相差 389.7。PanTheChart Async 101.1 / 28.5。 |
| NewsSite-Next | 625.8 / 220.8 | US、World、Politics 的 Sync 依次为 85.9 / 41.9、90.1 / 33.0、87.8 / 30.6。Async 为 122.8 / 40.5、109.8 / 37.2、117.8 / 37.4。 |
| TodoMVC-jQuery | 639.3 / 273.2 | CompletingAllItems Sync 267.7 / 114.9。另有 Adding100Items Sync 180.2 / 73.9 与 DeletingAllItems Sync 144.9 / 64.7。 |

原始配对索引在 `build/speedometer-ipc0047-five/summary.json`，按 runId 读取同仓库已有结果。运行 `python3 scripts/report-speedometer-rounds.py` 可重算所有步骤。官方默认 rAF 模式在回调中计量 `test.run(page)`。Async 从该调用完成后起算，计入定时器调度间隔，直至读取子文档 body 的边界框返回。

## 主机 Sanitizer 诊断

Apple M6、macOS 27.2.1、Qt 6.12.0、1200×747 CSS px、DPR 2，官方 iframe 800×600。WebKit 发布树 `f67a67ef89ac4fd2bd53febfabfc0a326951da4c`，Ladybird `d8ecca134`，原始 macOS Sanitizer 包的 helper，使用真实 Qt 前端与上游 main 重新链接。每项启动临时配置，使用回环随机端口，同一负载连续十个迭代，包含首迭代，不额外预热。0047 的 aarch64-linux-ohos LibJS Cargo 构建指纹只有 `allocator`。主归因采用主机 `LIBJS_JIT=off`；主机仍使用 Mach IPC、不同的图形后端与线程调度。

| 解释器诊断轮 | SVG | NewsSite | jQuery |
|---|---:|---:|---:|
| WebContent 主线程命中 JS 调用或解释器入口的样本 | 1857 | 1254 | 2099 |
| 栈顶可命名为 JS 运行时的样本 | 181 | 81 | 148 |
| 主线程进入样式或布局更新 / 同时命中 JS 的样本 | 674 / 624 | 728 / 601 | 108 / 76 |
| 主线程进入 innerHTML setter / 快速片段构造的样本 | 6 / 0 | 3 / 0 | 1233 / 945 |
| Compositor 进入 Skia / 同时在 IPC 消息分发栈内 | 421 / 171 | 487 / 223 | 331 / 157 |

macOS `sample` 间隔 2 ms。按进程父子关系挑选本轮全部 WebContent 和 Compositor，覆盖启动、资源加载、十次迭代及结果页。同一线程同一栈同一类别只计一次。列中的交集不可重复计费，跨线程和跨进程样本也不能相加为墙钟。JS 栈顶计数仅包括可辨识符号，未符号化的叶节点和通用分配器各自保留原样。空闲线程、调度暂停及 syscall 等待也能被采到，样本数不作 CPU 毫秒换算。

另在诊断副本中，只对官方 Sync 回调期间的两个 JS 可见接口 `getBoundingClientRect`、`elementFromPoint` 计时，涵盖父页及子帧，嵌套调用只计外层。诊断 A/B 使用原始 runner 和工作负载。以下为同时采样的解释器诊断轮十次中位数。

- SVG 的 15 次 wheel 派发对应 15 次几何调用，合计 174.2 ms，整个 Zoom Sync 为 324.4 ms。平移步骤仅 5 次、0.9 ms。几何 API 的时间涵盖原生同步更新和调用开销。
- NewsSite 每个步骤打开和关闭菜单各 25 次，再点击导航。每一步都做 51 次显式 layout，每次执行两种读取。US、World、Politics 各记录 102 次，分别用去 34.2 / 48.5、33.6 / 50.4、34.5 / 48.3 ms（几何 / Sync）。
- jQuery 三步通过上述两个接口的调用数均为零；内部依然采到样式与布局。官方应用每次切换都调用模板并替换列表。快速片段路径的 945 个样本表明 DOM 创建值得单独核查。JS 包含时间同时覆盖这些原生操作。

## 绘制与 IPC

解释器诊断轮直接读取 Compositor 的成功显示列表更新日志。字节为安装后的逻辑列表大小，重复使用的块也计入。adopt 和 install 是接收处理器两个连续区间的墙钟累加。Skia 样本则覆盖栅格化等绘制调用，两种度量不能相加。

| 指标 | SVG | NewsSite | jQuery |
|---|---:|---:|---:|
| 成功列表更新数 | 118 | 138 | 126 |
| 逻辑字节 / 实发块数 | 8,645,304 / 141 | 2,746,160 / 1545 | 581,280 / 241 |
| adopt / install 合计 ms | 9.10 / 6.23 | 6.44 / 10.95 | 3.84 / 6.15 |
| 单次接收处理的中位数 µs | 68 | 69 | 62 |

独立发送诊断轮仅观察 Qt UI 和 Hub 成功发出的 LibIPC Mach 数据消息。依据传输头与描述符取得数据长度，排除使用相同消息 ID 的启动端口交接。探针记录系统调用墙钟和调用线程 CPU，两者之差包含调度与时钟读取开销，不能单列为等待对端时间。本轮观测发送均为内联，未记录到失败。保持 helper 原签名；WebContent↔Compositor 的全通道发送量、接收线程 CPU、端到端排队时间均未测得。

| UI + Hub 发出的数据消息 | SVG | NewsSite | jQuery |
|---|---:|---:|---:|
| 成功发送 / 有效负载字节 | 901 / 184,911 | 1350 / 396,908 | 1041 / 225,712 |
| 系统调用墙钟 / 线程 CPU，累计 ms | 5.02 / 2.10 | 6.24 / 3.25 | 4.50 / 2.29 |

## 可回退候选

OHOS 构建选项 `OH_LADYBIRD_EXPERIMENT_WEB_GC_TWO_THREADS` 默认 OFF。ON 时 WebContent 的原生入口在加载服务库前设置 `LIBGC_MARKER_THREADS=2`（含堆所属线程），保留显式环境值。OFF 移除该设置。两种配置均已在独立目录交叉链接 AArch64 的 `ohos_service_bootstrap`，导出的七个服务入口一致，仅 ON 引入 `setenv`。没有生成或安装新 HAP。主机 A/B 在浏览器进程树设置环境，OHOS 选项只作用于 WebContent，设备收益待测。

每对用同一构建类型、视口、页面和迭代数。各格为逐对计算 `候选耗时 / 基线耗时 − 1` 后的中位数，负值表示变快。首项两对 AB、BA，其余三对 AB、BA、AB。共享主机上存在后台负载，只有两至三对，数值未作显著性推断。

| 候选条件 | SVG | NewsSite | jQuery |
|---|---:|---:|---:|
| 主机 JIT 热度阈值 400 → 1600 | −9.8% | +9.4% | +5.7% |
| 主机 JIT，样式线程设为 4 | +0.1% | −1.5% | +0.8% |
| 主机 JIT，编译线程设为 2 | +4.7% | −2.6% | −4.0% |
| 解释器，样式线程设为 1 | +7.9% | −2.7% | +2.4% |
| **解释器，GC 标记线程设为 2** | **−4.3%** | **−2.4%** | **+1.1%** |

GC 候选的三对变化依次为 SVG −27.6%、+2.8%、−4.3%，NewsSite −21.7%、−0.4%、−2.4%，jQuery −12.3%、+1.8%、+1.1%。第一对基线整体偏慢，另两对 jQuery 均退步。这些数值不再用于判定候选收益。在主机解释器 jQuery 的活动 WebContent 中，基线调用树记录了七条 GC marker 辅助线程，候选诊断轮记录到一条，另加堆所属线程。主机 JIT 编译线程实验的 jQuery 三对都缩短，但该选项在冻结 0047 的解释器上没有对应路径。

在独立 OHOS 浏览器服务构建配置中追加 `-DOH_LADYBIRD_EXPERIMENT_WEB_GC_TWO_THREADS=ON`，通过 `cmake --build <独立构建目录> --target ohos_service_bootstrap` 只构建入口库。回退使用 OFF 重建该库。本轮产物 SHA-256 为 OFF `8c26647ef3be11cc94a7aba052bfef131da0b2998571e778db8c0331e5abc0ee`、ON `06774666cbe030b43dff8324308465754885018aec0379cb3486fca46e9dae36`。

## 复跑与原始证据

在有既存 Qt 矩阵对象、校验过的 mac-ci.zip、官方检出和已登录图形会话的本仓库运行。每轮产生独立目录，索引记录配置和原始结果位置。

```sh
bash scripts/run-speedometer-three.sh
```

单独复跑解释器候选用 `python3 scripts/profile-speedometer-qt.py --interpreter --gc-threads 2`。去掉 `--gc-threads 2` 即回到基线。该命令只使用主机 Qt。

归档见同目录 `evidence/speedometer-three/rounds.tar.gz`。包含诊断 A/B 的原始 API JSON、诊断轮调用树、接收日志和发送日志。A/B、C/D、E/F、G/H、I/J 依次对应表中五行。解压后使用 `python3 scripts/summarize-speedometer-profile.py <解压目录>/guesttrace` 复算交集，用 `python3 scripts/report-speedometer-rounds.py <解压目录>/I1 <解压目录>/J1` 复算单对；同一命令读取 `mach-final` 可复核发送指标。一次试跑因 NewsSite 并发加载时本地连接失败而缺少回传，已提高回环服务器监听队列并重跑，失败轮未计入。
