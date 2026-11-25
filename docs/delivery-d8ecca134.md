# 鸿蒙 Ladybird 四项验收

**真机交还待办（2026-11-26，香港时间）。** HAD-W32 最后一次有效轮询于 00:22:32 完成。指定目标从 00:57:30 到 06:57:31 连续 13 轮返回 E001005。当前供电、锁屏、亮度和焦点均无法从这些轮次判断。用户回来后请解锁、接交流电、打开自动亮度、确认耳机断开，再确认无线调试已开启且主机与设备同网，或接 USB。若仍不可达，只需把无线调试页的当前 IP:端口发给持机者。[连接诊断与持机者续跑手册](device-rerun-47.md)

主机监听、模拟器交接及 HAD-W32 临时文件、转发与项目窗 682 的最后可证状态见 [#64 收尾核对](release64-closeout.md)。

## release58 最终签名包

下列三代包均取自冻结上游 d8ecca134，构建身份和真机成绩逐代归属。

| 版本 | 普通 SHA-256 | GPU SHA-256 | HAD-W32 性能 |
| --- | --- | --- | --- |
| 11 月 25 日原包，377877080f | 8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92 | 2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27 | 三页导航与冷启动数字归属普通包。 |
| 中间包，056f8c7009 | e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520 | 96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957 | 两包均待测。 |
| 最终包，4d7ca76bf0 | a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc | aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81 | 两包均待测。 |

完整源码提交为 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。相对中间包唯一产品改动是 `patches/ladybird/0058-ohos-picker-replace.patch`，涉及系统选择器授权下载、覆盖回滚、错误显示及 hilog 链接。两版使用相同的 Release 与 ThinLTO 配置，普通版 2486/2738 个编译单元、GPU 版 2488/2742 个编译单元启用 ThinLTO。实际签名 HAP 路径、每包证据及校验值见[构建回执](../build/release58.WJ3dbzYU/pair/verified-pair.json)。两份 HAP 已独立复算 SHA-256。用户工作区的启动图标及对应构建和文档改动均未纳入。

最终双包在二合一模拟器上分别完成了公共首存、同名确认 Replace、显式选择已有文件。每包三个阶段均返回同一 URI 和 inode，三份不同的 24 字节附件逐次与公共文件读回一致。两个包的最小化、切标签都观察到了系统 SCREEN 锁释放和返回后重新申请；592 和 608 vp 两侧的数字查找均完成三处匹配、前后切换与关闭。HAD-W32 上这三项仍待复核。[六次公共文件回读与残留检查](emulator-public-save-54.md) · [系统锁原件](release58-wake-lock-62.md) · [查找回执](responsive-emulator-57.md) · [最终包模拟器功能矩阵](release58-final-emulator-regression-62.md)

## 下一版候选

- **查找栏跨屏重排。** 主机可用 `python3 scripts/responsive-56/test_geometry.py` 复现。查找栏已打开且动画结束，在内容宽 899 个逻辑像素时切换密度比例（0.5 → 1.5），仅收到一次密度变化、没有 Resize 或 Move，栏高停在 110，期望为 158，上一个按钮下方被裁 19 个逻辑像素。动画或随后一次 Resize 会使其恢复；真实跨屏的事件序列待采。下一版候选修法是在密度变化后安排下一轮布局重排。[窗口设计与主机回放](ohos-responsive-window.md)
- **公共文件 Replace 的真机复核。** release58 的本轮公共文件验收限于模拟器。HAD-W32 上还须复验公共首存、确认覆盖同一 URI、显式选中已有文件，并按回调 URI 核对回读内容。[公共文件验收](emulator-public-save-54.md)

**平板与手机触控待办。** HAD-W32 历史真机和中间普通、GPU 包的二合一模拟器，在 600×900 vp 窗口中的地址栏可见外框均约 53 物理像素，按各自系统密度 1.9 换算为 27.9 vp，低于 40、44 和 48 vp 三个对照尺寸。三个原始窗口裁图的 x=510、570、630 均可复核 y=91–143 的色差边界。截图只能量出可见部分；实际可点击区是否延伸至外框上下，仍需在设备上点按验证。手机镜像目前只能显示能力提示，未取得手机网页工具栏的测量值。[窗口原件与触控测量](ohos-responsive-window.md) · [非单位比例断点及离屏点击](responsive-emulator-57.md)

## 历史对照：11 月 25 日原包与 #54 / #56 中间包

| 项目 | 旧双包（11 月 25 日真机基线） | 新双包（#54 / #56） |
| --- | --- | --- |
| 产品源码提交 | `377877080f84ca646ef5b7943f4cd5ad3d2687df` | `056f8c70091180f27384f4160f5351a4b7f10069` |
| 普通 SHA-256 | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` | `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520` |
| 普通 HAP（仓库相对路径） | `build/final-release-24.GJOwYW/pair/ohos-browser/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap` | `build/release54.ROdAiDe4/pair/ohos-browser/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap` |
| GPU SHA-256 | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` | `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` |
| GPU HAP（仓库相对路径） | `build/final-release-24.GJOwYW/pair/ohos-browser-webgl-shared-gpu/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap` | `build/release54.ROdAiDe4/pair/ohos-browser-webgl-shared-gpu/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap` |
| 构建回执 | `build/final-release-24.GJOwYW/pair/verified-pair.json` | `build/release54.ROdAiDe4/pair/verified-pair.json` |

两代共用冻结上游 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`。新普通和新 GPU 使用同一干净产品提交。相对旧提交的完整产品差异为以下四个文件。

- `platform/ohos/OhosDisplaySleepInhibitor.cpp`：通过平台窗口句柄取得亮屏锁窗口 ID。
- `platform/ohos/OhosWindowDensity.h`：从 Qt 平台屏幕读取 OHOS 显示密度，作为每 vp 逻辑像素的布局比例输入。
- `cmake/ohos-qt-frontend.cmake`：接入上述平台实现所需的链接依赖。
- `patches/ladybird/0057-ohos-picker-save.patch`：取自 `f3a9dc9` 的另存修复，含写入失败回滚。

修订双包的主机和 API 26 二合一模拟器结果如下。两包的 HAD-W32 复验待测。下文 11 月 25 日的“最终包”及功能和性能数字均属旧包。[真机性能状态](ohos-performance-comparison.md)

| 项目 | 旧双包 | 修订双包 | HAD-W32 修订双包 |
| --- | --- | --- | --- |
| 公共另存（模拟器） | 两包公共目标均为 0 字节；旧普通包两次 rename 被拒（errno 13）。 | 修订两包公共首存均回读 22 字节，私有暂存已清理。普通包确认 Replace 后再次获授同一非空 URI，保存失败，原 24 字节和 inode 保持；设备 errno 未取得。GPU 对同一非空 URI 缺证。两包点选旧文件后获授去扩展名的新路径时均成功另存，原文件保留。[公共文件与回调原件](emulator-public-save-54.md) | 首存及同名行为待测。 |
| 系统亮屏（模拟器） | 网页返回 sentinel，但四轮共 12 个采样点均无本窗口活动 SCREEN 锁。 | 普通、GPU 各测切标签后关页、最小化后导航两条流程，四轮本窗口系统锁均为 0 → 1 → 0 → 1 → 0。[系统锁表与页面回执](emulator-wake-55.md) | 四场景待测。 |
| 密度与亮屏调用方（主机） | 旧调用方使用 Qt 空指针桩。 | 新调用方改取平台句柄，每包 4 个 Qt 运行库及 9 个插件与对应旧包字节相同。已核普通 98、GPU 100 个 arm64 ELF 的 SHA-256，分别读得 83、85 个 GNU Build ID。[签名 ELF 身份清单](release54-signed-elf-audit.md) | 实际密度、布局和锁表待测。 |

修订双包在二合一模拟器还完成以下补采。

- **JIT 设置与权限回退。** 两包默认关闭；确认风险并重启后，新 WebContent 均收到开启请求，回报 acl-denied、active=false，测试后设置已恢复。 获授权后实际执行 JIT 的正例仍待验。[二合一补采回执](release57-offline-functional.md#jit-与内存重试对照)
- **内存告警与返回。** 两包最小化后均收到 level 0 并派发缓存清理，同一文档经历 visible → hidden → visible；唤回时 PID、窗口、滚动位置 120 和像素标记保持。首轮 Home 仍缺 hidden 事件。 PSS 为单轮观察。[二合一补采回执](release57-offline-functional.md#jit-与内存重试对照)

以上两项的修订双包 HAD-W32 回归待测。响应式最终原件齐备后再作最终交付复核。

**交机后的持机者操作。** 唯一持机者按[真机续跑手册](device-rerun-47.md)归档 AudioPolicy 原表，核实并关闭唯一残留的 Mirror project 项目窗（历史 682），保全原窗 605–610，全程不操作蓝牙。SPEAKER 下的 JetStream、视频和 OHAudio 仍须通过全设备静音门；A2DP 只允许零命中的 Speedometer 和程序化滚动采分。MotionMark 成绩栏留空，冷测强停会波及共享进程的六原窗。

**上次有效交还回读（11 月 26 日，香港时间）**　当时设备在电池供电下已熄屏。00:22 的显示服务读数为自动亮度 OFF、亮度 61，焦点在锁屏窗口 18。此前尝试恢复时，系统浮层 684 持有焦点，设置窗口未能取得焦点。用户回来后请解锁，进入系统设置的“显示和亮度”，打开自动亮度开关，让系统按环境光调节亮度。亮度滑块无需手调。项目窗口 682 的唯一标签为 Mirror project；用户原有的六个浏览器窗口 605–610 均保留，原焦点为 605。三列交还记录见 `build/acceptance-24-holder/resume40/return44/receipt.md`，锁屏回读见 `build/acceptance-24-holder/resume40/power43/1795623749902/`。

2026-11-26 00:27（香港时间），`git ls-remote` 查得上游 master 为 `aef80893330f71f3b79be6eec10dc42516f6294c`。GitHub Compare 对这两个完整提交 ID 返回共同祖先 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`，上游领先冻结版本 143 个提交，冻结版本独有 0 个提交。前一晚 22:50 的差距为 96 个提交。本次签名双包及对应回归均使用冻结版本。

2026 年 11 月 25 日。上游冻结于 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`。最终双包取自干净的移植仓库提交 `377877080f84ca646ef5b7943f4cd5ad3d2687df`。两版均已通过主机 SDK 签名验证，真机功能和性能按下列完整 SHA-256 分别验收。

| 最终包 | 签名 HAP 的 SHA-256 | 包内原生库 | 使用 ThinLTO 的翻译单元 / 编译数据库总数 |
| --- | --- | ---: | ---: |
| 普通版 | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` | 98 | 2486 / 2738 |
| GPU 版 | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` | 100 | 2488 / 2742 |

两版的 16 条目标 Cargo 规则均使用 release。ThinLTO 覆盖直接编入共享库和模块的 C/C++，LibJSObjects 中的 VM.cpp 沿用 Release 优化。JIT 当前签名未声明或取得受限权限。布局、启动、媒体及性能等历史数据在下表保留原包归属。构建证据位于 `build/final-release-24.GJOwYW/pair/` 下各版的 `engine.json`、`qt-plugin.json` 和 `hap/release-evidence.*/package/`。

取包时在上述 `pair/` 下选择 `ohos-browser`（普通版）或 `ohos-browser-webgl-shared-gpu`（GPU 版），两者的相对文件名均为 `hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`。先用 `shasum -a 256 "$BROWSER_HAP"` 与上表对应版本逐字核对，再将同一文件用于覆盖安装。切回另一版时同样核对该版哈希，两版共用包名并保留用户设置。[安装、启动与打开网页](build-and-package.md#安装到真机并打开网页)

| 用户目标 | 有证据的结果 | 交付前还缺什么 |
| --- | --- | --- |
| 对齐上游 | 主题补丁、上游删除文件的去向和逐库版本已归档。最终双包均从冻结源码构建，Qt 插件各自与 SDK strip 输出逐字节一致。最终普通版与 GPU 版在 HAD-W32 均 10/10 次到达欢迎页。 | 交付时记录与 master 的差距。[迁移表](upstream-2026-11-25.md) · [依赖版本](upstream-dependencies-d8ecca134.md) |
| 鸿蒙接口和硬件 | 最终双包通过 PDF、触控、图像像素和标签导航。普通包通过中文输入，GPU 包通过 NativeImage 与 GPU 失效恢复。两包均观察到内存告警派发和缓存清理。 | 两例 HTTPS 缺请求级归因；其余未通过和待手工项按下方原件逐项列出。JIT 授权正例仍需要具备受限权限的签名。[能力矩阵](ohos-capability-matrix.md) · [JIT 实测](javascript-jit-settings.md) |
| 性能与系统浏览器对照 | 最终普通版与系统浏览器已完成 Go、Lua、Python 三页各五对暖进程导航，三页均为普通版 load 较早、DOMContentLoaded 较晚，配对差见下表。历史 0047 与系统的五对滚动中位数分别为 43.87 和 113.20 FPS，帧间隔 P95 分别为 49.336 和 8.665 ms。 | 优化前后同条件对照及最终包其余性能项目仍待补齐。最终普通版对系统的手指滚动仍为 0/5。#35 主机回放 309 行原件，首次滑动可结算，第二次广播可归属但手势回执不完整。两次滑动各有 232、49 个注入点，目标 MMI 只记录 2、1 条投递，无法逐点确认。最终普通版旧冷启动原件 10/10 到达欢迎页，0/10 有可核验的呈现栅栏；系统浏览器与原六窗共用进程，冷启动对照 0/5。旧 MotionMark 第三对亮度漂移，0047 JetStream 首轮标签崩溃，两者均缺正式五对成绩。用户已取消 Mac JIT 性能对比，鸿蒙 JIT 收益待获授权后实测。[逐项实测](ohos-performance-comparison.md) · [滚动帧归因](scroll-frame-identity.md) |
| 响应式、平板与手机 | 主机 Qt 有多尺寸矩阵，HAD-W32 自由窗口验证六种几何。平板模拟器进入欢迎页，横竖屏切换保留进程。手机模拟器能安装并显示能力提示，当前手机镜像缺少网页服务所需的原生子进程能力。 | 最终双包在 HAD-W32 已通过标题栏与六种自由窗口尺寸；本机系统外观待专项。手机网页浏览依赖替代进程架构，本轮已交付方案。[窗口设计](ohos-responsive-window.md) · [手机与平板实测及进程方案](mobile-adaptation-0045.md) · [2in1 模拟器外观](had-appearance-titlebar.md) |

真机测试使用无线 HDC。接电、熄屏策略、媒体音量、亮度与前台在各轮记录中单独核对。最终交还需在所有设备测试退出后回读；之前的恢复回执只覆盖其所属轮次。[设备记录](device-acceptance-d8ecca134.md) · [恢复清单](closeout12-recovery.md)

### 最终双包 HAD-W32 功能回归（2026-11-25）

三页各五对，逐对计算最终普通版减系统浏览器，再取中位数。负值表示普通版较早到达该事件。

| 暖进程导航时刻 | Go | Lua | Python |
| --- | ---: | ---: | ---: |
| responseStart（ms） | −18.3 | −31.9 | −28.3 |
| load 结束（ms） | −223.5 | −282.4 | −279.3 |
| DOMContentLoaded 结束（ms） | +84.0 | +31.3 | +32.0 |

系统浏览器进程组包含原有六窗和测试窗，普通版仅有测试窗，两侧 PSS 不可直接比较。30 次导航的服务端日志显示两端请求了相同静态文件且均返回 HTTP 200。正式回执未记录 load 时客户端已完成的资源或首次可见内容。#33 镜像补诊因日志丢失后恢复固定条件的最早时间（21:57）晚于截止时间（21:55），真机补采 0 轮。主机 Chromium 回放验证了探针能记录资源与绘制时刻，真机两端谁先显示内容仍待实测。[三页数据与证据边界](ohos-performance-comparison.md#30-最终包三镜像实测2026-11-25)

Mencius 本轮真机归档为 `build/acceptance-24-holder/live/functional/`。以下路径均相对于该目录的 `normal/` 或 `gpu/`。主机复算了两份 `entry-default-signed.hap` 的完整 SHA-256，与本文开头的最终包、`install/package.sha256` 及汇总所列哈希相符。两次覆盖安装均成功。启动回执的 `installedHapVerified` 均为 false；设备侧受保护 HAP 的字节摘要未独立读出。

| 功能回归汇总 | 通过 | 失败 | 待手工 | 待专项 |
| --- | ---: | ---: | ---: | ---: |
| 普通包 | 9 | 6 | 5 | 1 |
| GPU 包 | 10 | 7 | 5 | 1 |

合计 44 个包级项目。按主回归 `summary.json` 的判定计数；下表保留失败项目中已经观察到的结果。

| 项目与原件 | 普通包 | GPU 包 |
| --- | --- | --- |
| 覆盖安装与冷启动（`install/`、`startup/summary.json`） | 安装通过，**10/10** 次新进程到达 Welcome，窗口标题及原生辅助进程就绪，两份设置前后逐字节一致。 | 安装通过，**10/10** 次满足相同条件，两份设置前后逐字节一致。两版的首次可交互耗时字段均为空。 |
| 标题栏与布局（`titlebar/`、`geometry/`） | 标题栏最大化、还原、最小化和重新激活通过；六种窗口尺寸通过，覆盖 360×780 至 1500×950 及横向 780×360。 | 同样通过标题栏状态切换与六种尺寸；六次布局回读均为 PID 30687，普通版为 14560。 |
| 上游网页与 PDF（`pages/summary.json`、`pages/pdf-viewer-check/`） | JS、WASM 陷阱、Canvas 像素通过。普通配置关闭 WebGL，两种 WebGL 上下文均未创建。PDF 渲染、放大通过，文字宽 469→522。 | JS、WASM、Canvas 及 WebGL 1/2 上下文均通过。PDF 渲染、放大通过，文字宽 522→576。 |
| 字体与图像（`pixels.log`） | 中文字体、缺字回退及 JPEG、PNG、WebP、AVIF 像素均通过；确认 WebGL 关闭。 | 同四种图像及字体检查通过；GPU 实例化绘制和纹理采样通过。 |
| GPU 专项（`native-image/acceptance.json`、`gpu-loss/acceptance.json`） | 普通版不适用。 | NativeImage 共享 22 项检查全部通过。注入 GPU loss 后，页面记录两组丢失/恢复计数各为 1，帧数继续增长，输入可用，未报网页错误。 |
| 触摸与标签（`touch/summary.json`、`tabs/summary.json`） | 点击、拖动、快滑惯性、慢拖无惯性、长按、中断、双指平移和缩放、Qt 回退通过；地址导航、切换首标签再切回、新标签快捷键通过。 | 同一组触摸和标签检查全部通过。 |
| 中文输入（`ime.log`） | 通过，网页回传输入框值「我我」「你好」及组合提交事件。 | 失败，采集器报「尚未找到测试页」，未进入组合输入判定。 |
| HTTPS（`https/summary.json` 及六个站点子目录） | example、kiwi 两个可信页加载；四个坏证书页面均未加载。自签、主机名错误、不受信根明确显示证书验证拒绝；过期证书显示 `SSL handshake failed`。 | 两个可信页加载，四个坏证书页面均未加载。自签、过期、主机名错误明确显示证书验证拒绝；不受信根显示 `SSL handshake failed`。 |
| JIT（`jit.log`、`jit/signing.json`、`jit/menu-report.json`） | WebContent PID 13957 报告未请求、实际关闭（disabled）。设置页 OCR 未唯一识别「JavaScript即时编译」，止于确认前。 | PID 29911 同样报告 disabled。当前 Ladybird PID 的窗口未取得焦点，未完成确认及重启验证。两包签名均未声明或获得受限权限。 |
| 下载、文件选择与权限（`files.json`） | 无法在 Download 下创建本轮目录 LB-0a282fee，actions 为空。 | 同一步止于 LB-0aab06fd。两包均已读到未声明相机、麦克风及两种定位权限；网页拒绝、实际下载及选择文件交互未验证。 |
| 媒体窗口与网页亮屏锁（`window/summary.json`、`web-wake-lock/summary.json`） | 两项均止于页面 ready 回执缺失，未到播放、切后台与返回，也未取得网页锁申请/释放记录。 | 同一步失败。两包另有本地手柄计数程序执行被拒的记录，无法从中取得实体手柄数。 |
| 定向内存压力（`memory/summary.json`） | 页面 ready 与像素匹配；系统接受向 PID 21519 注入 level 0，本轮日志记录已派发 cache trim。取得通知前后 PSS，缺少返回页面回执，整项失败。 | 同样取得 ready、像素及通知前后 PSS；系统接受向 PID 38947 注入 level 0，日志记录已派发 cache trim。返回页面回执缺失，恢复验证未通过。 |

**HTTPS 归因。** 按 James 对两份归档的复核，普通版 expired 与 GPU 版 untrusted-root 均只有通用握手失败文字，缺少对应 RequestServer 请求级错误码。这两例可以确认页面未加载，无法判定具体证书校验错误。两包的 HTTPS 专项因此均计失败；其余六个负例已有明确的证书拒绝结果。

两包编译数据库指向同一份 RequestServer 源文件。其 `Services/RequestServer/CURL.cpp:239` 将 curl 的连接期 TLS 错误和对端验证错误分别映射为两种错误，`Libraries/LibRequests/NetworkError.h:43` 给出原图中的两种英文提示。签名 HAP 内的 libssl 和 libcrypto 在两版中分别逐字节相同。截图中的提示差异真实存在；尚无逐连接证据说明差异在哪个握手阶段产生，也无法据此推断传输协议或竞态。

**0051 内存告警。** 空闲页面上未观察到释放。告警前后八个进程合计 PSS，普通包从 602250 升至 602348 KiB，GPU 包从 618522 升至 618624 KiB。每版各一次。日志确认清理请求已分派，现有实测尚未证明该操作能降低内存占用。逐进程原件见两版 `memory/summary.json`。

**手工与专项。** 两包各留五项手工验收，包括专用 SSID 上的代理与直连请求、实体手柄的连接/按键/轴值、物理触控板手势、测试账户的跨应用剪贴板，以及媒体音量与输出路由。首轮守卫静音后恢复，`../volume/original.json`、`../volume/restored.json` 与 `../holder.jsonl` 记录全表恢复，当时扬声器 MUSIC 为 11、未静音。每包另有一项 HAD-W32 系统外观待专项，要求浏览器正常退出并让系统设置处于前台。

**#36 视频与 OHAudio 待 SPEAKER 与全设备静音门通过后验收。** 系统报告三个本地可用输出：优先扬声器（MUSIC 11）及同一副 FreeClip 2 的 A2DP（id 8）、SCO（id 6），两条蓝牙路由的 MUSIC 各为 5。现有回执没有逐设备独立静音凭证，预检未发音量键。本环境未播放视频或 OHAudio，未修改蓝牙。最终普通版和系统浏览器均无本轮实机媒体数字。主机已核对带 AAC 音轨的三种视频样本及普通包日志格式。[性能表与原件](ohos-performance-comparison.md#36-视频与-ohaudio)

后续持机复核的 `build/acceptance-24-holder/resume27/progress.json` 仍记录相同功能计数。定向启动 GPU 版后，系统面板 648 继续持有焦点，Ladybird 窗口 645 未获焦；六个系统浏览器窗口无法逐窗确认测试 URL，持机者保留了这些窗口，媒体有效对数为 0。

### #43 未过功能项的归档复核

以下按实际运行的包和平台记账。最终包身份取自 `live/functional/summary.json`；表中 `live/`、`resume35/` 均相对于 `build/acceptance-24-holder/`。上方 44 项保留原轮判定。

| 项目 | 原件已证实的部分 | 最终包仍未证实的部分和阻塞点 |
| --- | --- | --- |
| 系统外观与旋转 | **同哈希双包，平板模拟器通过。** 普通版 PID 9519、GPU 版 PID 7070 各自保持同窗，系统和网页均由浅转深再回浅，同一文档的变化计数为 0→1→2，工具栏像素检查通过。手机模拟器中，能力提示在竖→横→竖三阶段保持同一窗口（普通 28、GPU 32）。原件见 `build/final-mobile-24-results/tablet/{normal-retry,gpu}/appearance/result.json`、同批 `tablet/result.json` 和 `phone/{normal,gpu}/geometry.json`。 | HAD-W32 双包的系统外观仍待专项。手机双包在读取系统当前外观时阻塞，详见 `phone/result.json`；手机本轮仅验证能力提示界面。 |
| 冷启动后输入 | **最终普通包，HAD-W32 5/5。** 独立冷起的五次 HTTP 回执各自匹配本轮 URL，DOM 记录目标元素收到可信点击。启动至点击依次为 2898、2748、2760、3638、2991 ms。见 `resume35/cold-normal/holder-result.json` 与 `capture/summary.json`。 | 实测时刻取决于注入点击的时机。原双包各 10 次启动的首次可交互字段仍为空，GPU 无该五轮回执。 |
| GPU 中文输入 | **历史 GPU 包通过。** `build/device-batch-gpu-regression/gpu-install/package.sha256` 对应 `f3411f74…`，同批 `gpu-ime/summary.json` 记录组合提交、输入框「我我」「你好」和 `passed=true`。 | 最终普通包已有同包阳性。最终 GPU 包止于测试页定位，尚未取得同包组合提交回执。 |
| JIT | 历史普通包 `9c1009cd…` 留有菜单确认图，默认 WebContent PID 23578 报 disabled，后续 HTTP 轮 PID 33140 报 requested、acl-denied、active=false。见 `build/accept-closeout-11/jit0052-menu-install/{package.sha256,jit-consent.jpeg,default-report.json,http-report.json}`。 | 最终双包已证实默认关闭；普通包的控件定位、GPU 包的窗口焦点分别阻断确认操作。同包确认、重启后的拒绝回执仍缺，实际开启还需要受限授权。 |
| 文件与权限、内存恢复 | 最终双包 `files.json` 各读出四项未声明权限。两份 `memory/summary.json` 均记录页面起始滚动位置 120、两个取样像素匹配、定向告警投递及后台焦点 PID 22533／窗 605。 | 文件夹创建失败后，两包的 actions、downloads、page 都为空，同名下载、取消与确认选取、网页权限拒绝均未证实。内存轮只有 ready 页回执，缺返回后同文档、滚动位置和像素验证。 |
| 系统代理与外设 | 历史插桩包 `b228b994…` 在 2in1 模拟器经代理及直连取得两份源站回执，浏览器 PID 3508、两个 RequestServer PID 3920/4062 均保持。[代理原件](evidence/proxy-0048/hot-fixed/summary.json) | 最终双包的系统 Wi-Fi 代理切换仍需专用 SSID。手柄计数程序执行被拒，实体按键/轴值、物理触控板和测试账户跨应用剪贴板均待手工验收。 |
| 播放、媒体窗口与网页亮屏锁 | 主机播放回执 `build/media-19-commit-playback/summary.json` 记录 H.264、HEVC、AV1 均 seek 至 16 秒，均有 hidden→visible 事件并继续播放。 | 最终双包的 `window/summary.json`、`web-wake-lock/summary.json` 均无 ready 回执，网页锁申请、释放及系统窗口常亮原值恢复尚未证实。视频硬解和 OHAudio 回调仍受 #36 的音频输出接管条件限制。 |

HTTPS 的八个真机负例及两例归因缺口见上方 HTTPS 项。保留各自已有的页面拒绝证据；通用握手失败的两例仍缺对应请求的错误码。

### 最终双包的 2in1 模拟器专项（第 47、49、51 批）

普通、GPU 双包均通过标题栏切换、JIT 勾选确认与重启后的权限拒绝及设置恢复、同名下载、取消与选择文件。GPU 包另通过基础模式中文输入。定向内存告警后，两版回到原窗，经点击取样均确认同文档、滚动位置 120 和匹配像素；Home 场景缺少网页隐藏与返回事件，完整专项仍未通过。[第 49 批模拟器与 HAD-W32 分栏矩阵](emulator-functional-49.md) · [第 47 批首轮记录](evidence/final-pair-2in1-review-47.md)

**旧双包在模拟器上公共另存失败。** 两个公共目标均为 0 字节；同名自动下载成功的是应用私有文件。修订双包已完成公共首存，碰撞回调仍有缺项。HAD-W32 旧轮止于创建测试目录，修订包待测。[旧轮原件](emulator-functional-49.md#文件权限与基础输入) · [新旧公共文件回读](emulator-public-save-54.md)

**旧签名双包的系统亮屏功能失效。** 两版均在取得窗口 ID 前退出。修订双包在二合一模拟器按窗口核验四轮系统锁申请、释放与恢复，HAD-W32 待复验。[旧包调用链](wakelock-53-final-elf.md) · [旧轮网页回执](emulator-functional-51.md) · [新包四轮系统锁表](emulator-wake-55.md)

### 无音频基准模式

**音频测试前置条件。** 2026-11-25 香港时间，AudioPolicy 的最高优先输出在 22:33:09 为内置扬声器 SPEAKER（`resume35/entry-routes.txt`），22:41:41 为 FreeClip 2 的 BLUETOOTH_A2DP（`resume35/audio37-1795617701/policy-routes.txt`），22:56:11 又为 SPEAKER（`resume37/standby-1795618570/routes.txt`）。原件均位于 `build/acceptance-24-holder/`。这三次快照只能确定采样时的优先路由。用户在场做视频或 OHAudio 测试前，请先确认耳机状态，可将耳机关机或带离设备，再回读可用输出、最高优先输出和各路 MUSIC 静音状态。耳机成为优先输出时，播放可能从耳机发声。测试期间没有操作耳机或更改蓝牙设置。

Speedometer 3.1 的默认 20 套、MotionMark 1.2 的默认 8 项、三份镜像和两种滚动页均通过七个指定表达式的静态筛查。JetStream 2.2 有 15 个子项引用命中资源，完整套件不能使用这项豁免。逐文件命中位置、命令与冻结版本见[页面审计](browserbench-audio-37.md)。

第 37–39 批的严格守卫要求 SPEAKER 路由。#40 为已审计零命中的程序化滚动页提供显式模式：每臂记录前后路由与音量表，运行前、中、后实时核查渲染流，只接受零流或守卫确认的暂停音乐实例。项目流、未知流、取证失败或主机与设备任一实测采样间隔超过 1 秒，均中止该臂。即使间隔合格，仍可能漏掉完全落在采样间隙内的短流。[程序化滚动验收口径](ohos-performance-comparison.md#40-程序化滚动的音频验收口径)

零命中模式只记录路由，不发音量键或改变输出设备。视频、OHAudio 和 JetStream 诊断子集继续要求播放或执行前验证全设备静音。FreeClip 2 两条可用路由的 MUSIC 均为 5，视频及 OHAudio 仍待全设备静音门通过后完成。

JetStream 自选 60/64 项另有逐臂诊断入口，本批只采用 SPEAKER 下的全设备静音核验。完整清单、命令、异常收尾与成绩文件集中在[子集操作说明](jetstream-audio-38.md#持机者执行一臂诊断)。

### 启动图标与重新打包

本轮最终双包从移植仓库提交 `3778770` 的干净检出构建，使用该提交已跟踪的 Ladybird 图标。主工作区中用户修改的 `CMakeLists.txt` 和新图标目录 `assets/harmonyos/launcher/` 保留在原处，未进入这次双包。若要发布新图标，先在自己的分支审阅并一并提交 CMake 中的图标映射和该目录的资源，再从包含这份提交的工作树运行下列命令，选择一个新的输出目录。

    bash scripts/build-browser-release-pair.sh "$PWD/build/release-with-launcher-icons"

重新打包后，两份签名 HAP 都会有新的 SHA-256。请按各版的 `package/package.sha256` 识别新包，覆盖安装后核对桌面图标与启动画面。
