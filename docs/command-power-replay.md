# 采集命令与电源日志对时（#21）

配对导航、静音预检与恢复、滚动和 PSS 采集会在相应输出目录追加 command-timing.jsonl。每行对应一次设备命令，包含设备标识、命令类型、主机 Unix 时间和单调时钟的起止纳秒。滚动的四次 swipe 各有一行，HiTrace 的区间覆盖子进程启动到退出或终止清理。按单调起点排序可还原嵌套顺序。

receipt 相对于该 JSONL 所在目录。普通 HDC 回执保留解码后的 stdout、stderr，HiTrace 直接引用 trace.txt。非零退出、HDC 文本失败标记和超时分别见 returnCode、hdcFail 和 errorType。创建进程失败时可能没有输出回执。时序只写预定义命令类型，省略 URL、输入内容、坐标和异常消息。原始回执可能含设备回显的私有内容，分享时序只需 JSONL；完整离线复核需保留本地回执目录。

在持机者同轮采集结束后，指定单次采集根目录、同设备的 live-power.log 和 HDC 设备标识，在主机执行：

    python3 scripts/replay-command-power.py "$ARCHIVE" "$POWER_DIR/live-power.log" --device "$DEVICE" > command-power.jsonl

每行给出原时序文件和行号、命令时长，以及可能落在该命令期间的电源日志行号（从 1 起算）。设备日志首列为 Unix 秒，精度为毫秒。对齐使用最近一次设备 date 回读和主机单调时钟，区间包含命令往返和毫秒取整。anchorDistanceNs 表示从校准点外推的距离。请使用同一次主机开机、同一设备且设备时钟连续的归档；长时间外推还受时钟漂移影响。缺少时钟回读时输出 missing，候选行仅表示时间重叠。

主机替身回归运行 python3 scripts/test-command-timing.py 和 python3 -m unittest discover -s scripts/scroll-ab。
