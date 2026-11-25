# 滚动帧关联与提前请求候选

Ladybird 锁定 d8ecca134，Qt 刷新提示沿用 0006。两个源码引导脚本按文件名顺序应用补丁，包括网页侧 scroll-frame-identity.patch 与 Qt 侧 scroll-stride-copy.patch、scroll-vsync-ahead.patch。CompositorPresentationClient 和 HubClient 的消息布局同时更新，打包须配套更新发送、接收两端。

旧 HiTrace 复算使用 scripts/profile-scroll-traces.py。Ladybird PID 61917 的页面表面匹配 103/104 帧，呈现间隔 P50/P95 为 33.395/50.085 ms。100 个同接收器周期中，窗口 flush 返回到下次请求进入 RenderService 为 17.784/33.862 ms。请求处理自身为 0.005/0.021 ms。现有数据支持试验提前请求，17.784 ms 内的网页记录、排队和调度份额仍待实测。

## 帧号与分段

应用计数器名为 LB12/阶段/上下文/关联值。网页记录和合成尝试各自在其进程内分配单调递增的标识。20/21 包住网页显示列表记录，22 用上下文和列表版本连接发送，23 记录合成器收到该版本。24/25 包住 prepare_frame，26 为提交返回，27 为位图发送，28 为取消。1 为 Hub 收到位图，32 和 29 为 Hub 投递和 Qt 应用收到接受通知。纯滚动可以复用上个列表，列表可能在采集前已生成。重复或缺失的发送不用于推算列表传输时间。

2/3 为 Qt 绘制，4 为 flush 入队，5–9 覆盖表面更新、位图复制和原生提交返回。10–12 表示替换或跳过。13/14 将帧绑定到窗口接收器和该接收器的请求序号。30 在原生 RequestFrame 调用前打点，31 在原生回调线程入口打点。回调归属要求同一 PID、接收器及唯一待处理请求。合并、重复绘制、取消及缺失端点保留在明细或排除计数中。应用回调到屏幕物理发光仍没有测量点。

每次采集输出 frame-chain.json。gapOverlapMs 只统计下一请求可唯一连接到的帧与空档的时间交集，gapUncoveredMs 保留剩余墙钟时间。submittedToPublish 和位图传输包含异步等待及线程调度。旧 trace 的终点是 RS 进入请求处理，新 trace 的终点是客户端调用，比较时须保留这个差异。

## 采集与回退

主代理在含此提交的工作树根目录运行以下命令。DEVICE 为指定设备，CONDITIONS 为该设备有效的空闲保活 JSON。示例用此前已签名的冻结候选，D 可改为含同样交付结构的新包目录。restore 从 D 的同级 device-batch-release 目录读取对应基础包并核对 baseSha256。普通、GPU 各自安装、采集、恢复。

~~~sh
: "${DEVICE:?指定设备}" "${CONDITIONS:?指定保活 JSON}"
D="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/build/scroll12.iYR699zW"
M=scripts/scroll-ab/measure.py
E=normal  # GPU 版用 gpu
python3 "$M" install "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D" --early-pairs --frame-ids
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D" --early-pairs
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D"
python3 "$M" restore "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
~~~

第一组打开 app HiTrace 并校验跨进程链，第二组用于判定提前请求收益，第三组沿用 120 Hz 与复制的独立对照。每项六对，三对 OFF→ON、三对 ON→OFF。每对有自己的 OFF。补采时带相同的开关及 --session 会话目录 --pair 02-early。提前请求使用 --performance-early-vsync=on/off，窗口回读 earlyVsyncActive 与本轮 PID、run ID 和前后设置哈希一同验证。GPU 组启用页面 GPU，Qt 最终窗口与普通组同走软件 VSync 路径。立即提交和 GL 共享窗口不在此实验范围内。

提前请求仅在非空 beginPaint 且窗口已有软件接收器时发起。同一接收器在 Qt 线程处理回调前合并请求。空回调不生成下一请求，后续 dirty flush 仍可正常申请。窗口重建会使旧回调的弱引用失效。默认关闭。

发布选取命令中的 NORMAL 和 GPU 为相应版本无 app 标记的完整会话，SRC 为准备打包的集成树。双包全部六对均提升 intervalFps 且每包 P95 帧间隔的成对差中位数不大于零，才启用该候选。回退写回三项全关。去掉 --early-pairs 并传入刷新/复制会话，可按原规则选取这两项。

~~~sh
python3 scripts/scroll-ab/select_release.py select --early-pairs --normal "$NORMAL" --gpu "$GPU" --source "$SRC"
python3 scripts/scroll-ab/select_release.py rollback --source "$SRC"
~~~

此前在 f4ab5b4 加 2987b8c 上制作的冻结候选已做 arm64 交叉链接、签名验证与 HAP 条目比较。这些回执仅对应当时的包。发布选取脚本锁定已登记的候选哈希；新统一包需先登记、再独立采集。帧标记覆盖率、视觉效果、耗电和收益仍待目标系统验证。
