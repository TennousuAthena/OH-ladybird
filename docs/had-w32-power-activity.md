# HAD-W32 的活动时间戳

2026 年 11 月 25 日，HAD-W32，香港时间。普通包和 GPU 包的滚动样本都在滑动前中止。设备的持久化 hilog 保留了两个事件窗口。以下时刻取自设备自身的日志，精确到毫秒。

| 样本 | 项目操作 | uitest 按下、抬起 | PowerSvc 两次发布 USER_ACTIVITY | Last Refresh |
| --- | --- | --- | --- | --- |
| 普通包，15:56 | 点击窗口最大化，坐标 2174,117，PID 7145 | 13.957、14.061 秒 | 13.960、14.960 秒 | 76993855 → 76994854 |
| GPU 包，16:02 | 点击恢复标签页提示的 Not now，坐标 1367,356，PID 11391 | 41.968、42.073 秒 | 41.971、42.972 秒 | 77381866 → 77382866 |

两次首个广播均在注入按下后 3 毫秒出现。第二个广播由同一个 PowerSvc 线程发出（PID 1842，TID 5953），分别晚 1000 和 1001 毫秒。普通包的按后电源回读在 15:56:14.135 开始，落在两个广播之间。15:46 的静音样本也能对上：uitest PID 63672 在 15:46:03.695 和 03.797 记录按下、抬起键 22，PowerSvc 在 03.694 和 04.694 发布广播。这里观察到的是广播发布者；广播行没有给出第二次刷新的发起 UID 或事件类型。单凭进程号和时间差不足以识别真实输入。

原始系统日志位于工作区 `build/had21-power.Rd4Qg1gj/decoded/`，文件序号分别为 565、569、559。对应采集器的前后读数在 `build/had-fixed16.qkvvEaA5/` 的普通与 GPU 两个 22 批目录内。系统日志含其他应用的信息，复核时可按时间、标签和进程筛选。

公开 OpenHarmony 电源管理源码的比对版本为 `8702c4da9658d16d005afd38c5f431a2de1b0bbf`。该版本的 `services/native/src/power_state_machine.cpp` 第 802–810、2615 行只保存和导出最近一次活动的时刻。限流常量在 `interfaces/inner_api/native/include/power_state_machine_info.h` 第 45 行，为 100 毫秒。公开接口在 `services/native/src/power_mgr_service.cpp` 第 1451–1476 行记录调用方并进入内部方法；指针输入、轴输入和亮屏锁也可直接调用内部方法。可对照 `services/native/src/wakeup/wakeup_controller.cpp` 第 832、882 行与 `services/native/src/runninglock/running_lock_mgr.cpp` 第 112 行。上述源码用于辨认可能的入口；本机系统镜像的构建提交尚未核实。
