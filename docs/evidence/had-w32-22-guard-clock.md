# Avicenna 交接：HAD-W32 空闲时的日志水位

2026-11-25，普通签名包的无声诊断尝试实际调用 9dd8ef6 的输入守护。固定亮度 73、交流接电，两份空闲回执相隔 302.65 秒，Last Refresh 均为 79308452。子进程在主机编译 OCR 时被中断，尚未安装诊断 HAP、注入输入或滑动。Speedometer 未启动。

证据均在 `build/had-fixed16.qkvvEaA5/`。

- `22-guard-normal-broadcast/events.jsonl` 有时钟校准、标签范围和中止，零条 command，首次时钟往返 120 ms。原始异常在 `22-guard-normal-guarded.log`，记录到 healthy 的日志停滞或时钟失配判据。events.jsonl 记录的是结束子进程时的通用原因。
- `22-guard-clock/clocks.jsonl` 同步保存每组 HDC 只读命令的主机单调起止、墙钟、设备毫秒和纳秒时间。设备拒绝访问 /proc/uptime。 `22-guard-clock/feed.jsonl` 记录同一组标签每行的设备 epoch、主机收到时刻、PID、TID 和标签；未清日志。启动时收到历史行，之后约 17.77 秒没有新行，再收到了 PowerLock。这段时间内独立设备时钟持续前进。
- 稀疏标签流足以触发一秒停滞条件。这份复测没有复现业务输入，也不能单凭这份记录断定失败轮次里一定没有丢包。保留失败，维持未知广播和日志丢失即失效的条件。
- 三套锁定资源树、独立启动页与未放行初始状态、0054 前后两份包的实算哈希见 `22-offline-suite/preflight.json`。上述准备只在主机进行。
