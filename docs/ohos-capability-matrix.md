# 鸿蒙能力矩阵

2026-11-25，HAD-W32 无线真机。以下实测对应冻结基线 d8ecca134，输入法和窗口矩阵对应另加 0045 的普通候选包。证据目录为 build/accept-final-d8ecca134-device/。未取得回执的能力继续列为待验。

| 能力 | 已知路径或缺口 | 新版真机证据要求 |
| --- | --- | --- |
| PDF 查看 | 打包上游 PDF.js 6.5.438 及传输模块。 | 普通和 GPU 包均从本地 HTTP 打开单页 Hello PDF。点加号后两包文字实测宽度分别从 255 增至 296、从 229 增至 283 物理像素。见 normal-pages-screen 和 gpu-pages-screen。 |
| 整页光栅化与合成 | 普通配置可走 CPU 位图；实验包的 Skia GLES 走原生 EGL，NativeImage 共享失败会读回位图。WebGL 可用性与整页 GPU 路径须分别判断。 | 同页采集 GPU/CPU 表面数、读回次数与字节、合成提交、真实呈现帧；故障后验证画面及回退。 |
| 视频硬解 | 0046 将 FFmpeg 的 h264_ohcodec 与 hevc_ohcodec 接入 MediaServer 的网页视频解码路径，保留软解回退。普通和 GPU 构建入口均启用 OHCodec。 | ARM64 已编译。待用同一签名包静音实播，对比实际解码器、帧数、丢帧和 CPU，覆盖跳转、前后台与 AV1 回退。 |
| 音频输出 | 已接入 AudioServer 混音到 OHAudio 双声道 48 kHz 浮点播放流。ARM64 链接记录在 build/ohaudio-link2.log，目标库依赖 libohaudio.so。 | 在系统媒体音量为零或已静音时播放已知样本，核对音频服务流状态、写入回调、采样帧、暂停与恢复。 |
| 网页保持亮屏（LibWakeLock） | 普通包 `8efa6cab` 和 GPU 包 `2b89d444` 的系统亮屏功能失效。两包返回网页 sentinel，但自带 Qt 的窗口接口查询恒返回空，申请无法到达系统接口。模拟器仅验证了隐藏时的网页释放事件和返回后重申请。 | 修订包须验证本窗口 SCREEN 锁从申请、隐藏、重申请到最后释放的变化，并恢复窗口原状态。[签名包指令级证据](wakelock-53-final-elf.md) · [网页事件](emulator-functional-51.md) |
| JavaScript 即时编译 | 0052 提供用户开关，0056 提供授权代码分配路径。普通包 3544f092 已验证默认关闭和请求开启后的解释器回退。 | 授权签名正例、最终双包复验仍待验证。[设备证据](javascript-jit-settings.md) · [签名](jit-signing.md) |
| 游戏手柄（LibGamepad） | 上游 SDLGamepadSource 经 SDL3 取输入。SDK 的 GameControllerKit 提供 OH_GameDevice_GetAllDeviceInfos、设备监视和 OH_GamePad 按钮与轴回调。当前没有物理手柄端到端证据。 | 交叉核对系统设备标识、连接事件、网页 navigator.getGamepads()、按键与双轴变化及拔出事件。虚拟摇杆样本单独标注。 |
| 输入法 | 0045 修复首次触摸网页输入框时的小艺输入法连接。 | 普通候选实测三次组合，以及删除、切焦和重入，最终两框为“我我”和“你好”。见 ime-0045/events.json，地址栏截图见 ime/。 |
| 剪贴板 | 网页通过 UI IPC 到 QClipboard，鸿蒙 Qt 插件的 qohosplatformclipboard.cpp 接入系统 Pasteboard。 | 主机离屏 Qt 已回读临时标记。HAD-W32 跨应用复制粘贴列为人工项。SDK 的 OH_Pasteboard_GetData 需读权限；SetData 可写回统一数据，但接口无法将来源身份、变更计数、跨设备来源与延迟数据提供者一并恢复。无人值守期间保留原剪贴板。人工复验可在专用测试账户中从网页复制唯一中英文标记，在系统文本框粘贴，再反向操作并核对正文。 |
| 文件选择与下载 | 0049 通过 DocumentViewPicker 选择文件或另存链接，自动下载进入应用私有 Downloads。取消选择返回空列表。 | 最终双包各测一次取消、一次确认和两次同名下载，核对网页收到的字节与磁盘摘要。[实现与复测入口](platform-io-0049.md) |
| 系统外观 | 鸿蒙 Qt 平台主题从 QAbility 的 `config.colorMode` 接收变更；浏览器通过 SystemAppearance 更新工具栏与跟随系统的网页视图。 | 平板模拟器 API 26 已验证浅→深→浅。同一 Qt 窗口的地址栏底色 RGB 从 (234,234,234) 变为 (62,62,64)，恢复原色；同一网页的 `matchMedia` 收到两次 change。系统显示与亮度页最终回读为原值 Light。[截图、回执和复跑方法](evidence/tablet-appearance/README.md)。HAD-W32、浏览器菜单及设置页仍待验。 |
| 密度、窗口 | HAD-W32 上系统密度与 Qt DPR 均为 1.9，自由窗口六档实测 1 Qt 逻辑像素对应 1 vp。 | resize-matrix/ 含 360×780 至 1500×950 及横窗 780×360，同一进程内实时切换。分屏、设备旋转和其他设备形态待验。 |
| 触控与键鼠 | 0039 识别触屏，保留 Qt 原生触控板路径。 | gpu-touch-multi/summary.json 十项为真，包括注入触摸帧、惯性、双指平移和捏合。物理触控板待验。 |
| 系统证书 | RequestServer/CURL 回调接 NetworkKit 系统验证。 | 本地可控链及可信 HTTPS 对照，自签、过期、域名不符均记录具体失败原因。 |
| 系统代理 | 0048 将鸿蒙默认代理、排除项和变更通知接入 RequestServer。2in1 模拟器验证应用代理热清除，浏览器 PID 3508 与两个 RequestServer PID 均保持。 | 源站分别回传代理请求 2481052833927034 和直连请求 4147465995634550。HAD-W32 系统 Wi-Fi 代理与最终双包仍待验证。[模拟器原始回执](evidence/proxy-0048/hot-fixed/summary.json) · [真机测量方法](system-proxy-0048-measurement.md) |
| 字体 | 系统字体代理负责枚举，上游合成器复用字体字节与 TTC 索引。 | 常规、粗体和中英混排截图，字族回退、实际加载文件和错误记录。 |
| 前后台与内存告警 | 独立候选 0051 通过 Qt 订阅应用上下文的 onMemoryLevel，在 GUI 线程清理 QPixmapCache，并经现有视图 IPC 清理 WebContent 和 worker 的 HTTP 内存缓存及 WebContent 保留的样式数据。前后台内存告警均触发，同批排队通知合并，单独的 UI_HIDDEN 跳过。普通 ARM64 前端已定向重编、重链接。 | 待在含 0051 的独立候选包记录告警级别、分派日志、相同 PID 集合的告警前后 PSS、同页恢复和重绘。现有 43 补丁对照与滚动 PSS 基线无此变更。 |
| 定位、相机、麦克风 | 上游 PermissionManager 管理站点权限；鸿蒙授权及拒绝映射待验，WebRTC 暂缓。 | 用户拒绝、系统拒绝、接口缺失分别记录 JS 结果及系统权限状态；不授予测试不需要的权限。 |

工作量先按可独立验收的范围估计：视频与音频各含进程接入、设备资源创建销毁、失败回退和播放测试，视频约 5–10 个工程日，音频约 3–6 个工程日；代理及权限桥接每类约 2–4 个工程日。估计尚未计入目标机系统服务权限或解码 surface 互操作导致的额外适配。
