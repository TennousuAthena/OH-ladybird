# 滚动帧关联与提前请求候选

Ladybird 锁定 d8ecca134，0054 留给 JetStream 修复，滚动帧关联使用 0055-ohos-scroll-frame-identity.patch。Qt 锁定 025bdad18，0006 刷新提示后依次应用 0007-ohos-scroll-stride-copy.patch 和 0008-ohos-scroll-vsync-ahead.patch。CompositorPresentationClient 和 HubClient 的消息布局同时更新，打包须配套更新发送、接收两端。

在两份干净的冻结源码上分别执行 `bash scripts/bootstrap-ladybird-source.sh` 和 `python3 scripts/bootstrap-qt-source.py`。含 0054、0055 的 Ladybird 序列匹配 47 个补丁，Qt 序列匹配 8 个。重复运行所得 Git tree 相同。Ladybird tree 为 3caf2d1f2d03e6e08734f4c17c299757f24a352a，Qt tree 为 1a2d0b00f3eb9c10f7cc30620b14b7ee7a31160f。

旧 HiTrace 复算使用 scripts/profile-scroll-traces.py。Ladybird PID 61917 的页面表面匹配 103/104 帧，呈现间隔 P50/P95 为 33.395/50.085 ms。100 个同接收器周期中，窗口 flush 返回到下次请求进入 RenderService 为 17.784/33.862 ms。请求处理自身为 0.005/0.021 ms。现有数据支持试验提前请求，17.784 ms 内的网页记录、排队和调度份额仍待实测。

## 帧号与分段

首份普通包 OFF 实测的 227 个可唯一关联空档、原始与精简证据复算命令，以及 prepare_frame 子段诊断入口见[逐帧归因简表](scroll-0055-attribution.md)。

应用计数器名为 LB12/阶段/上下文/关联值。网页记录和合成尝试各自在其进程内分配单调递增的标识。20/21 包住网页显示列表记录，22 用上下文和列表版本连接发送，23 记录合成器收到该版本。24/25 包住 prepare_frame，26 为提交返回，27 为位图发送，28 为取消。1 为 Hub 收到位图，32 和 29 为 Hub 投递和 Qt 应用收到接受通知。纯滚动可以复用上个列表，列表可能在采集前已生成。重复或缺失的发送不用于推算列表传输时间。

2/3 为 Qt 绘制，4 为 flush 入队，5–9 覆盖表面更新、位图复制和原生提交返回。10–12 表示替换或跳过。13/14 将帧绑定到窗口接收器和该接收器的请求序号。30 在原生 RequestFrame 调用前打点，31 在原生回调线程入口打点。回调归属要求同一 PID、接收器及唯一待处理请求。合并、重复绘制、取消及缺失端点保留在明细或排除计数中。应用回调到屏幕物理发光仍没有测量点。

每次采集输出 frame-chain.json。gapOverlapMs 只统计下一请求可唯一连接到的帧与空档的时间交集，gapUncoveredMs 保留剩余墙钟时间。submittedToPublish 和位图传输包含异步等待及线程调度。旧 trace 的终点是 RS 进入请求处理，新 trace 的终点是客户端调用，比较时须保留这个差异。

## 采集与回退

主代理在含此提交的工作树根目录运行。连续接电时可复用该设备的空闲保活回执；首次接管也可确认无人使用后做一次即时回读，将 CONDITIONS 指向返回 0 的时间戳目录里的 result.json。

~~~sh
python3 scripts/check-device-resume.py --scroll --current --device "$DEVICE" --output-dir "$IDLE_DIR"
~~~

只有失去交流供电后恢复才需要两次观察。重新接电后去掉 --current，读取两次，相隔至少 300 秒，期间持续唤醒、自动亮度 OFF，亮度、最近熄屏时间、Last Refresh 均保持一致。安装、timeline、swipe、补采和恢复基础包沿用同一包目录和最新项目输入基线。示例使用此前已签名的冻结候选。restore 从 D 的同级 device-batch-release 读取基础包并核对 baseSha256。

~~~sh
: "${DEVICE:?指定设备}" "${CONDITIONS:?指定保活 JSON}"
D="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/build/scroll12.iYR699zW"
M=scripts/scroll-ab/measure.py
E=normal  # GPU 版用 gpu
python3 "$M" install "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS" --early-pairs --frame-ids
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS" --early-pairs
python3 "$M" swipe "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
python3 "$M" restore "$E" "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
~~~

每个浏览器轮次、脚本点击前后、四次连续滑动前后都记录电源、电池和显示回读。四次滑动作为一个主动输入区间，计时内不插入探针；同时发生的外部触摸无法区分。区间外 Last Refresh 须保持不变。timeline 每轮前后、安装和恢复的入口、覆盖安装前及设置核对后也有检查。离散采样只能发现回读时可见的变化。

条件失败即停，保留失败回执与未完成尝试。亮度回到原值、自动亮度关闭后即可重新核对。脚本点击或滑动后的 Last Refresh 按设备保存，跨普通包、GPU 包与还原操作复用；传回旧回执也不能倒退该值。若无项目输入却发现 Last Refresh 改变，当前尝试失效，主代理确认设备重新交回后可用中断后的 --current 回执重新开始。原会话要求相同亮度。恢复覆盖安装已校验的基础包并比对两个设置文件。离线 summary 和发布选取重查每个浏览器的原始回执。

第一组打开 app HiTrace 并校验跨进程链，第二组用于判定提前请求收益，第三组沿用 120 Hz 与复制的独立对照。每项六对，三对 OFF→ON、三对 ON→OFF。每对有自己的 OFF。补采时带相同的开关及 --session 会话目录 --pair 02-early。提前请求使用 --performance-early-vsync=on/off，窗口回读 earlyVsyncActive 与本轮 PID、run ID 和前后设置哈希一同验证。GPU 组启用页面 GPU，Qt 最终窗口与普通组同走软件 VSync 路径。立即提交和 GL 共享窗口不在此实验范围内。

提前请求仅在非空 beginPaint 且窗口已有软件接收器时发起。同一接收器在 Qt 线程处理回调前合并请求。空回调不生成下一请求，后续 dirty flush 仍可正常申请。窗口重建会使旧回调的弱引用失效。默认关闭。

发布选取命令中的 NORMAL 和 GPU 为相应版本无 app 标记的完整会话，SRC 为准备打包的集成树。双包全部六对均提升 intervalFps 且每包 P95 帧间隔的成对差中位数不大于零，才启用该候选。回退写回三项全关。去掉 --early-pairs 并传入刷新/复制会话，可按原规则选取这两项。

~~~sh
python3 scripts/scroll-ab/select_release.py select --early-pairs --normal "$NORMAL" --gpu "$GPU" --source "$SRC"
python3 scripts/scroll-ab/select_release.py rollback --source "$SRC"
~~~

此前在 f4ab5b4 加 2987b8c 上制作的冻结候选已做 arm64 交叉链接、签名验证与 HAP 条目比较。这些回执仅对应当时的包。发布选取脚本锁定已登记的候选哈希；新统一包需先登记、再独立采集。帧标记覆盖率、视觉效果、耗电和收益仍待目标系统验证。
