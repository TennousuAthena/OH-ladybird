# HAD-W32 正式包现场回执，2026-11-25

原件在 `build/acceptance-24-holder/resume29/`。19:53 前的两次接电回读相隔 398 秒，Last Refresh 均为 84500265。系统浮层 Win648 经 WMS 和 UI 导出确认。19:55 守护登记一次 Home，捕获键 1 的按下、抬起及相隔 999 ms 的两条电源广播。守护报告日志丢失或限流，本次输入校验失败。两次随后的 WMS 读数均显示系统浏览器 Win605 持有焦点，故停止主动操作并交还。六个系统浏览器窗口保留。交还时自动亮度 ON，亮度 1，音量全表与入场一致，Last Screen Off 70470075。

正式 GPU 包 SHA-256 为 `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27`。以同包既有截图、runId、父进程及 RequestServer 启动回执关联持久化 hilog，各站取得一次，尚缺各两次。下表的记录数含同时间窗内服务启动日志。四站均缺请求对应的数值 CURLcode 和应用校验回调返回值。

| 站点 | RequestServer PID | 同窗日志数 | 实际错误页 | NETSTACK 校验诊断 |
|---|---:|---:|---|---|
| self-signed | 34931 | 77 | SSL verification failed | self-signed certificate |
| expired | 35339 | 77 | SSL verification failed | certificate has expired |
| wrong.host | 35904 | 73 | SSL verification failed | 缺失 |
| untrusted-root | 36340 | 73 | SSL handshake failed | 缺失，握手失败原因待定 |

从正式包功能回归提取的新进程窗口、标题及辅助服务就绪轮询上界，普通包 10/10，中位数 5717 ms，范围 5394–6308 ms。GPU 包 10/10，中位数 5734 ms，范围 5288–6253 ms。逐次值在 functional-startup.json。首次可交互时间缺失；同条件五对冷启动及媒体性能仍待采集。
