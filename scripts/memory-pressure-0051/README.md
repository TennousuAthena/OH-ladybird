# 0051 内存告警的主机复验

在移植仓库根目录运行。需要带 QtCore 的主机 Qt 6.12、CMake 和 C++20 编译器。

    cmake -S scripts/memory-pressure-0051 -B build/0051-host -DCMAKE_PREFIX_PATH="$PWD/.local/qt-host-6.12.0"
    cmake --build build/0051-host
    ctest --test-dir build/0051-host --output-on-failure

测试编译实际的 OhosMemoryPressureObserver，以桩提供应用环境回调，用另一个线程发送通知，由真实 Qt 事件循环执行缓存释放回调。覆盖 0、1、2、4、5、6 六档告警，验证同批重复通知合并，隐藏或未知级别跳过，析构时注销并丢弃排队和迟到通知。该检查覆盖线程和生命周期；鸿蒙系统投递、缓存释放量及恢复重绘需要另取设备证据。

## HAD-W32 独立验收

供设备负责人在含 0051 的候选包已安装、屏幕解锁且窗口可独占时运行。主机需要 Python 3 和 Pillow。每次使用新的输出目录，`--device` 必填；`--hdc` 可指定 SDK 的 HDC 路径。默认发一次 0 级通知，可选 1 或 2。

    python3 scripts/memory-pressure-0051/accept.py --device "$DEVICE_KEY" --level 0 --output build/memory-0051-device-01

脚本用临时回环转发打开唯一测试页。热启动忽略 URL 时会新开标签并通过地址栏导航。初始画面确认后，检查目标系统的 `aa send-memory-level -h`、精确包名 `moe.kiwi.ladybird`、主 PID 和焦点窗口，仅执行一次 `aa send-memory-level -p PID -l LEVEL`。整个流程只使用这个定向通知接口。切回后测试标签留在前台，本轮转发和设备临时截图自动清理。

| 证据 | 判读 |
| --- | --- |
| 投递与回调 | `summary.json` 中的 `injection` 保存帮助、目标 PID、命令回执及退出码。`freshTrimRecords` 要求投递后出现该 PID 和级别的新 0051 分派日志。历史匹配记录单独保留。该日志证明 GUI 线程分派了清理请求。 |
| 系统已有记录 | 前后只读查询 HiLog。保存目标 PID 的内存相关行，并在 AbilityManagerService、MemMgrService 标签内筛选明确提及目标 PID 或包名的相关行。标签无记录、权限不足和日志脱敏均可能限制可见性。 |
| 同页重绘 | 回桌面须观察到焦点转移到另一进程。返回后 PID、窗口号、随机文档 ID 和非零滚动位置须一致，页面依次报告 visible、hidden、visible。双帧回执与前后 JPEG 中两处实际变色共同确认重绘。 |
| PSS | 复用 `collect-browser-pss.py`，在通知前、通知尝试后及回切后保留逐 PID 原始读数。进程归属集合一致才计算相对基线的带符号差值（KiB）。增长或不变均可如实记录；单次差值不能衡量全部缓存释放量。 |

退出码 **0** 表示四项判据通过。**2** 表示目标系统明确未提供定向命令，且回切与 PSS 观测完成。**1** 表示未通过或证据不足，包括帮助无法识别、通知被拒、仅有旧日志、像素不符和进程集合变化。若定向接口缺失且其他观测也失败，总退出码为 1，`injection.capability` 仍保留缺失状态。

主机端到端复验使用完整版 Chromium、Python 包 `websockets` 和 Pillow。HDC、系统日志和 PSS 使用桩，测试页、同源回执、真实标签切换和截图像素使用隔离浏览器。以下命令覆盖成功、无定向命令及仅有旧日志三种情况。

    python3 scripts/memory-pressure-0051/test_accept.py --chromium "$CHROMIUM" --output build/memory-0051-host-01
