# HAD-W32 关闭验证窗口后的交还回执

2026-11-25，0054 修后 Speedometer 在发出首个 force-stop 前检测到 Last Refresh 从 76383588 增至 76384589，本轮没有产生有效成绩。安装前后各有一次 QAbility 启动，本轮还有关闭设置和静音键 22。现有读数不足以把变化归因于其中某个事件。

恢复时两次交流供电观察间隔 302.6 秒，Last Refresh 保持 76385589。核对返还原包的启动回执和当前窗口后，关闭 Ladybird PID 64054、WinId 503。进程与窗口退出后连续稳定四秒，Last Refresh 保持不变。

在 Ladybird 已关闭时，直接以应用包名执行 hdc file recv，读得两个设置文件（59 和 295 字节），逐字节匹配接管基准。前置设置、恢复自动亮度 ON 并关闭设置后，WindowManagerService 两次读回原 SceneBoard 桌面窗口 7，音量全表匹配初值，扬声器 ID 1、MUSIC 11、未静音。

原始证据位于 build/had-fixed16.qkvvEaA5，包括 20-recovery-idle、20-speed-install-window-exit/settled.json、20-speed-closed-files、20-speed-recovery-final-display.txt、20-speed-recovery-final-stable.txt 和 20-speed-recovery-final-audio-{v,d}.txt。
