# d8ecca134 真机验收记录

HAD-W32 通过无线 HDC 连接。系统报告 OpenHarmony 7.0.0.109，软件标识 HAD-W24 7.0.0.115(SP11C00E100R13P5)。正式安装和回归的证据目录为 build/accept-d8ecca134-device。

## 保活和静音

设置 → 系统 → 开发者选项从顶到底的重叠界面导出保存在 build/accept-9b0af880d-device/developer-{top,1,2,3,4,5}.json。该机型显示充电温度限制、USB 调试及无线调试等选项，未找到充电时保持唤醒开关。经确认，使用设置 → 电源和电池 → 屏幕与睡眠的交流供电项执行等价流程。

接通电源时闲置熄屏与睡眠原值均为永不，电池供电时分别为 15 分钟和 30 分钟。界面节点见 power/settings-before.json。无线连接时读到 pluggedType=1、AWAKE、ScreenOffTime=-1ms、Last Screen Off=23440592。原值已经满足保活需求。静置观察以 power/before.time 和 after.time 为界，比较两次 PowerManagerService 与 BatteryService 快照。验收关闭时另行回读原设置并记录前台。

音频、视频和双浏览器媒体基准须在媒体音量置零或系统静音并回读后运行，结束恢复原值。当前预检未播放媒体。

2026-11-25 03:21:36 至 03:36:36（香港时间），设备静置 15 分钟。前后均为 AWAKE、交流供电，最近熄屏时间均为 23440592。结束本次启动诊断时，重新从设置界面读取了四项策略。交流供电两项仍为永不，电池两项仍为 15、30 分钟。系统回读和界面导出在 power/close-{power.json,power.txt,battery.txt,windows.txt}。设置窗口已关闭，焦点回到桌面 SCBDesktop4（7）。接管前的系统浮层 SCBSystemMomentXPane（94）已经消失。此次没有播放音频、调整音量或改变电源策略。

## 普通包启动故障与修复验证

| 样本 | 欢迎页 | 证据及原因 |
| --- | --- | --- |
| 普通包 701e9731 | 0/2 | normal-first、normal-second 和 normal-second-dfx.log。网页进程在初始化 JS 控制台时崩溃。 |
| 仅调整 TLS 链接顺序 f8f228cb | 0/1 | shared-tls/startup 和 shared-tls/dfx.log。栈前进到创建 JS HostObject，两个 JS 运行时各自拥有堆基址。 |
| 按上游将 JS 运行时并入 LibWeb，a775761d | 1/1 | folded-js/startup/summary.json。欢迎页、窗口、服务进程和事件循环均就绪。6265 ms 为采集器轮询到就绪的上界。 |

启动修复提交为 fa0cf7e。覆盖安装前后的两份用户设置逐字节一致，原文件和回读位于 folded-js/settings-before 与 folded-js/startup/settings-after。这三组包均早于第三方库统一升级。正式双包十轮回归另行计数。
