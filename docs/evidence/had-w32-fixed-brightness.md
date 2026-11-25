# HAD-W32 固定亮度实测

2026-11-25，香港时间。接管时前台为系统显示设置页。主机原始证据位于 `build/had-fixed16.qkvvEaA5/`。两次电源快照相隔 309 秒，均为交流供电、AWAKE、接电熄屏永不。两次 Last Refresh 均为 72374871，Last Screen Off 均为 70470075。接管时扬声器设备 ID 为 1，MUSIC 为 11，静音位为 0。

通过当前设置窗口内自动亮度 Toggle 的可访问性节点操作，每次点击后重新读取 UI 和 DisplayPowerManagerService。滑杆未操作。

| 阶段 | 自动亮度服务回读 | DeviceBrightness | UI 滑杆 |
| --- | --- | ---: | ---: |
| 接管，验证关闭前 | ON | 97 | 148.936996 |
| 首次关闭 | OFF | 97 | 148.936996 |
| 验证恢复 | ON | 74 | 128.055756 |
| 正式滚动测试 | OFF | 74 | 128.055756 |

开启自动亮度后，系统重新选择了 74。第一次开关验证的回执见 `trial-{before,after}.json` 和 `trial-restore-{before,after}.json`；采样基线见 `fixed-after-display.txt`。每臂另存电源、电池和显示服务的开始与结束回读。

普通滚动候选 SHA-256 为 `cbf316773a15dd01a5fe4d75989ec85a8455b83274ebe4ac59fc6b85445dba08`。安装回执在 `build/scroll12.iYR699zW/normal-install-5m87fq6n/receipt/`。两份 JSON 均与 0052 专项结束时留存的原文件逐字节一致。
