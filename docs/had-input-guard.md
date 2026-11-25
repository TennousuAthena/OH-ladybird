# HAD-W32 项目输入登记

持机者从原有外层恢复流程调用以下入口，将原来的一条测量命令及参数放在双连字符后。使用新的回执目录。外层保留原会话的音量、转发与设置回执，在 finally 中按回执恢复并读回，即使守护进程或 HDC 提前退出也执行。预检、采样和还原分别保留退出状态。

    python3 scripts/run-input-guard.py --device "$DEVICE" --output "$NEW_RECEIPTS" -- python3 "$MEASUREMENT_SCRIPT" ...

守护进程为子命令设置 OH_LADYBIRD_INPUT_GUARD（本轮私有 Unix socket）。导航 shell(click) 在目标 PID、坐标、同一 uitest 注入者的按下/抬起、MMI 投递与两条 PowerSvc 活动均匹配，且日志越过末次活动和命令结束至少 1.5 秒后返回。按键只接受静音视频切后台的 Home（1）和音量键（22）。注入日志的按下与抬起均须匹配登记键码，MMI 的下行与上行投递序号连续；音频会话继续核对路由、静音与还原后的音量表。导航补救用的其他键遇到守护门槛即停。

滑动沿用原先四次命令。每次仅在主机登记开始和结束，区间内不加入设备查询或输入；取完原有时间戳再集中核对。相邻滑动的广播无法唯一配对、投递缺失或没有迟发时整轮中止。所有输入之前和稳定期之后的未知广播也中止测量。原有供电、亮度、熄屏与五分钟恢复门槛继续执行。

HAD 单因素对照路径为 build/had21-power.Rd4Qg1gj。18 个阴性条件各轮五次回读均保持原值；三次点击的第二次读数分别推进 1000、992、1001 ms。静音和恢复键分别推进 1000、999 ms。解码分片 565/569 为点击，559/563 含键 22。990–1002 ms 窗只用于匹配**已登记且有直接广播**的单次迟发。系统发送者 PID/TID 只在本次两次发布之间做相等核对。已作废的旧轮次保持无效。

守护进程连续读取设备 epoch 格式的相关标签，以只读时钟校准约束命令区间。日志停滞、断流、显式丢失、无法解码、时钟漂移或条件歧义均返回非零。events.jsonl 记录标签范围、时钟、登记、相关系统行和结算/中止。HAD-W32 导航、滑动和静音入口要求守护会话。守护失效后只能在既有还原流程中用键 22 恢复原音量；该轮不能计分。单独运行恢复入口不需要仍存活的守护进程。

主机可运行 python3 scripts/test-input-guard.py 和 python3 scripts/test-input-guard-runner.py，后者使用模拟 HDC，不连接设备。

## 点击电源回读与广播的差值（#39）

观测间隔包括 992、1000、1001、1002、999、995 ms。历史单因素原件见 `build/had21-power.Rd4Qg1gj/factors.jsonl` 和同目录的静音键回执。本次已登记点击的稳定后 Last Refresh 增量为 1002 ms，两次 PowerSvc 广播间隔为 995 ms，差 7 ms。两类间隔的观测跨度为 1002 − 992 = 10 ms，加 2 ms 余量，交叉核对的绝对差上限取 12 ms。迟发广播本身仍须在 990–1002 ms 内，且与首次广播同 PID/TID，每个登记输入只允许一次迟发。

本次原件根目录为 `build/speedometer-audited-37.ik45w2sz/`。广播和历史中止原因见 `input-guard/events.jsonl`。三次电源回读见 `archive/runs/system/Speedometer3.1/1/final/capture/Speedometer3.1/1-ladybird/command-receipts/`，按点击前、点击后、稳定后依次为 `c06727b49dab4e1da7ede4b1c56faef0.json`、`23cf0eb5935b4570bb787e75f9e26176.json`、`cb64a3947ebe43e3b021e60bd5c8ef0c.json`。Last Refresh 依次为 102458792、102810724、102811726，Last Screen Off 三次均为 70470075。主机回放只验证守卫，原轮保留中止状态。

## 点击与固定滑动的首条广播（#34）

第 34 批对已登记 click 和固定坐标的 swipe 使用相同的首次广播归属判据。设备时间上，指定坐标的注入按下和目标 PID 的 MMI 按下投递都必须在首次广播前 0–15 ms 内，两者仍须相差至多 5 ms。收到首次广播后最多用 500 ms 主机单调时间等待缺失的按下行，日志安静也会超时。按下、抬起、首次广播必须落在实际登记区间。后续仍须核对同一发送者的 990–1002 ms 迟发广播、完整抬起投递和至少 1500 ms 稳定期。

主机测试夹具 `scripts/fixtures/input-guard-34-click.jsonl` 摘自 resume33 的 FPS 首臂。原件仅含登记、注入按下、MMI 按下、首次广播、注入抬起；旧日志未写入校准等待后的登记下界。测试设定覆盖这段前缀的命令区间，另外合成 MMI 抬起、命令结束和迟发广播用于测试完整结算。该设备样本仍无有效成绩。

固定 swipe 的主机夹具 `scripts/fixtures/input-guard-34-swipe.jsonl` 摘自 `resume33/scroll-dc33ae7` 的首轮系统浏览器 FPS 原件。按下、目标投递分别早于广播 7 ms、4 ms，随后记录了三条注入 move。前缀到此为止。测试另行合成移动投递、抬起、命令结束及迟发广播以验证结算；该次真实 swipe 仍缺完整回执。

## 登记滑动内的广播（#35）

原件为 `build/acceptance-24-holder/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard/events.jsonl`，共 309 行，SHA-256 为 `aa2914ef4fb86b1d4b35262ae4b3ac33e27c251278125ab657148f928c2b326c`。主机夹具保留两次 swipe 登记、期间所有 system 行和已有的 end 命令。原件中第一手势的 232 个注入点相邻 5–9 ms，目标 1255 仅记录按下和抬起，序号 104581、104812。第二手势的 49 个注入点相邻 5–10 ms，目标仅记录按下 104813。广播时间 1795616323.607，最近注入点在 .600，目标按下在 .281。第二手势缺抬起、命令结束和迟发回执，整轮无成绩。

固定 swipe 的首次广播仍可按 #34 的按下路径匹配。对于按下较早的流内首次广播，守卫逐个检查同一 UiTest PID/TID、finger 0、x=1600、y 从 1640 向 600 单调不增、相邻点间隔 0–20 ms，并要求广播前 0–20 ms 有实际 move。目标 MMI 按下必须匹配起点时间（相差至多 5 ms），且先于或同时于广播。触点与首次广播均须落在唯一登记区间。每次仍只接受首次广播及同发布者的一次 990–1002 ms 迟发广播；迟发落在滑动途中也要核对最近的移动点。结算须见注入与目标 MMI 的完整起止，末次广播和命令结束之后都须稳定至少 1.5 秒。

SendMsg 提供目标 PID、动作和序号。可见投递须来自同一 MMI 进程、动作有序、序号严格递增；允许未打印的 move 形成序号间隔。该行没有触点坐标，也没有与 touchItem 一一关联的标识。目标起止仅佐证手势投递，不能证明每个移动点均已投递。注入流的 20 ms 窗能拒收超窗断点，无法辨认删除后仍满足全部约束的单行。显式关键日志丢失仍按日志丢失处理。

## 三镜像单样本重试（#30）

持机者沿用现有 `final-performance.py run` 的 `--case mirror-go`、`mirror-lua`、`mirror-python` 入口，由每个测量臂启动自己的守护。已有整批外层守护的会话遇到失败仍交还，由持机者处理。不要叠加守护。单样本路径要求固定一个站点、一个浏览器和一轮，原有配对顺序保持。

2026-11-25 19:55:04.233 的归档记录将限流归属到 PID 12261 的 `com.huawei.hmsapp.hiai.vision/LOGLIMIT`。新守护在 `events.jsonl` 保存实时限流整行、标签分类与守护状态。只有完整来源标签和 `LOGS OVER PROC QUOTA` 丢行正文均匹配时才继续；该行不推进日志水位。历史 PID 不用于放行。裸 LOGLIMIT、未识别来源或配额范围、流中断、时钟异常、真人或未登记输入均中止交还。关键电源、输入和注入来源明确报告日志丢失时，作废当次样本。清理异常、暖项目标签缺少交还回执或同轮另有输入异常也交还。

每次补采使用新守护、镜像端口及回执目录。重试开始前连续观察至少 300 秒，核对交流供电、常亮、固定亮度、最近活动和熄屏记录。最多补采两次。原日志保存在测量臂的 `input-guard`，失败采集文件和网页回执归档到其中的 `invalid-N`，后续守护和空闲读数在 `retry-N`。仅成功样本提供计分回执。主机专项回放运行 `python3 scripts/test-mirror-sample-retry.py`。

## 首轮 22-guard-normal 的事后核对

在 build/had-fixed16.qkvvEaA5 下，22-guard-normal-broadcast/events.jsonl 只记录一次校时、一条标签范围和通用中止原因，没有项目输入登记。22-guard-normal-guarded.log 表明子进程正在编译主机 OCR，异常来自守护进程的 healthy()。首轮未保存触发时的日志时间和最后收包时刻，无法区分旧判据中的三种原因。

持机者的 22-guard-clock/clocks.jsonl 有 20 组只读样本，毫秒与九位小数均有非零读数；首轮单个整秒值不能证明时钟总是整秒。feed.jsonl 中订阅后先收到旧记录，随后 17.774 秒才有新记录。现在保留每次 date +%s.%N 原文和主机单调时钟往返区间，遇整毫秒部分为零或往返过长会重采，三次均不满足则在启动子命令前退出。

守护仍从连续的 hilog 取证。闲置时允许稀疏标签保持安静；启动、输入前日志已陈旧、检查点、结算及退出均须等实际日志越过对应边界。主机时间不会推进日志水位。等待上限为 90 秒，超过实测空档并为低频标签留出余量；断流、显式丢失、未登记输入及未来时间戳仍立即中止。events.jsonl 的首个 aborted 和恢复查询保留具体原因。Home 的守护匹配已在主机验证，设备上的完整按键链仍需本轮持机回执。

## #43 归档输入至迟发广播的分布

读取时间 2026-11-26 00:14:13 至 2026-11-26 00:14:17（香港时间）。在仓库根执行 rg --files --hidden --no-ignore -g events.jsonl .，读取 126 份；58 份为代理 HTTP 记录，其余 68 份为守卫原件，按文件 SHA-256 去重后 68 份。守卫清单指纹 789fc96917d8bcc930ec20f756f51a1f9da9a82b7851924270a29cb93fe3803d，取法是将每份摘要、两个空格、仓库相对路径和换行按摘要与路径排序，再取 SHA-256。测试夹具、重复解码的 HiLog 及非守卫流水不进入分母。

30 份含 command/begin，共 46 次。每次从 begin 至下一次 begin 或本文件末尾，在原始 system 行找 UiTest 注入按下与同一 PowerSvc PID/TID 的两条 USER_ACTIVITY ret=1 广播，不按时长预筛。13 次只有首次广播，1 次未记录按下和广播。剩余 32 次按设备、注入 PID/TID 和按下毫秒、发布 PID/TID 和两条广播毫秒去重，得到 32 个唯一样本。settled 中的复述只用于核验结算状态。

全观测含 2 次 keyEvent、29 次 click、1 次 swipe。其中 29 次有该输入的 settled；Home 键所在会话因限流或丢日志中止，长滑动缺该手势的 settled，989 ms 点击触发中止。这三次，只计入观测分布。输入结算也不代表整个测试臂有效。

A 为第二次广播减实际注入按下（滑动取首个触点）；B 为第二次广播减首次广播。取 system.line 的设备 epoch 毫秒转整数后相减。分位数使用最近秩，取排序后第 ceil(n×p/100) 项。单位均为 ms。

| 范围 | 定义 | n | 最小 | P5 | P25 | P50 | P75 | P90 | P95 | P99 | 最大 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 全观测 | A | 32 | 999 | 999 | 1003 | 1004 | 1004 | 1005 | 1006 | 1007 | 1007 |
| 全观测 | B | 32 | 989 | 991 | 997 | 999 | 1000 | 1001 | 1001 | 1002 | 1002 |
| 已结算 | A | 29 | 999 | 1002 | 1003 | 1004 | 1005 | 1005 | 1006 | 1007 | 1007 |
| 已结算 | B | 29 | 991 | 994 | 997 | 999 | 1000 | 1001 | 1001 | 1002 | 1002 |

全观测 A 的逐毫秒频数（ms × 次数）为 999 × 2，1002 × 3，1003 × 9，1004 × 10，1005 × 6，1006 × 1，1007 × 1。

全观测 B 的逐毫秒频数（ms × 次数）为 989 × 1，991 × 1，994 × 2，995 × 2，996 × 1，997 × 5，998 × 1，999 × 7，1000 × 7，1001 × 4，1002 × 1。

±1 ms 敏感性：原始日志只显示到毫秒。B 按现有 990–1002 ms 闭区间有 31/32 次落窗；若让每个观测差值独立变化 ±1 ms，仍必然落窗的有 30/32 次。989 ms 的一次加 1 才到下界，1002 ms 的 1 次加 1 会越过上界。该敏感性分析不校正观测值、不改变守卫。另以 1000 ±1 ms 为描述区间，A 有 2/32 次，B 有 18/32 次。

**989 ms 原件。** build/programmatic-scroll-40.qjgauxuy/guard/events.jsonl，SHA-256 a3518f41b24400a2c1557d19fb1bb468b1d0de6266625cd2a76029b2e5b37b99。第 7 行注入按下 1795622229.971，第 9 行首次广播 1795622229.985，第 14 行同一发布者 1842/5953 第二次广播 1795622230.974。首次广播比注入晚 14 ms，所以 A = 1003 ms，B = 989 ms。第 15 行记为 aborted，维持原拒收结论。

**逐输入索引。** 文件名均为 events.jsonl，H/ 表示 build/acceptance-24-holder/。三个行号按注入按下、首次广播、第二次广播排列。

| 原件目录 | 行号 | 输入 | A | B | settled |
|---|---|---|---:|---:|---|
| H/live/mute-guard | 7, 8, 13 | keyEvent | 999 | 999 | 有 |
| H/resume29/home-guard | 8, 7, 12 | keyEvent | 999 | 999 | 无 |
| H/resume31/batch-end-32-display/guard-1 | 6, 8, 12 | click | 1002 | 999 | 有 |
| H/resume33/scroll-dc33ae7/runs/system/fps/1/final/input-guard | 7, 9, 14 | click | 1003 | 997 | 有 |
| H/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard | 7, 9, 14 | click | 1003 | 997 | 有 |
| H/resume33/scroll-1a503ef/runs/system/fps/1/final/input-guard | 19, 21, 191 | swipe | 1003 | 1000 | 无 |
| H/resume33/batch-end-33/close-guard | 7, 9, 13 | click | 1005 | 994 | 有 |
| H/resume33/return-display-33/guard-1 | 7, 9, 13 | click | 1004 | 1000 | 有 |
| H/resume33/return-display-33/guard-1 | 17, 19, 23 | click | 1005 | 997 | 有 |
| H/resume35/entry-35-fixed/guard-1 | 7, 9, 13 | click | 1003 | 1000 | 有 |
| H/resume35/entry-35-fixed/guard-1 | 17, 19, 23 | click | 1005 | 999 | 有 |
| H/resume35/cold-normal/guard | 7, 9, 14 | click | 1003 | 998 | 有 |
| H/resume35/cold-normal/guard | 19, 21, 26 | click | 1005 | 1001 | 有 |
| H/resume35/cold-normal/guard | 31, 33, 38 | click | 1006 | 1002 | 有 |
| H/resume35/cold-normal/guard | 43, 45, 50 | click | 1002 | 996 | 有 |
| H/resume35/cold-normal/guard | 55, 57, 62 | click | 1002 | 999 | 有 |
| H/resume35/return-35-display-retry1/guard-1 | 7, 9, 13 | click | 1004 | 994 | 有 |
| H/resume35/return-35-display-retry1/guard-1 | 17, 19, 23 | click | 1004 | 1000 | 有 |
| H/resume37/entry-37-fixed/guard-1 | 7, 9, 13 | click | 1004 | 1000 | 有 |
| H/resume37/entry-37-fixed/guard-1 | 17, 19, 23 | click | 1004 | 1001 | 有 |
| build/speedometer-audited-37.ik45w2sz/input-guard | 9, 11, 16 | click | 1007 | 995 | 有 |
| H/resume37/batch-end/close-guard | 7, 9, 13 | click | 1004 | 995 | 有 |
| H/resume37/return-37-display-retry1/guard-1 | 7, 9, 13 | click | 1005 | 991 | 有 |
| H/resume37/return-37-display-retry1/guard-1 | 17, 19, 23 | click | 1003 | 999 | 有 |
| H/programmatic37/entry-programmatic37-fixed/guard-1 | 7, 9, 13 | click | 1005 | 1001 | 有 |
| H/programmatic37/entry-programmatic37-fixed/guard-1 | 17, 19, 23 | click | 1004 | 1000 | 有 |
| H/programmatic37/close39-guard | 7, 9, 14 | click | 1004 | 1001 | 有 |
| H/programmatic37/return-39-display/guard-1 | 7, 9, 13 | click | 1004 | 997 | 有 |
| H/programmatic37/return-39-display/guard-1 | 17, 19, 23 | click | 1004 | 997 | 有 |
| H/resume40/entry-40-fixed/guard-1 | 7, 9, 13 | click | 1003 | 1000 | 有 |
| H/resume40/entry-40-fixed/guard-1 | 17, 19, 23 | click | 1003 | 999 | 有 |
| build/programmatic-scroll-40.qjgauxuy/guard | 7, 9, 14 | click | 1003 | 989 | 无 |
