# 0055 普通包滚动实测归因

同一轮 227 个能唯一找到下一帧的空档中，合成器 `prepare_frame` 与空档重叠的时间占 **58.7%**。这是本轮最大可辨识区段。已有轨迹能把它跟 Qt paint、等待绘制和位图投递分开，内部瓦片光栅与图层合成的份额仍待测。

## 样本与筛选

普通包 SHA-256 为 `cbf316773a15dd01a5fe4d75989ec85a8455b83274ebe4ac59fc6b85445dba08`。会话 `normal-swipe-riwz71lm`，首个刷新对的 OFF 臂，run ID 为 `41cf654f6e7d4b93a7e61711d1852916`。启动与结束回执均为软件窗口，刷新提示、连续复制、提前 VSync 全关，前后两个设置文件哈希相同。请求的绘制后端为 CPU，页面 GPU 回读为关闭。该会话使用旧版采集器，仅用于分段诊断。

1. 由归属到浏览器 PID 39253 的滑动回执取得单调时钟区间 329669.258462–329675.838462 秒。保留区间内 Hub 收到位图、合成器发布与 Qt 接收能按同一帧号及位图唯一关联的记录。得到 318 帧，合成器 PID 为 39772。可连接的网页记录来自 PID 39912，显示列表可复用，仅两次不同的网页记录可计时。
2. 以成功 flush 的 stage 9 为起点，以同一接收器随后首次原生请求 stage 30 为终点。272 个周期有此间隔，中位 / P95 为 12.404 / 29.260 ms。再按接收器、请求序号和关联帧数筛去 45 个无法唯一确定下一帧的周期，留下 227 个。跳过、取消及模糊记录的计数单独保留，多个排除条件可能重叠。
3. 仅累加下一帧各段与本空档的交集。按时间排序去重，逐周期校验各段与未覆盖时间之和等于墙钟间隔。占比分母为 227 个空档总和 2919.64 ms。每项分位数使用同一批周期，无交集取零。P95 取升序第 `ceil(0.95 × n)` 个。不同区段的中位数不能相加还原一个典型帧。

| 空档内下一帧的工作 | 中位 ms | P95 ms | 总时间占比 |
|---|---:|---:|---:|
| 合成器 prepare_frame | 7.586 | 12.286 | 58.73% |
| 提交、提交返回至位图发布 | 0.007 / 0.013 | 0.010 / 0.017 | 0.16% |
| 位图投递至 Hub | 0.130 | 0.341 | 1.40% |
| Hub 派发、派发至 Qt 收到 | 0.034 / 0.085 | 0.073 / 0.361 | 1.37% |
| Qt 收到通知至 paint 开始 | 1.721 | 2.890 | 14.06% |
| Qt paint | 1.315 | 2.058 | 10.82% |
| 未覆盖 | 1.349 | 3.378 | 13.46% |
| 整个客户端空档 | **12.345** | **24.448** | **100%** |

为与旧测量核对端点，另取同一 Qt 主线程 stage 5–9 内唯一的 NativeWindowFlushBuffer 返回，以及该次客户端请求至下一次客户端请求之间唯一的同名 RenderService 请求入口。本样本只出现一个 Qt 接收器和一个对应的 RS 请求流（PID 1952）。这 227 个周期按旧端点得到 **12.747 / 24.994 ms**，其中客户端请求到 RS 入口为 0.099 / 0.223 ms。旧轨迹的 17.784 / 33.862 ms 来自另外 100 个周期；两个样本之间不能计算优化收益。

## 复跑

在工作树根目录运行，使用 Python 3.11 或更新版本。精简证据包随仓库提供，可直接离线复算。

~~~sh
python3 scripts/scroll-ab/attribute_prepare.py docs/evidence/scroll-0055-41cf654f
python3 -m unittest discover -s scripts/scroll-ab
~~~

若保留原始设备归档，以下命令从完整 HiTrace 重算，同目录的 frame-chain.json 会逐帧比对。

~~~sh
D="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/build/scroll12.iYR699zW"
T="$D/normal-swipe-riwz71lm/01-refresh/attempt-kyaecjxs/off/1-ladybird/scroll"
python3 scripts/scroll-ab/attribute_prepare.py "$T"
~~~

完整原始轨迹 SHA-256 为 `6bd5290f1166f6e6fa1f4f55098648030b16f20b137297c990a021fdb8f3aa74`。`docs/evidence/scroll-0055-41cf654f/raw-report.json` 记录原始文件计算结果。用 `--archive 新目录` 可重建精简证据。精简包保留 LB12、合成器事件、Qt 主线程用于恢复嵌套的起止事件和 RS 请求入口，省略其他进程活动并简化无关 Qt 范围名称。原始与精简输入的文件哈希、事件总数不同，回归要求逐帧结果摘要、桥接端点及全部时间统计相同。

## prepare_frame 内部的测量边界

318 个完整 prepare_frame 的中位 / P95 为 **8.090 / 13.534 ms**。全量原始文件中识别到的 208674 个事件都是 tracing_mark_write。合成器 PID 的 1462 条均为 LB12，无内部 Skia 起止范围、sched_switch 或设备 GPU 完成时间。已有 PERF PagePainting、PERF SkiaGpu 按窗口累计，缺少逐帧身份；本轮 frameTimelineDiagnostic 关闭。图层代码已有 tiles_rastered 等工作量计数，次数不能换算成毫秒。现阶段不能据此选定瓦片缓存、脏区或图层合成中的任一项做主优化。

下轮可在已应用 0055 的独立引擎树中使用 `scripts/scroll-ab/prepare-phases.patch`。它复用 OH_HiTrace 的 LB12 帧号、上下文和列表版本，不在正式引导序列中。仅在诊断包重建 Compositor，接入原有 `--frame-ids` 采集；首轮保持普通包 CPU 和三项 OFF，与本样本同配置。GPU 版另采并单独统计。

~~~sh
PATCH="$PWD/scripts/scroll-ab/prepare-phases.patch"
git -C "$ENGINE" apply --check "$PATCH" && git -C "$ENGINE" apply "$PATCH"
# 完成诊断构建后回退源码
git -C "$ENGINE" apply -R "$PATCH"
~~~

| LB12 起止阶段 | 实际包围的步骤 |
|---|---|
| 40–41、42–43 | 收集 live_content；计算 frame_damage_for |
| 44–45 | backing_stores.acquire_render_target |
| 46–47 | raster_tiles_of_layers，含该函数内的检查和实际绘制 |
| 48–49 | 更新图层覆盖层、向窗口系统提交子图层及其回退分支 |
| 50–51 | composite_frame_from_layers |
| 52–53 | 有 backing store 的成功路径上 remember_painted_frame |

分析器要求各对事件同帧、同进程、同线程、同上下文、同列表版本，且顺序位于 stage 24–25 内。缺半对、重复或交叠时报错；完全未进入的分支没有样本。提前返回、无 backing store 分支及未打点工作计入残余。对新归档运行同一脚本，按 `preparePhasesInsideGapMs` 的累计墙钟重叠排序，同时核对样本数和未覆盖残余。GPU 版这些值仍为调用线程的墙钟时间。确认最大子段后再选一个改动，用关闭诊断标记的独立配对验证收益。
