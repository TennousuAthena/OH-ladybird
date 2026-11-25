# 鸿蒙能力矩阵

## release58 最终签名双包（2026-11-26）

本节只采用本轮实际安装的普通包 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` 和 GPU 包 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`。原件在 `build/verified-59-035018/`，逐项可核对签名、PID、窗口和操作结果。以下各项的最终包 HAD-W32 验收均待测。

| 测项 | 最终包的模拟器回执 |
| --- | --- |
| 公共另存与替换 | 普通、GPU 均完成首次保存、同名点击 Replace 和显式选择已有文件。每包三阶段回调同一 URI，三份不同的 24 字节载荷均与各自公共文件回读逐字节相同。[另存回执](emulator-public-save-54.md) |
| 系统亮屏锁 | 两包各在切标签与最小化两条流程看到本窗实际 SCREEN 锁。隐藏时释放，返回重申后恢复，关页或导航后释放。[四轮锁表](release58-wake-lock-62.md) |
| JIT | 两包从默认关闭经勾选与确认，重启后收到启用请求并报告 acl-denied。设置恢复入场状态，授权成功并执行 JIT 的正例仍待验。[JIT 原件](release58-final-emulator-regression-62.md) |
| 内存告警、文件和权限 | 两包最小化后均收到告警，回到同一文档、滚动位置 120 及匹配像素。下载重名、文件选择和取消均有回执，权限按 API 实际返回值逐项记录。[功能回执](release58-final-emulator-regression-62.md) |
| GPU 中文输入 | 实际切换输入框并提交“我、你好、我”，退格和再次提交后两框为“我我”和“你”。[原始输入事件](release58-final-emulator-regression-62.md) |
| 冷启动、密度和标题栏 | 两包分别在二合一和平板模拟器冷启并取得新 PID、焦点和首张截图，系统密度分别为 1.9 和 2，浏览器查询均返回 reason=ok。二合一完成最大化、最小化和同窗唤回，平板完成全屏到浮窗再还原。截图用于核对外观，首帧耗时仍待真机测量。[逐包窗口表与截图](release58-final-emulator-regression-62.md) |
| 响应式查找 | 两包在 592 vp 分行、608 vp 同行。每侧搜索 74063 后实点下一处、上一处，看到 1/3 → 2/3 → 1/3，再关闭并恢复输入法。[截图与操作记录](responsive-emulator-57.md) |

## 旧包与中间包的历史记录

2026-11-25，HAD-W32 无线真机。以下实测对应冻结基线 d8ecca134，输入法和窗口矩阵对应另加 0045 的普通候选包。证据目录为 build/accept-final-d8ecca134-device/。未取得回执的能力继续列为待验。

| 能力 | 已知路径或缺口 | 新版真机证据要求 |
| --- | --- | --- |
| PDF 查看 | 打包上游 PDF.js 6.5.438 及传输模块。 | 普通和 GPU 包均从本地 HTTP 打开单页 Hello PDF。点加号后两包文字实测宽度分别从 255 增至 296、从 229 增至 283 物理像素。见 normal-pages-screen 和 gpu-pages-screen。 |
| 整页光栅化与合成 | 普通配置可走 CPU 位图；实验包的 Skia GLES 走原生 EGL，NativeImage 共享失败会读回位图。WebGL 可用性与整页 GPU 路径须分别判断。 | 同页采集 GPU/CPU 表面数、读回次数与字节、合成提交、真实呈现帧；故障后验证画面及回退。 |
| 视频硬解 | 0046 将 FFmpeg 的 h264_ohcodec 与 hevc_ohcodec 接入 MediaServer 的网页视频解码路径，保留软解回退。普通和 GPU 构建入口均启用 OHCodec。 | ARM64 已编译。待用同一签名包静音实播，对比实际解码器、帧数、丢帧和 CPU，覆盖跳转、前后台与 AV1 回退。 |
| 音频输出 | 已接入 AudioServer 混音到 OHAudio 双声道 48 kHz 浮点播放流。ARM64 链接记录在 build/ohaudio-link2.log，目标库依赖 libohaudio.so。 | 在系统媒体音量为零或已静音时播放已知样本，核对音频服务流状态、写入回调、采样帧、暂停与恢复。 |
| 网页保持亮屏（LibWakeLock） | 旧普通及 GPU 包返回网页 sentinel，但四轮 12 次采样均无本窗口活动 SCREEN 锁。修订两包在 API 26 二合一模拟器各完成切标签后关页、最小化后导航；四轮锁表均为 0 → 1 → 0 → 1 → 0。[旧包调用链](wakelock-53-final-elf.md) · [新包四轮锁表](emulator-wake-55.md) | HAD-W32 修订双包四场景待测。 |
| JavaScript 即时编译 | 旧普通候选 3544f092 已验证解释器回退。修订双包在二合一模拟器完成设置与重启。两包默认关闭；确认风险并重启后，新 WebContent 均收到开启请求，回报 acl-denied、active=false，测试后设置已恢复。[二合一补采回执](release57-offline-functional.md#jit-与内存重试对照) | 修订双包 HAD-W32 待测；获授权后实际执行 JIT 仍缺正例。[签名条件](jit-signing.md) |
| 游戏手柄（LibGamepad） | 上游 SDLGamepadSource 经 SDL3 取输入。SDK 的 GameControllerKit 提供 OH_GameDevice_GetAllDeviceInfos、设备监视和 OH_GamePad 按钮与轴回调。当前没有物理手柄端到端证据。 | 交叉核对系统设备标识、连接事件、网页 navigator.getGamepads()、按键与双轴变化及拔出事件。虚拟摇杆样本单独标注。 |
| 输入法 | 0045 修复首次触摸网页输入框时的小艺输入法连接。 | 普通候选实测三次组合，以及删除、切焦和重入，最终两框为“我我”和“你好”。见 ime-0045/events.json，地址栏截图见 ime/。 |
| 剪贴板 | 网页通过 UI IPC 到 QClipboard，鸿蒙 Qt 插件的 qohosplatformclipboard.cpp 接入系统 Pasteboard。 | 主机离屏 Qt 已回读临时标记。HAD-W32 跨应用复制粘贴列为人工项。SDK 的 OH_Pasteboard_GetData 需读权限；SetData 可写回统一数据，但接口无法将来源身份、变更计数、跨设备来源与延迟数据提供者一并恢复。无人值守期间保留原剪贴板。人工复验可在专用测试账户中从网页复制唯一中英文标记，在系统文本框粘贴，再反向操作并核对正文。 |
| 文件选择与下载 | 旧双包公共目标均为空，旧普通包两次 rename 被拒（errno 13）。修订两包公共首存均回读 22 字节，私有暂存已清理。普通包确认 Replace 后再次获授同一非空 URI，保存失败，原 24 字节和 inode 保持；设备 errno 未取得。GPU 对同一非空 URI 缺证。两包点选旧文件后获授去扩展名的新路径时均成功另存，原文件保留。[公共文件与回调原件](emulator-public-save-54.md) | 修订双包 HAD-W32 首存与同名待测。 |
| 系统外观 | 鸿蒙 Qt 平台主题从 QAbility 的 `config.colorMode` 接收变更；浏览器通过 SystemAppearance 更新工具栏与跟随系统的网页视图。 | 平板模拟器 API 26 已验证浅→深→浅。同一 Qt 窗口的地址栏底色 RGB 从 (234,234,234) 变为 (62,62,64)，恢复原色；同一网页的 `matchMedia` 收到两次 change。系统显示与亮度页最终回读为原值 Light。[截图、回执和复跑方法](evidence/tablet-appearance/README.md)。HAD-W32、浏览器菜单及设置页仍待验。 |
| 密度、窗口 | 旧 HAD-W32 在密度与 Qt DPR 同为 1.9 时，六档自由窗口记录 1 Qt 逻辑像素对应 1 vp。修订双包内的密度和亮屏调用方改取平台句柄；主机已核普通 98、GPU 100 个 arm64 ELF 的 SHA-256，分别有 83、85 个 GNU Build ID，每包 4 个 Qt 运行库和 9 个插件与对应旧包一致。[签名包指令与 ELF 清单](release54-signed-elf-audit.md) | 修订双包 HAD-W32 的密度读数与布局待测。响应式模拟器结果待最终原件复核。 |
| 触控与键鼠 | 0039 识别触屏，保留 Qt 原生触控板路径。 | gpu-touch-multi/summary.json 十项为真，包括注入触摸帧、惯性、双指平移和捏合。物理触控板待验。 |
| 系统证书 | RequestServer/CURL 回调接 NetworkKit 系统验证。 | 本地可控链及可信 HTTPS 对照，自签、过期、域名不符均记录具体失败原因。 |
| 系统代理 | 0048 将鸿蒙默认代理、排除项和变更通知接入 RequestServer。2in1 模拟器验证应用代理热清除，浏览器 PID 3508 与两个 RequestServer PID 均保持。 | 源站分别回传代理请求 2481052833927034 和直连请求 4147465995634550。HAD-W32 系统 Wi-Fi 代理与最终双包仍待验证。[模拟器原始回执](evidence/proxy-0048/hot-fixed/summary.json) · [真机测量方法](system-proxy-0048-measurement.md) |
| 字体 | 系统字体代理负责枚举，上游合成器复用字体字节与 TTC 索引。 | 常规、粗体和中英混排截图，字族回退、实际加载文件和错误记录。 |
| 前后台与内存告警 | 0051 经 Qt 分派内存告警。修订双包二合一模拟器补采：两包最小化后均收到 level 0 并派发缓存清理，同一文档经历 visible → hidden → visible；唤回时 PID、窗口、滚动位置 120 和像素标记保持。首轮 Home 仍缺 hidden 事件。[二合一补采回执](release57-offline-functional.md#jit-与内存重试对照) | 修订双包 HAD-W32 待测；模拟器单轮 PSS 仅为观察值。 |
| 定位、相机、麦克风 | 上游 PermissionManager 管理站点权限；鸿蒙授权及拒绝映射待验，WebRTC 暂缓。 | 用户拒绝、系统拒绝、接口缺失分别记录 JS 结果及系统权限状态；不授予测试不需要的权限。 |

工作量先按可独立验收的范围估计：视频与音频各含进程接入、设备资源创建销毁、失败回退和播放测试，视频约 5–10 个工程日，音频约 3–6 个工程日；代理及权限桥接每类约 2–4 个工程日。估计尚未计入目标机系统服务权限或解码 surface 互操作导致的额外适配。
