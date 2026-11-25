# HAD-W32 冷启动同窗预检（2026-11-25）

0047 的 SHA256 为 `3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62`。设备证据在 `build/had-fixed16.qkvvEaA5`。默认窗口诊断 `21-cold-0047-measure` 两端各有五次栅栏和真实 DOM 回执，ThinLTO 诊断 `21-cold-thinlto-measure` 两端各一次。均排除出同条件对照。

在 3120×2080 桌面，以相同参数请求模式 102、位置 (0,75)、尺寸 2280×1710。非计时网页直接上报数值，证据在 `22-viewport-0047-probe/floating-*-viewport.json`。同路径的窗口表记录实际 PID、WinId、模式和每次焦点。

| 浏览器 | 实际外窗 XY | 外窗物理像素 | 网页 innerWidth × innerHeight | devicePixelRatio |
| --- | --- | --- | --- | --- |
| Ladybird | (0,75) | 2280×1710 | 1193×776 | 1.8999999999999997 |
| 系统 | (143,151)、(76,151) | 2280×1710 | 1201×769 | 1.899999976158142 |

系统同一进程内两次读回还出现了焦点窗口切换。内容宽高不同已足以排除此组；未用默认窗口成绩填补，未启动正式五对。

`22-system-window-return-probe/maximized.txt` 记录系统浏览器本轮窗口 557 恢复全屏、矩形为 (0,0,3120,2080)。其后默认冷启动新 PID 50260 又出现多个自由窗，窗口偏好未证实持久恢复。未清理系统浏览器的个人会话。`22-system-window-return-final-stable.txt` 和 `22-system-window-return-final-display.txt` 记录退出应用后回到桌面 7、自动亮度开启。原包及两设置原件的比对在 `22-system-window-return-return/`。
