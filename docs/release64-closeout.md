# #64 收尾核对 · 主机与 HAD-W32

2026-11-26，香港时间。主机在 05:04–05:05 只读核对。HAD-W32 沿用已留原件，窗口、临时文件和转发分别标注最后取证时点。当前仍需区分三项：按约保留的电源监看、仍在监听的主机 Chromium，以及锁屏前未关闭的项目窗 682。

| 项目 | 时间 | 可证状态、原因与依据 |
| --- | --- | --- |
| Cindy 定时任务 | 05:04–05:05 | 原生 scheduler 按 Ladybird、HAD-W32、七星浏览器、移植验收查各电脑。本机上述检索均无 active；Ladybird 命中 3 条 expired、1 条 paused，包含跨项目协调记录。远端 MacBook 离线，查询为 partial。历史记录保留。[前次清点](had-w32-47-cleanup.md) |
| 主机轮询、cron、launchd | 05:04–05:05 | `ps` 未见旧五分钟轮询 PID 24376 和 Git 心跳 PID 28994。按 #47 保留 `power47.py` PID 33790；`lsof` 证实仍持 `power43/monitor.lock`，`power47/status.json` 记载间隔 1800 秒、下次 05:27:31。04:57:31 的两份输出均为 E001005 设备未连接，不能更新现场状态。当前用户无 crontab；已加载 launchd 标签及三处 LaunchAgents/Daemons 中成功解析的 15 份配置均无项目匹配，另有一份 ClashX 配置未解析。 |
| 本地服务与 TCP 监听 | 05:05:36 | 对 `lsof -nP -iTCP -sTCP:LISTEN` 的 PID 逐一核对命令与工作目录。项目主机测试 Chromium PID 53430 仍监听回环 **18787**，参数指向 `build/host-waiter.Yre8fA`；页面地址端口 18786 未见监听。项目停靠端口 61307、既有转发同号端口 56756 均未见主机监听。共享 HDC PID 86473 监听回环 8710，二合一模拟器端口见下一行。此次只读，Chromium 仍留给所属主机任务处置。 |
| 模拟器 | 04:53:36、04:59:00、05:05:36 | #62 的 `build/verified-59-035018/release.json` 记 8 实例全停；#63 的 `supplement63/release.json` 同样逐项为 false，手机、平板、二合一监听及启动器列表为空。#64 已重新入场：`build/emulator-profile-64/run-050440/identity.txt` 为 emulator / 2in1，主机 PID 61901 正监听回环 15285。本轮截止取证时尚无该目录的 `release.json`，最终停机状态待该轮持有者回执。 |
| HAD-W32 临时文件 | 00:10:58 | `return44/tmp-after.txt` 为当时的 `/data/local/tmp` 顶层全表，未见本轮 `scroll-cf6663ff8cc949c7954562084cb5a8ac.jpeg` 或 `holder30-` 布局文件。目录仍有早期文件，包括 11 月 17 日的 Ladybird 截图。入场缺全目录基线，仅能确认上述本轮标识已消失。 |
| HAD-W32 反向转发 | 00:11:35 | `return44/ports-after.txt` 有 56756 与 61307，`return44/ports-final.txt` 仅有 `tcp:56756 tcp:56756 [Reverse]`。61307 已撤；56756 在 `build/acceptance-24-holder/programmatic37/batch-end/final-ports.txt` 已存在，交还时保留。05:05 主机端口快照不能证明真机转发表随后变化。 |
| HAD-W32 项目窗 682 | 00:12:17、00:22:32 | `return44/project-window-detail.txt` 和 inspector 将 browser10、PID 22533、WinId 682 对应到唯一标签 Mirror project。00:22:32 最后窗口表仍有 682 和用户六窗 605–610；焦点为锁屏窗 18，系统浮层 684 已退。原焦点 605 与自动亮度 ON 尚待归还（最后 OFF、61）。锁屏交还后由持有人解锁、复核唯一项目标签，再只关闭该窗并核对原六窗和焦点。[持有人步骤](device-rerun-47.md) |

设备交还原件的相对路径以 `build/acceptance-24-holder/resume40/` 为根；最后窗口快照位于 `power43/1795623749902/`，交还经过见 `return44/receipt46.md`。
