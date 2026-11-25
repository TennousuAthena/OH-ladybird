# #64 收尾核对 · 主机与 HAD-W32

2026-11-26，香港时间。最终普通、GPU 两包的默认态八项在 05:21:13 交还；05:22:26 的主机快照另见后续补采。HAD-W32 的临时文件、反向转发与项目窗 682 沿用下列各自的最后取证时点。

| 项目 | 时间 | 可证状态、原因与依据 |
| --- | --- | --- |
| Cindy 条件心跳 | 05:04–05:05、05:22:26 | 首次按 Ladybird 等关键词检索时未见活跃匹配。05:22 按 HAD-W32 复查，本机唯一有意保留的条件心跳 `466a9bb5-5f5e-49a2-b964-ee81111a882e` 为 active，每小时 28、58 分检查。前置脚本只读本机 `power64/status.json`，仅在 ready=true 且本机 `--poll-only` 复核通过时放行。远端 MacBook 离线。 |
| 主机轮询、cron、launchd | 05:16:48 交接，05:22:16 回读 | `power47.py` PID 33790 已退出；`holder_admission.py --monitor-at` PID **74020** 接替。`ps`、`lsof` 核实新 PID 存活并打开原 `power43/monitor.lock`，交接时排他锁竞争测试通过。周期仍为 1800 秒，首次回读沿用 05:27:31；05:22 的 `power64/status.json` 为 ready=false、deviceReads=0。04:57 旧轮询返回设备未连接。05:04–05:05 核查当前用户无 crontab，已加载 launchd 标签及 15 份可解析配置无项目匹配，另有一份 ClashX 配置未解析。[轮询交接原件](evidence/had-w32-holder64-handoff.json) |
| 本地服务与 TCP 监听 | 05:22:26 | `lsof -nP -iTCP -sTCP:LISTEN` 回读：项目 Chromium PID 53430 仍监听回环 18787，共享 HDC PID 86473 监听回环 8710；未见 18786、61307、56756 或前轮夹具端口 57041 监听。模拟器端口 15281、15283 无监听，15285 已由下轮实例监听。 |
| 模拟器 | 05:21:13 交还，05:22:26 回读 | `build/emulator-default-64/run-051814/` 内普通、GPU 各四份 `result.json`；两侧滚动 `attached.json` 分别记录 Browser PID 3023、5368。该轮 `release.json` 逐项记录 8 实例全停、三类监听及启动器列表为空，`routes-after.txt` 为 `[Empty]`。随后 `current.txt` 指向 `run-052114`，其 `before.json` 已落盘；主机 `ps` 显示新二合一实例 PID 80185 于 05:21:15 启动，05:22:26 正监听回环 15285。两次快照对应不同批次。[默认态八项交还回执](../build/emulator-default-64/run-051814/release.json) |
| HAD-W32 临时文件 | 00:10:58 | `return44/tmp-after.txt` 为当时的 `/data/local/tmp` 顶层全表，未见本轮 `scroll-cf6663ff8cc949c7954562084cb5a8ac.jpeg` 或 `holder30-` 布局文件。目录仍有早期文件，包括 11 月 17 日的 Ladybird 截图。入场缺全目录基线，仅能确认上述本轮标识已消失。 |
| HAD-W32 反向转发 | 00:11:35 | `return44/ports-after.txt` 有 56756 与 61307，`return44/ports-final.txt` 仅有 `tcp:56756 tcp:56756 [Reverse]`。61307 已撤；56756 在 `build/acceptance-24-holder/programmatic37/batch-end/final-ports.txt` 已存在，交还时保留。05:05 主机端口快照不能证明真机转发表随后变化。 |
| HAD-W32 项目窗 682 | 00:12:17、00:22:32 | `return44/project-window-detail.txt` 和 inspector 将 browser10、PID 22533、WinId 682 对应到唯一标签 Mirror project。00:22:32 最后窗口表仍有 682 和用户六窗 605–610；焦点为锁屏窗 18，系统浮层 684 已退。原焦点 605 与自动亮度 ON 尚待归还（最后 OFF、61）。锁屏交还后由持有人解锁、复核唯一项目标签，再只关闭该窗并核对原六窗和焦点。[持有人步骤](device-rerun-47.md) |

设备交还原件的相对路径以 `build/acceptance-24-holder/resume40/` 为根；最后窗口快照位于 `power43/1795623749902/`，交还经过见 `return44/receipt46.md`。
