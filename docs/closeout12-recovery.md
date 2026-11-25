# HAD-W32 最终恢复清单（持有人验收用）

2026-11-25 13:52:14 +08:00 主机快照。原始前台、电源、音量、历史窗口、回执路径及 SHA-256 均在[一次验收记录](evidence/closeout12-host-inventory.json)中。设备现状与最终交还情况仍待持有人回读。

| 交还时核对 | 历史基准与依据 |
| --- | --- |
| 原始前台 | build/accept-foreground-original.txt 第 76 行记录焦点 94，第 17 行为 SCBSystemMomentXPane，PID 4387。settings0 窗口 93 与桌面等系统窗口接管前已存在。原焦点是临时系统浮层，若持有人另选桌面，须单列交还约定。 |
| 电源四项 | build/accept-power-settings-before.json 同行控件显示，接通电源熄屏、睡眠均为永不；电池供电熄屏 15 分钟、睡眠 30 分钟。历史 close-power.json 只证明其所属轮次。 |
| 媒体音量 | 0047-bench 与 0047-motion 的 volume/original.json 均为 SPEAKER、设备 ID 1、MUSIC 11、未静音。对应服务原始导出为 build/accept-final-d8ecca134-device/audio-before-readonly.txt 和 audio-routes-readonly.txt。四字段逐一比对，系统流的 6 独立保留。 |

1. **媒体 reader**。build/device-batch-media-normal-1/recovery.json 的 reader 和恢复参数均指向 **/data/local/tmp/media-read-22d1b7cc7da647f28178060130d99748**，同目录 audio-read 是主机副本。suite.py 在推送返回后写此回执，目录里缺少全轮删除回执。收尾时核对完整名字、内容与使用者。保留其他同前缀条目。0047-bench、0047-motion 两份日志记录 reader 为 null，均采用 service 音量后端。
2. **反向转发**。MotionMark 的 0047-motion/recovery.json 在快照时登记 tcp:65475、finished 为 false，同一任务的页面 OCR、HTTP 日志和本机监听相符。转发字段是创建前登记的意图，现存映射须核对目标、两端和 [Reverse]，并等该轮退出。JetStream 的 0047-bench/JetStream2.2/1-ladybird/screen-gate-3.json 记录 61634，run ID 与 0047-bench.log 首次请求相同，该会话最终回执 finished 为 true、forward 为 null、音量已恢复。build/pc-20261117-0206/ports-owned.txt 曾实录 USB 目标的 18782 双端 [Reverse]，cleanup-correction.json 在 11 月 17 日已回读为空。不同日期、目标和接管边界分别核对。记录中 localPagePorts 只证明页面使用相应端口，原有转发、其他目标及归属不清的映射一律保留。
3. **窗口和应用**。build/accept-final-d8ecca134-device/navigation-0045-same-window/ 中 1-ladybird 与 1-system 各有 start.txt、windows.txt 和页面记录，分别观测到 ladybird0（PID 54139、窗口 177）和 browser0（PID 54172、窗口 178）。编号属于历史进程。只将持有人能从当次运行标识、测试 URL 和当前窗口再次确认的测试页列为待交还对象。保留两个应用、既有窗口、标签、资料和偏好。build/accept-d8ecca134-device/installed-before.txt 证明 Ladybird 已经安装。
4. **本机服务**。快照把监听套接字与同 PID 的工作目录、命令和输出文件关联。MotionMark 的 14874/65475 正在运行；JetStream 诊断当时监听 1260/57907、38702/57908、62843/57910；本次主机 Speedometer 对照使用 69438/60997。主机监听本身不能证明 HAD-W32 上存在转发。现状以重新采样为准。保留共享 HDC、模拟器服务和其他程序；历史 PID、通用 Python 进程名或端口号单独使用均不足以确认归属。

在仓库根目录运行以下命令。持有人若已导出以 READ_OK 结尾的完整目录和转发表，可追加 --tmp-list 和 --forward-list 两个文件参数。脚本只读取主机文件、进程表和监听套接字，输出 JSON；缺少末态快照时相应字段为 null。

    python3 scripts/closeout12-inventory.py
