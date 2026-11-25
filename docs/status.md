# 实施状态

2026-11-25，最终普通包 `8efa6cab`、GPU 包 `2b89d444` 在 HAD-W32 各 10/10 次冷启动进入欢迎页。19:48 核对时，最近一次成功安装的是 GPU 包，安装输入哈希与设备更新时间见 `build/acceptance-24-holder/resume27/identity.json`。[四项验收及包哈希](delivery-d8ecca134.md)

最终普通版与系统浏览器已完成 Go、Lua、Python 各五对暖进程导航。按此页序，普通版 load 结束的配对中位数分别早 223.5、282.4、279.3 ms，DOMContentLoaded 结束分别晚 84.0、31.3、32.0 ms。系统进程组多含原有六窗，PSS 不可直接比较。#33 镜像诊断真机补采 0 轮，主机 Chromium 回放仅验证探针，两端首次可见内容的先后仍未知。优化前后对照及其余性能项目仍待补齐。[三页逐项结果与诊断边界](ohos-performance-comparison.md#30-最终包三镜像实测2026-11-25)

2026-11-25 16:46，最终普通版与 GPU 版在同一新目录开始准备 Qt 工具包。首次运行停在源码提取，16:47 已在 `build/final-release-24.GJOwYW/` 重新启动并进入主机 Qt 编译。两版均以 Release 启动器和入口、ThinLTO 引擎为目标。候选包的真机测量已停止。上一轮在安装与输入之前因系统日志长时间没有新行而中止，有效样本为零。16:45 设备回读显示自动亮度已开启、焦点回到桌面窗口 7。最终双包签名哈希及真机成绩待产出。[首轮设备证据](evidence/had-w32-22-guard-clock.md)

更新于 2026-11-25。本轮以 d8ecca134 为冻结基线。普通和 GPU 候选在 HAD-W32 各完成十次冷启动，两包均验证中文输入法、单指与双指手势、PDF 和 HTTPS。0047 普通候选五对滚动呈现帧率中位数为 43.87 FPS，系统浏览器为 113.20 FPS。0047 在 JetStream 2.2 首轮显示标签崩溃，尚无该包的有效分数。最终优化选择和包含全部改动的双包验收仍在进行。详见[分包真机回执](device-batch-regression.md)、[性能对照](ohos-performance-comparison.md)与[移动设备适配](mobile-adaptation-0045.md)。

HAD-W32 上普通包 3544f092 已验证默认关闭、请求开启后因缺少自带引擎 ACL 回退、网页继续执行和两份设置恢复。手动确认框在旧包 9c1009cd 上验证。0056 分配器已集成，持有 ACL 的签名仍待真机验证。用户取消 Mac JIT 性能对照。[真机记录](javascript-jit-settings.md) · [授权签名](jit-signing.md)

下面保留 2026-11-17 及更早的阶段记录。原始[开发计划](plan.md)与[性能待优化清单](performance-optimization-backlog.md)供历史对照。

本夜主机阶段修正绘图进程退出轮询的锁等待、连接释放顺序及短等待截止时间，主机回归与 OHOS 局部构建通过。PC 续接已按 Horizon → 七星顺序取得并归还 USB HAD-W32（2in1/API26）；保活覆盖已回读和恢复。现有安装 5 次普通启动均在 5 秒采样见欢迎页，`16000050` 未复现、根因未修复；首屏精确可操作时间未知。长页／英文／双标签／尺寸操作取得有限记录，中文 IME 失焦重入及真实网站旧画面滞留未通过。新增采集器未知设置不误报通过的修正，3 项回归通过。完整冻结 HAP／core 缓存缺失，安装包哈希及源码修订未知，先前运行代码修正尚未部署；没有新 HAP、同包前后性能对照或整体流畅度结论。详见 [PC 实测与收尾报告](unattended/2026-11-17-status.md) 及 [主机实施记录](daily-use-progress-2026-11-17.md)。下列 10 月结果保留为历史记录，不能把本次旧安装称为 v10；当前用户保存的局部刷新／WebGL 为开启，其余性能项关闭，本轮没有更改。

| 阶段／门槛 | 当前状态 | 证据 |
|---|---|---|
| 2026-11-17 代码审阅修复与真机验证 | 证书链绑定、合成器超时恢复、0014 缓存、诊断开关、字体规则统一已在主机完成并有测试；**已构建签名包并在 HAD-W32 真机验证**：安装、设置保留、冷启动 5/5、HTTPS 正向与坏证书拒绝、WebGL 2 绘制通过；中文输入法、合成器 IPC 恢复未覆盖，三种坏证书的拒绝原因无法确证 | [真机测试](e2e-device-test-2026-11-17.md)、[修复记录](review-fixes-2026-11-17.md)、[安全模型](security-model.md) |
| 2026-11-17 触控与手势支持 | 手势识别器（轻点／长按／拖动／惯性／捏合／双指拖动）主机测试 216 项通过；补丁 0039（2 文件 +226/−0）接入 `WebContentView`；签名包已构建；**真机未验证**（设备被其他项目占用，没有操作）；捏合无法用 `uitest` 注入 | [触控与手势](touch-gestures.md) |
| 2026-11-17 debug.kiwi.moe 真机测试 | 页面各模块渲染、信息弹窗、深浅色、重新加载、切标签均正常；冷启动加载 7/10 成功，3 次失败（"unexpected network error"），同时段 `example.com`、百度各 5/5，失败原因未查清；服务进程 stderr 无收集通道 | [测试记录](kiwi-site-test-2026-11-17.md) |
| 2026-11-17 日常流畅度推进 | 适配层退出检查修正及局部构建通过；旧安装 5/5 次见欢迎页，取得日常交互证据；新增采集器 3 项回归通过；中文重入／网站滞留、16000050 根因、匹配完整包及严格对照待补，PC 已释放 | [PC 报告](unattended/2026-11-17-status.md)、[主机记录](daily-use-progress-2026-11-17.md) |
| 阶段 0／Gate A | **条件 GO**：Qt 6.12／API 26 真机签名、安装、卸载重装和持续绘制通过；用户确认显示、IME、窗口、键鼠／触摸正常 | [阶段 0 记录](stage0-validation.md) |
| 阶段 0 回归 | 设备重启、显示器／DPI 与完整操作矩阵待补充 | 同上 |
| 阶段 1 工具链 | OHOS CMake、独立平台识别、Rust OHOS target；C++／Rust FFI 真机 PASS | [阶段 1 记录](stage1-validation.md) |
| 阶段 1 AK | 完整 AK 与四项固定依赖编译；签名 HAP 的中文、JSON、随机数、线程 ID／栈范围真机 PASS | 同上 |
| 阶段 1 Core | ICU 78.3、完整 Unicode／TextCodec／Core 及两个上游 Rust crates 编译；共享内存、编码、事件循环与文件 IO 真机 PASS | [核心库记录](stage1-core-validation.md) |
| 阶段 1 IPC | 完整 IPC／URL／Regex／Threading 及另外两个 Rust crates 编译；协议、FD、共享 buffer、回复与关闭真机 PASS | 同上 |
| 阶段 1 JS／GC／Crypto | 完整库及 JS Rust crate 编译；ARM64 解释器、中文 Intl、BigInt、Promise、GC 与 VM 销毁真机 PASS | [JS 记录](stage1-js-validation.md) |
| 阶段 1 Gfx／Compress／Skia CPU | 完整 Gfx／Compress 与 Rust crate 编译；像素、透明混合、PNG、中文字体和持续 bitmap 绘制真机 PASS | [Gfx 记录](stage1-gfx-validation.md) |
| 阶段 1 图片解码 | 完整 LibImageDecoders 与 Rust JPEG XL 编译；PNG／BMP／JPEG／WebP／GIF／APNG／AVIF／JPEG XL 真机基础测试 PASS | [图片解码记录](stage1-image-validation.md) |
| 阶段 3／4 NCP 基线 | 独立 OHOS manager；真实子进程独立 UID、文件／网络边界、双向共享 bitmap、正常退出／终止／崩溃／重启及父退出清理 PASS | [子进程记录](stage3-child-validation.md) |
| 阶段 1 Web 基础依赖 | 完整 Database／XML／HTTP／TLS／Requests／Wasm／Media 与服务客户端编译；SQLite／XML／HSTS／Wasm／PCM、真实证书校验 HTTPS 与负例真机 PASS | [Web 基础记录](stage1-web-foundation-validation.md) |
| 阶段 1 完整 Web 引擎 | 完整 LibWeb／LibWebCommon／LibCompositing 编译链接；真实 HTML／CSS／JS DOM／flex／Rust display list／CPU 页面像素和中文字体真机 PASS；77 库的签名 HAP、27 项检查与 PNG 已保存 | [Web 引擎记录](stage1-web-engine-validation.md) |
| 阶段 2／3 浏览器与正式服务 | 原版 Qt 前端、完整 LibWebView 等基础库及六个正式 NCP 服务编译链接；真实 ImageDecoder 的独立 UID、PNG IPC、错误拒绝、EOF／终止／重启与退出监控 PASS；91 库 HAP 两次各 30 项检查通过 | [浏览器与服务记录](stage2-browser-services-validation.md) |
| 阶段 2 安装资源 | 46 个上游文件以 resfile 打包；UI 与三个独立 UID 的正式 ImageDecoder 全量读取、SHA-256、只读访问、原版 resource URI／签名目录索引及密封 memfd 范围映射 PASS；92 库 HAP 两次各 36 项检查通过 | [资源记录](stage2-resources-validation.md) |
| 阶段 2 原版浏览器启动 | 原版 BrowserWindow 和欢迎页在真机实际绘制；RequestServer／ImageDecoder／Compositor／三个 WebContent 按 UID 策略启动，冷启动与持续观察各 11 项检查 PASS；后续页面、输入及 HTTPS 结果分别记录 | [浏览器与服务记录](stage2-browser-services-validation.md) |
| 阶段 2 原版页面与输入事件 | 真正地址栏导航、网页 DOM／flex／JS／PNG、系统字体 broker 与中文 fallback、分阶段英文按键／中文 IME 事件通过；94 库 HAP 两次各 13 项 PASS；系统输入法人工验收及快速混合顺序待核对 | 同上 |
| 阶段 2 正式 HTTPS | RequestServer 通过真实 NetworkKit 平台证书验证接口加载 `debug.kiwi.moe`，94 库 HAP 的窗口／服务／事件循环 12 项 PASS；平台信任负例及完整网络验收待完成 | 同上 |
| 阶段 2 关于页修复 | 修复可执行路径 ENOTSUP 导致的致命断言；普通浏览器包的实际菜单打开、关闭后重开及冷启动三次各 12 项 PASS；94 库／46 资源／签名与原件段比对通过 | 同上 |
| 阶段 5 实验性 WebGL 1 | 默认关闭，用户确认后重启生效；真实 ANGLE／Maleoon 916 GPU 上 16 项功能与三分钟持续绘制全部 PASS，收集器 17 项 PASS；修复 Canvas2D 贴图的跨模块 RTTI 崩溃；取消、确认、关闭及隔离恢复通过；修复后的普通包欢迎页 13 项 PASS，96 库／46 资源／签名及原件段比对通过；完整一致性与上下文丢失恢复待完成 | [WebGL 记录](stage5-webgl-validation.md) |
| 阶段 5 实验性 WebGL 2 | 默认关闭，确认记录版本 2、重启生效；真正 GLES 3 上下文和 28 项网页功能检查全部 PASS，三分钟 7,634 次变色像素检查／76 次缩放；开启收集器 17 项、取消／确认 16 项、普通包恢复关闭 13 项 PASS；96 库／46 资源／签名／原件段比对通过；完整一致性及上游 FIXME 接口待补充 | [WebGL 记录](stage5-webgl-validation.md) |
| 性能优化第一阶段 | 周期截图改为按需；固定页面主线程最大延迟约 143／151 ms → 4.5／3.1 ms；WebGL 2 读回阶段加权平均 8.83 ms → 1.79 ms，8 轮性能采集全部通过；优化后 WebGL 1／2 功能与三分钟绘制补测通过，普通包已恢复且保留用户开启设置；系统 H.264／HEVC 硬件解码器创建／销毁成功；整页 GPU 与视频解码集成未完成 | [性能与媒体记录](performance-and-media-progress.md) |
| 独立性能开关与局部刷新 | 局部刷新／WebGL 搬运分别默认关闭、重启生效；菜单、冷启动、异常设置与恢复通过；小区域 Qt 绘制加权平均 811.8 → 53.0 µs，同包 WebGL 2 读回 9.395 → 1.660 ms；18 轮分组采集、窗口／输入及实际缓冲检查通过；普通 v5 包已恢复，保留 WebGL 开启记录；物理 DPI、整页 GPU、共享显示、硬解／声音和脚本／内存仍待推进 | [后续优化记录](performance-optimization-progress.md) |
| 实验性普通网页 GPU | 独立默认关闭开关与确认，Skia GLES／ANGLE 原生 EGL 适配；v1 的固定页面／窗口通过；最终 v11 的七轮受控故障与 CPU／GPU 各三分钟、菜单、冷启动和普通启动恢复通过；仍读回位图，物理 GPU 重置、完整网站和更长压力检查待推进 | [后续优化记录](performance-optimization-progress.md) |
| 窗口提交优化与同帧计时 | 新增“减少窗口提交等待”独立默认关闭开关，主要修改 Qt 鸿蒙窗口后端；v2 同包 CPU／GPU 对照、滚动／WebGL 组合、提交失败回退、窗口输入、四个控件与冷启动恢复通过；普通 PID `23297` 已恢复全部优化关闭并保留原 WebGL；完整输入／物理显示时间线仍待补齐 | [后续优化记录](performance-optimization-progress.md) |
| 跨进程图像共享探针 | v4 同应用 UID 的 NativeBuffer 映射和 NativeImage 外部纹理两轮共 24 帧通过；独立 UID 窗口传递成功、图形环境初始化失败；生命周期、设置保留与普通启动共 102 项检查通过；浏览器 ANGLE／Skia 与 Qt 窗口接入仍待实施，图像共享开关不可开启；没有新增上游补丁 | [图像共享探针记录](performance-optimization-progress.md#跨进程图像共享探针) |
| 实际 Compositor 系统 IPC | v1 原／新启动 CPU 与 GPU 固定页面、受控创建失败与上下文失效、三分钟运行、探针及普通恢复共 315 项通过；静态窗口缓冲另 26 项核对；没有新增上游补丁；图像句柄与共享显示仍待接入 | [实际进程通道记录](performance-optimization-progress.md#实际绘图进程的系统-ipc-通道) |
| 实际浏览器共享显示 | v5 独立默认关闭用户开关与基础回退已验证；v10 可见／整页截图菜单、十轮窗口／标签释放及固定性能对照通过；一次原 CPU 普通启动的子进程内部错误仍待定位 | [截图与资源释放记录](performance-optimization-progress.md#共享显示的截图与资源释放v10) |
| Gate B | **PENDING 集成核对**：核心库 ABI 与固定页面已通过；Core 的进程等平台路径、浏览器资源／CA 与完整集成待完成 | 核心库、JS、Gfx、图片解码、Web 基础与 Web 引擎记录 |
| 阶段 2–6／Gate C、D | **PENDING**：正式浏览器导航／输入、其余 helper 运行、平台能力及安全稳定性验收尚未完成 | 原计划、子进程记录 |

原版 Qt 浏览器已在真机显示欢迎页、固定测试网页和实际 HTTPS 网络诊断页面；地址栏导航、中文默认／fallback 字体和分阶段输入事件通过。系统键盘／IME、滚轮／触摸、标签切换和窗口操作的人工结果仍待补充。“关于”页的 ENOTSUP 致命断言已修复，菜单打开、关闭后重开和冷启动通过。带实验性开关的普通包默认关闭基线与欢迎页 13 项检查通过；后续按用户要求打开 zhuoyuan.li，并通过实际确认开启 WebGL 2，首页 3D 工作台显示，12 项启动／窗口／服务检查通过，当前保留开启状态。
10 月 6 日性能优化后的普通包已恢复，正常启动不再周期截图。当天补查 zhuoyuan.li 的实际窗口停留在加载提示，本轮未重新验收该站完整 3D 场景；历史渲染记录不作为新包的页面验收结果。
此前 v5 安装并恢复普通启动的是 `browser-gpu-image-sharing-v5-signed.hap`（SHA256 `c8f82c8a61ba28303548d70a59a7203a9110f704ac20a6d47619113cb1e389f6`）。普通 PID `1361` 的 28 项通过：全部优化保存／启动值关闭，原软件窗口与 VSync 生效，原性能文件缺失状态及 WebGL 确认字节精确恢复，无周期截图、GPU 初始化、共享／IPC 诊断或故障注入。菜单开放五项独立默认关闭开关，图像共享需要已确认的普通网页 GPU 绘制，保存后重启生效。v5 的基础开关、固定画面对照、窗口、受控回退和三分钟 Canvas／WebGL 2 组合共 645 项运行、13 项静态 Canvas、8 项窗口颜色与 24 项 GPU 初始化／精确恢复检查通过。一次共享采集启动后三秒未取得 PID，原因未定位；启动稳定性、真实 GPU 重置、长期压力及广泛场景仍待检查。相对 v4 没有新增 Ladybird 补丁；Qt 仅新增一个鸿蒙窗口文件 +83／−10 行的回退保护。见 [v5 验收](../build/stage1/browser-gpu-image-sharing-v5-acceptance.json) 和 [用户开关记录](performance-optimization-progress.md#图像共享的用户开关与回退v5)。前述 v4／系统 IPC／探针为历史阶段记录，全面性能目标仍未完成。
2026-10-06 最后记录安装为 `browser-gpu-image-sharing-v10-signed.hap`（SHA256 `1d4c983eb3f55b0398297a30c49ad24f4212475c2d90c47690ec53d7000471ae`）。新增 OHOS 可见截图接口仅涉及 Ladybird 四个文件 +18／−1 行；清理修正与诊断均在自有适配层。三种显示模式的真实截图菜单和十轮窗口／双标签／尺寸变化／关闭检查、同包性能对照与 508,288 静态 Canvas 像素比对通过。最终普通 PID `42891` 的 29 项通过：全部优化关闭、原 Qt 软件窗口及 VSync、原性能文件缺失状态与 WebGL 确认字节保持。共 435 项运行／内部检查和 13 项静态 Canvas 检查通过；前一次普通启动 PID `42826` 的子进程初始化错误 `16000050` 保留为失败，启动稳定性尚未验收，最新包的回退／WebGL 组合、物理 DPI、长期压力及完整性能目标仍待推进。见 [v10 切片汇总](../build/stage1/browser-gpu-image-sharing-v10-acceptance.json) 与 [截图、资源释放记录](performance-optimization-progress.md#共享显示的截图与资源释放v10)。

实验性 WebGL 1 的 16 项功能与 WebGL 2 的 28 项功能及各自三分钟持续绘制已通过；Canvas2D 贴图崩溃已修复。WebRTC 按用户要求暂不实施。开启后仅 Compositor 使用应用 UID，详见 WebGL 记录。平台信任负例、输入和稳定性验证仍待完成。
当前设备的全局 child 参数获取接口返回 nullptr；真实入口参数和 FD 有效，已记录该限制。
ISOLATED 进程的 socket 元数据查询返回 EACCES；实际 UNIX IPC 可用，已接入 NCP 启动令牌确认，未把 peer credentials 查询标为成功。
当前 SDK Clang 15 无法解析 AK 所需的部分 C++23 语法；Clang 21 前端搭配 OHOS SDK 运行库已通过本次切片。

工程入口与重复构建命令见 [README](../README.md)。签名口令和个人配置仅保存在忽略的本地目录。
