# d8ecca134 真机验收记录

HAD-W32 通过无线 HDC 连接。系统报告 OpenHarmony 7.0.0.109，软件标识 HAD-W24 7.0.0.115(SP11C00E100R13P5)。正式安装和回归的证据目录为 build/accept-d8ecca134-device。

## 保活和静音

设置 → 系统 → 开发者选项从顶到底的重叠界面导出保存在 build/accept-9b0af880d-device/developer-{top,1,2,3,4,5}.json。该机型显示充电温度限制、USB 调试及无线调试等选项，未找到充电时保持唤醒开关。经确认，使用设置 → 电源和电池 → 屏幕与睡眠的交流供电项执行等价流程。

接通电源时闲置熄屏与睡眠原值均为永不，电池供电时分别为 15 分钟和 30 分钟。界面节点见 power/settings-before.json。无线连接时读到 pluggedType=1、AWAKE、ScreenOffTime=-1ms、Last Screen Off=23440592。原值已经满足保活需求。静置观察以 power/before.time 和 after.time 为界，比较两次 PowerManagerService 与 BatteryService 快照。验收关闭时另行回读原设置并记录前台。

音频、视频和双浏览器媒体基准须在媒体音量置零或系统静音并回读后运行，结束恢复原值。当前预检未播放媒体。
