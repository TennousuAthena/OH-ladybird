# #45 登记输入与迟发广播的离线对照

32 对归档时序中，旧判定符合 31 对，候选符合 32 对。唯一变化为第 32 对点击。该臂最后一条记录仍为 aborted，历史拒收维持。候选仅供监督审批，位于独立主机回放脚本。正式采集器继续实例化原 Ledger，默认迟发窗仍为 B = 990–1002 ms。

## 按登记输入分层

| 登记输入 | 对数 | 首播−按下 (ms) | A 极值 (ms) | B 极值 (ms) | 旧符合 | 候选符合 | 有 settled |
|---|---:|---:|---:|---:|---:|---:|---:|
| 点击 | 29 | 3–14 | 1002–1007 | 989–1002 | 28 | 29 | 28 |
| 音量键 22 | 1 | 0 | 999 | 999 | 1 | 1 | 1 |
| Home 键 1 | 1 | 0 | 999 | 999 | 1 | 1 | 0 |
| 固定滑动 | 1 | 3 | 1003 | 1000 | 1 | 1 | 0 |

**A** 从本次登记命令实际匹配到的第一条 UiTest 注入 down 算到第二次广播，**B** 从第一次广播算到第二次广播。三者使用设备日志的整数毫秒，B = A −（首播−按下）。主机登记、MMI 投递和抬起均有各自的时间戳。

点击候选要求 **A ∈ [999,1010] 且 B ∈ [986,1005] ms**。A 取点击实测极值两端各留 3 ms。按首播在按下后 0–15 ms 的因果限制，A 推出的 B 包络为 [984,1010]。与点击 B 极值各留 3 ms 的 [986,1005] 取交集，可以挡住满足 A、但两次广播相距异常的情况。3 ms 是提案余量。日志显示到毫秒，差值作 ±1 ms 量化敏感性分析，29 对点击的 A、B 分别偏移 1 ms 仍落在候选窗，首播距注入 3–14 ms 偏移 1 ms 仍在 0–15。旧窗的 989 和 1002 各有一对会因 1 ms 变化翻转。实际判定直接比较归档读数。

输入仍须唯一归属，广播 tag、消息、PID/TID 和条数沿用原守卫。点击首播同时受注入 down、目标 MMI down 的 0–15 ms 约束。hostNs 用于回放等待投递的期限。完整结算另须上下行端点、投递序列、命令区间和稳定期，采集时另有适用的电源回读。键仅两例，保留原 B 窗、键码与 ±5 ms 首播因果检查。固定滑动仅一对，而且首播可发生在后续 move，保留原 B 窗与轨迹约束。两类均列出 A 供核对。

## 回放范围与局限

分母冻结在 05c265e7459d75e865d8ca092bc7be9187abf207 的 #43 逐输入索引。原普查 46 次 begin，13 次仅有首播、1 次无按下和广播。剩余 32 对来自 19 份原始 JSONL，按设备、注入及两次发布各自的 PID/TID 与设备毫秒复核唯一性，同时核对索引数值、原件指纹及逐输入 settled。早期无 registered 行时优先取 settled 的设备起点；无该回执的 Home 按 begin 的 hostNs 与归档 clock.low 换算。无 settled 的 end 毫秒时按 end 的 hostNs 与 clock.high 换算。换算受命令处理时差影响，早期精确登记边界无法独立验证。

表内“合”只表示登记至索引第二次广播的时序对符合。第 2 对 Home 后续发生日志丢失，第 6 对长滑动尚在流内且后续队列未结算。第 32 对的原件第 7、9、14 行分别为 1795622229.971、1795622229.985、1795622230.974，同一发布者 1842/5953，第 15 行中止。这三对均无独立 settled。其它 29 对的 settled 也只证明输入结算。边界与复核来自同一设备、同一批归档，缺乏独立验证集，不能估算误收率或推及其它固件。回放不补造后续水位、电源快照或成绩。

## 复现与反例

在保有原始 build 归档的检出根目录执行：

~~~sh
python3 scripts/replay_input_guard_45.py
python3 scripts/test-input-guard.py
python3 scripts/test-input-guard-45.py
python3 scripts/test-input-guard-runner.py
~~~

第一条直接输出下表。H/ 代表 build/acceptance-24-holder/，文件名均为 events.jsonl。候选测试在独立 Python 进程复用原用例。两个混合用例的合成成功点 A=992、1014 在新边界外，分别覆盖其候选拒绝并在合法组合重测稳定期。原套件另行完整运行。runner 使用主机伪 HDC。

合成反例以（A，首播−按下）表示。A 两界外为（998，5）、（1011，10），此时 B 均在窗内。仅 B 越界为（1000，15）、（1006，0），对应 B=985、1006。另测首播 −1/16 ms，四个 A/B 端点、首播 0/15、未登记、换发布 PID 或 TID、第三条广播，以及稳定期 1499/1500 ms。原错误目标、键码、缺按下、到达超时、滑动归属歧义及额外事件反例继续拒绝。

## 逐行结果（毫秒）

| # | 原件目录 | 按下/首播/迟发（行） | 登记输入 | 首播−按下 | A | B | 旧 | 候选 | 历史 settled |
|---:|---|---|---|---:|---:|---:|---|---|---|
| 1 | H/live/mute-guard | 7, 8, 13 | keyEvent 22 | 0 | 999 | 999 | 合 | 合 | 有 |
| 2 | H/resume29/home-guard | 8, 7, 12 | keyEvent 1 | 0 | 999 | 999 | 合 | 合 | 无 |
| 3 | H/resume31/batch-end-32-display/guard-1 | 6, 8, 12 | click | 3 | 1002 | 999 | 合 | 合 | 有 |
| 4 | H/resume33/scroll-dc33ae7/runs/system/fps/1/final/input-guard | 7, 9, 14 | click | 6 | 1003 | 997 | 合 | 合 | 有 |
| 5 | H/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard | 7, 9, 14 | click | 6 | 1003 | 997 | 合 | 合 | 有 |
| 6 | H/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard | 19, 21, 191 | swipe | 3 | 1003 | 1000 | 合 | 合 | 无 |
| 7 | H/resume33/batch-end-33/close-guard | 7, 9, 13 | click | 11 | 1005 | 994 | 合 | 合 | 有 |
| 8 | H/resume33/return-display-33/guard-1 | 7, 9, 13 | click | 4 | 1004 | 1000 | 合 | 合 | 有 |
| 9 | H/resume33/return-display-33/guard-1 | 17, 19, 23 | click | 8 | 1005 | 997 | 合 | 合 | 有 |
| 10 | H/resume35/entry-35-fixed/guard-1 | 7, 9, 13 | click | 3 | 1003 | 1000 | 合 | 合 | 有 |
| 11 | H/resume35/entry-35-fixed/guard-1 | 17, 19, 23 | click | 6 | 1005 | 999 | 合 | 合 | 有 |
| 12 | H/resume35/cold-normal/guard | 7, 9, 14 | click | 5 | 1003 | 998 | 合 | 合 | 有 |
| 13 | H/resume35/cold-normal/guard | 19, 21, 26 | click | 4 | 1005 | 1001 | 合 | 合 | 有 |
| 14 | H/resume35/cold-normal/guard | 31, 33, 38 | click | 4 | 1006 | 1002 | 合 | 合 | 有 |
| 15 | H/resume35/cold-normal/guard | 43, 45, 50 | click | 6 | 1002 | 996 | 合 | 合 | 有 |
| 16 | H/resume35/cold-normal/guard | 55, 57, 62 | click | 3 | 1002 | 999 | 合 | 合 | 有 |
| 17 | H/resume35/return-35-display-retry1/guard-1 | 7, 9, 13 | click | 10 | 1004 | 994 | 合 | 合 | 有 |
| 18 | H/resume35/return-35-display-retry1/guard-1 | 17, 19, 23 | click | 4 | 1004 | 1000 | 合 | 合 | 有 |
| 19 | H/resume37/entry-37-fixed/guard-1 | 7, 9, 13 | click | 4 | 1004 | 1000 | 合 | 合 | 有 |
| 20 | H/resume37/entry-37-fixed/guard-1 | 17, 19, 23 | click | 3 | 1004 | 1001 | 合 | 合 | 有 |
| 21 | build/speedometer-audited-37.ik45w2sz/input-guard | 9, 11, 16 | click | 12 | 1007 | 995 | 合 | 合 | 有 |
| 22 | H/resume37/batch-end/close-guard | 7, 9, 13 | click | 9 | 1004 | 995 | 合 | 合 | 有 |
| 23 | H/resume37/return-37-display-retry1/guard-1 | 7, 9, 13 | click | 14 | 1005 | 991 | 合 | 合 | 有 |
| 24 | H/resume37/return-37-display-retry1/guard-1 | 17, 19, 23 | click | 4 | 1003 | 999 | 合 | 合 | 有 |
| 25 | H/programmatic37/entry-programmatic37-fixed/guard-1 | 7, 9, 13 | click | 4 | 1005 | 1001 | 合 | 合 | 有 |
| 26 | H/programmatic37/entry-programmatic37-fixed/guard-1 | 17, 19, 23 | click | 4 | 1004 | 1000 | 合 | 合 | 有 |
| 27 | H/programmatic37/close39-guard | 7, 9, 14 | click | 3 | 1004 | 1001 | 合 | 合 | 有 |
| 28 | H/programmatic37/return-39-display/guard-1 | 7, 9, 13 | click | 7 | 1004 | 997 | 合 | 合 | 有 |
| 29 | H/programmatic37/return-39-display/guard-1 | 17, 19, 23 | click | 7 | 1004 | 997 | 合 | 合 | 有 |
| 30 | H/resume40/entry-40-fixed/guard-1 | 7, 9, 13 | click | 3 | 1003 | 1000 | 合 | 合 | 有 |
| 31 | H/resume40/entry-40-fixed/guard-1 | 17, 19, 23 | click | 4 | 1003 | 999 | 合 | 合 | 有 |
| 32 | build/programmatic-scroll-40.qjgauxuy/guard | 7, 9, 14 | click | 14 | 1003 | 989 | 拒 | 合 | 无 |

19 份原件指纹（按表内目录排序，SHA-256） a8dba307e661af58adaca00b0aae51d6da80a52ab7f979bcec7a268865e41f86
