# 鸿蒙 Ladybird 四项验收

2026-11-25 19:48（香港时间），`git ls-remote` 查得上游 master 为 `b1e03741225da399b18db2a0b017977fab03fafb`。GitHub Compare 返回冻结提交为共同祖先，master 领先 57 个提交，冻结分支独有 0 个提交。本次签名双包及对应回归使用冻结版本。

2026 年 11 月 25 日。上游冻结于 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`。最终双包取自干净的移植仓库提交 `377877080f84ca646ef5b7943f4cd5ad3d2687df`。两版均已通过主机 SDK 签名验证，真机功能和性能按下列完整 SHA-256 分别验收。

| 最终包 | 签名 HAP 的 SHA-256 | 包内原生库 | 使用 ThinLTO 的翻译单元 / 编译数据库总数 |
| --- | --- | ---: | ---: |
| 普通版 | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` | 98 | 2486 / 2738 |
| GPU 版 | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` | 100 | 2488 / 2742 |

两版的 16 条目标 Cargo 规则均使用 release。ThinLTO 覆盖直接编入共享库和模块的 C/C++，LibJSObjects 中的 VM.cpp 沿用 Release 优化。JIT 当前签名未声明或取得受限权限。布局、启动、媒体及性能等历史数据在下表保留原包归属。构建证据位于 `build/final-release-24.GJOwYW/pair/` 下各版的 `engine.json`、`qt-plugin.json` 和 `hap/release-evidence.*/package/`。

| 用户目标 | 有证据的结果 | 交付前还缺什么 |
| --- | --- | --- |
| 对齐上游 | 主题补丁、上游删除文件的去向和逐库版本已归档。主机从冻结源码构建过签名双包。HAD-W32 的 `25344c0a` 和 `f3411f74` 各 10/10 次到达欢迎页，两份用户设置逐字节一致。 | 最终两版的 Qt 插件都与本次构建的 SDK strip 输出逐字节一致。待按最终哈希完成真机回归。交付时记录当时与 master 的差距。[迁移表](upstream-2026-11-25.md) · [依赖版本](upstream-dependencies-d8ecca134.md) · [双包真机记录](device-batch-regression.md) |
| 鸿蒙接口和硬件 | 上述两包均通过 HTTPS 正负例、PDF、中文组合输入与失焦重入、单指和双指触控。媒体路径已接入 OHCodec 和 OHAudio。无 ACL 普通候选 `9c1009cd` 已验证手动确认框；0056 普通包 3544f092 已验证缺少正确 ACL 时网页继续执行。 | 最终包上采硬软解帧数、丢帧、CPU、静音回调、代理/直连唯一请求、文件选择与权限拒绝、网页亮屏、内存告警。JIT 授权正例需要具备自带引擎权限的签名。剪贴板人工项须保留用户原始内容。[能力矩阵](ohos-capability-matrix.md) · [JIT 实测](javascript-jit-settings.md) |
| 性能与系统浏览器对照 | 0047 在同机五对滚动中的中位数为 43.87 FPS，帧间隔 P95 为 49.336 ms，系统浏览器分别为 113.20 FPS、8.665 ms。三份本地镜像已有逐轮 Navigation Timing。 | 固定亮度后完成候选 A/B。旧 MotionMark 第三对亮度漂移，JetStream 首轮网页进程退出，两项均无可用于正式对照的完整成绩。最终表仍缺同条件下的优化前后、最终包与系统浏览器两组对照。用户取消 Mac JIT 性能对比，收益留待用户获授权、手动启用后在鸿蒙设备评估。[逐项实测](ohos-performance-comparison.md) · [滚动帧归因](scroll-frame-identity.md) |
| 响应式、平板与手机 | 主机 Qt 有多尺寸矩阵，HAD-W32 自由窗口验证六种几何。平板模拟器进入欢迎页，横竖屏切换保留进程。手机模拟器能安装并显示能力提示，当前手机镜像缺少网页服务所需的原生子进程能力。 | 最终包上复测窗口、标题栏、系统外观、避让区和旋转。手机网页浏览依赖替代进程架构，本轮已交付方案。[窗口设计](ohos-responsive-window.md) · [手机与平板实测及进程方案](mobile-adaptation-0045.md) · [2in1 模拟器外观](had-appearance-titlebar.md) |

真机测试使用无线 HDC。接电、熄屏策略、媒体音量、亮度与前台在各轮记录中单独核对。最终交还需在所有设备测试退出后回读；之前的恢复回执只覆盖其所属轮次。[设备记录](device-acceptance-d8ecca134.md) · [恢复清单](closeout12-recovery.md)

### 启动图标与重新打包

本轮最终双包从移植仓库提交 `3778770` 的干净检出构建，使用该提交已跟踪的 Ladybird 图标。主工作区中用户修改的 `CMakeLists.txt` 和新图标目录 `assets/harmonyos/launcher/` 保留在原处，未进入这次双包。若要发布新图标，先在自己的分支审阅并一并提交 CMake 中的图标映射和该目录的资源，再从包含这份提交的工作树运行下列命令，选择一个新的输出目录。

    bash scripts/build-browser-release-pair.sh "$PWD/build/release-with-launcher-icons"

重新打包后，两份签名 HAP 都会有新的 SHA-256。请按各版的 `package/package.sha256` 识别新包，覆盖安装后核对桌面图标与启动画面。
