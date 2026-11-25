# #40 HAD-W32 优先路由与 Last Refresh 离线复核

2026-11-25，香港时间。22:41、23:35 的两次路由快照都读到 A2DP 优先。设备侧分别早在 22:39:32.741 和 23:31:26.328 已发布对应音乐进程的优先输出更新。两个采样时段附近的 PowerSvc 广播均有已登记点击对应。现有证据不支持将蓝牙路由变化认作 Last Refresh 推进的原因，白名单无变更。

## 设备时间线

分片号和行号指下述 decoded 目录。策略通知取自同一设备 HiLog 墙钟，针对媒体 usage 1、音乐 PID 29893。设备 profile 状态、应用优先路由、AudioDistributed 活动输出和实际出声各有不同含义。

| 时段 | 蓝牙与 AudioPolicy | 路由快照、PowerSvc 与 Last Refresh |
|---|---|---|
| 22:39–22:42 | 788:17275 于 22:39:32.691 报蓝牙 profile 状态变化，17723 行于 .733 明列 BLUETOOTH_A2DP，17830 行于 .741 发布类型 8。793:33134 于 22:42:15.950 报另一次 profile 变化，33484 行于 22:42:16.055 明列 SPEAKER，33636 行于 .078 发布类型 2。 | 主机 epoch 记录的 policy 读取区间为 22:41:41.907919–41.993697，结果 A2DP。补读的 AudioDistributed 活动输出为 2，仅有 22:42:05.750 的主机写入时刻。PowerSvc 于 22:41:39.212、40.208 发布 USER_ACTIVITY（793:6635、7202），与第 4 次冷启动登记点击匹配，交付 ID 105061/105062，目标 PID 25954。该轮 Last Refresh 前后为 101294797 → 101320198 ms。 |
| 23:31–23:35 | 826:5696、7024、7918、9386 分别在 23:31:23.086、24.461、24.901、26.328 发布 SPEAKER、A2DP、SPEAKER、A2DP。最后一次前有 26.272 的蓝牙回调及 26.316 的 A2DP 名称（8885、9234 行）。 | 入场读取为 A2DP 优先、AudioDistributed 活动输出 2。路由文件主机落盘为 23:34:58.996，整个 before 回执在 23:35:00 落盘。23:35:44.799、45.800 的 PowerSvc 广播（828:17738、20755）与交还窗口时的登记点击匹配，目标 PID 22533、窗 675，交付 ID 106085/106086。23:36:13 落盘的 normal-exit/before.txt 中 Last Refresh 为 104565799 ms。 |
| 23:39 | 分片 831 于 23:39:27.882 选择 SPEAKER，27.893 发布更新；29.257 选择 A2DP，29.265 发布更新。 | 两次更新仅隔 1.372 秒。route-watch 约 55 秒采一次，快照可漏掉中间状态。 |

23:34:58 的读取用主机 monotonic 纳秒计时（462036524425833–462036607241125，耗时 82.815 ms）。用稍后 close39-guard 的设备墙钟偏移上下界（1795158862386–1795158862518 ms），假设偏移稳定，命令约落在设备墙钟 23:34:58.910–59.126。主机落盘时间和跨时钟估算均不作为切换时刻。Last Refresh 属设备相对时钟，仅比较同字段前后差。

## 较早的空闲中断

23:24:54.046、23:29:56.440 的 fixed-idle 回执分别为 103898831、104069754 ms，推进 170923 ms；23:34:58.817 再读仍为 104069754。持机者补齐 819–825 后，可将两次回读前最后一条 PowerSvc 广播分别定位为 23:24:38.832（820:26743）与 23:27:29.756（823:30264）。设备墙钟差 170924 ms，与独立计数的增量仅差 1 ms。

末次广播前，分片 823:29766–29838 记录 23:27:28.753 指针按下 ID 106078，.756 交付 Ladybird PID 49167、窗 676，.797 交付抬起 ID 106084。PowerSvc 于 28.755 和 29.756 发布活动。该时段附近的音乐优先路由更新在 23:25:55.317（A2DP）与 23:28:34.863（SPEAKER），未与末次指针及广播重合。本次可以确认窗内收到指针输入并与刷新增量吻合；操作者及输入来源未经确认，空闲准入继续失败。23:35 的已登记点击属于后续收尾。

#41 主机复核：窗 676 的按下 106078、抬起 106084 落在两份相邻 guard 回执之间（23:24:48 结束，23:35:42 再开启），23:27:55 的 priority39.json 仅记调度器 43577 已停、项目服务 56971 保留及尚未计分，缺少覆盖 23:27:28 的主机进程启动记录（PID、父 PID、完整命令行）和 HDC 输入命令流水，因此无法排除曾用的 uitest uiInput click/swipe 路径，操作者未确认。

## 主机命令和结果

从项目根执行，独立解码目录为 build/route-power40-offline.3vRnWI。decode.log 返回 successNum 14、failNum 0。逐片核验原始 gzip 的 SHA-256 与 manifest.json 一致，并逐字节比对独立解码输出与持机者 decoded 副本，14/14 一致。直接解压 gzip 得到二进制，文本检索需在字典解码后执行。 持机者随后补齐七片，逐片运行同一 parse 命令，输入改为单个 gzip，结果存 supplement.log；七个 SHA 与 idle-manifest.json 一致，解码文本也逐字节一致。合计 21/21。

~~~sh
P=build/acceptance-24-holder/resume40/persistent
T=$(mktemp -d build/route-power40-offline.XXXXXX)
/Applications/DevEco-Studio.app/Contents/sdk/default/hms/toolchains/hilogtool parse -i "$P/raw" -o "$T" -d "$P/dict" > "$T/decode.log"
rg -n 'HandlePreferredOutputDeviceUpdated|HwProfileStateCallback|GetPreferredOutputDeviceDescInner.*usage:1 uid:20020057|PowerSvc: PublishCustomizedEvent usual.event.power.USER_ACTIVITY' "$T"/hilog.*.txt
H=build/acceptance-24-holder
rg -n '105061|106085' "$H/resume35/cold-normal/guard/events.jsonl" "$H/programmatic37/close39-guard/events.jsonl"
rg -n 'Last Refresh' "$H"/programmatic37/fixed-idle/*/PowerManagerService.txt "$H"/resume35/cold-normal/capture/4-*/conditions-{before,after}.txt
~~~

路由原件为 build/acceptance-24-holder/resume35/audio37-1795617701 下的 manifest.json、policy-routes.txt、AudioDistributed-full.txt，以及 build/speedometer-audited-39.1h1kp5m7/admission-audio/before 下的 receipt.json、routes.txt、AudioDistributed.txt。两份守卫 events.jsonl 的 settled 记录可按交付 ID 和广播毫秒时间戳独立复核。
