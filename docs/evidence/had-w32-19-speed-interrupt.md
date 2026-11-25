# HAD-W32 · 0054 修后 Speedometer 中断回执

2026-11-25 15:34（香港时间），修后包的首个 Ladybird 样本因无人输入期间 Last Refresh 从 75634549 前进到 75635550 作废。收尾观察又从 75667249 前进到 75668249。现场回执不足以判定变化来源，本轮没有分数。原始证据在工作区的 build/had-fixed16.qkvvEaA5。

- 新静音会话开始前及启动浏览器前都核对了扬声器 ID 1。静音时命名 MUSIC 为 0、命名与数字静音位均为 1、保存音量为 11。新旧恢复日志均为 restored。中断后的独立只读音量快照与接管时完整表相等，MUSIC 11，未静音。
- 已恢复签名原包 9c1009cd0081855726c241d2346f759c030a54dfb725a35edb6b08e9503af73a。两个设置文件和接管基准逐字节相等。
- 设置页失焦时恢复程序停在点击前。三次只读回执均显示自动亮度 OFF、亮度 73，实际前台为 Ladybird 窗口 499。五分钟接电无输入观察从 15:35:50 开始。
- 原始文件包括 19-speed-after-failure.txt、19-speed-after-exit-idle.txt、19-return-display.log、19-interrupt-*-WindowManagerService.txt、19-interrupt-audio-{v,d}.txt 和 19-recovery-idle 下的分次电源、显示和电池回执。
