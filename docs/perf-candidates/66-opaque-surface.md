# #66 顶层窗口透明度与 Qt 软件表面候选

**结论：普通包已有一次实测进入顶层不透明绘制分支，页面 raster blit 也已直接调用 memcpy。** 重新设置窗口的 opaque 属性或把 drawImage 改写成手工逐行复制，均缺少新的优化目标。值得单独评估的是 Qt 软件 backing store 在绘制前的透明清理。该清理有独立调用栈；能否安全缩小清理范围，取决于本次提交前哪些目标像素（包括 alpha）必定被覆盖。现有证据支持保留正式包实现，尚不足以给整个 OHOS 顶窗改用无 alpha 表面。

## 属性、像素格式与系统合成

下表基于 release58 实际编译的 Ladybird 和 Qt kit。Ladybird 源根为 `build/release58.WJ3dbzYU/checkout/.local/src/ladybird-release.0dnkH6`，Qt 路径相对于 `build/final-release-24.GJOwYW/qt-kit/.local/src/qtbase/src`。两包使用同一 qohos 插件，SHA-256 为 `f060d924333498d1b520fdc0972eb1cf54f832f80893fa9b2ef0eb57b07a7e74`。[源码、kit 与包内 ELF 对应关系](../release58-qt-paint-source-65.md)

| 层次 | 实际实现与证据边界 |
|---|---|
| 主窗口 QWidget | Ladybird 的 UI/Qt/BrowserWindow.cpp:362–368 在非 macOS 上设置无框标志，仅在平台名以 wayland 开头时显式设置 WA_TranslucentBackground，随后按该属性的反值设置 WA_OpaquePaintEvent。第 237 行设置透明的是退出全屏按钮。菜单和弹窗有独立的透明需求，例如 ChromeStyle.cpp:2049、Popover.cpp:57。普通包 FP 的十个填充样本返回 BrowserWindow::paintEvent+0x118，对应第 2129 行，证明这些调用当时通过了圆角分支的 opaque 属性判断。未见逐帧读取 translucent 属性、系统背景色或所有窗口状态的回执。 |
| QWindow 格式请求与系统背景 | Qt widgets/kernel/qwidget.cpp:1274–1280、2191–2220、11560–11564 在相应条件下为透明顶窗请求 8 位 alpha，开启 translucent 也会设置 WA_NoSystemBackground；更新时仅在底层窗口尚未创建时调用 setFormat，非透明时的 -1 表示没有指定大小。qohos 的 render/qohosview.cpp:545–548、817–830 单独依据 requestedFormat().hasAlpha() 选择透明系统背景或窗口/主题背景色。浮窗 mask 还经 qohosfloatingwindow.cpp:254、render/qohoswindowproxy.cpp:923 传递。这些属性、请求和 mask 无法直接给出每个提交像素的 alpha。 |
| 页面图像 | Ladybird 的 Libraries/LibGfx/SharedImageBuffer.cpp:34–35 定义 BGRA8888、预乘 alpha；UI/Qt/WebContentView.cpp:1274–1321 将 CPU 位图按源 pitch 包装为 QImage::Format_RGB32 并绘制，缺图或尺寸不足时用页面背景色补相应区域。RGB32 的 Qt 数据约定是 0xffRRGGBB；包装现有内存不会遍历并强制写入 0xff。源图约定、页面内容透明度和最终顶窗缓冲是三个独立问题。 |
| 软件 backing store 与原生表面 | qohos 的 render/qohossurface.h:30 固定请求 BGRA8888，render/qohossurface.cpp:50、117–138 将它映射为 QImage::Format_ARGB32_Premultiplied。qohosplatformbackingstore.cpp:265–268 为 Qt 的 CPU 工作图采用该映射。gui/painting/qrasterbackingstore.cpp:63–80 在尺寸或 DPR 改变时重建，有 alpha 的新图先整体清透明，随后每轮对传入 region 用 CompositionMode_Source 清透明。原生端按实际 handle 格式和 stride 包装、等待 fence、绘制并提交（render/qohossurface.cpp:232–277）。因此仅清除 QWidget 的 translucent 属性并不会改变这个软件图格式。插件给 OpenGL context 配 8 位 alpha（qohosplatformintegration.cpp:294–302）是另一条路径。 |

## 运行时已证实的工作

普通包独立 DWARF 轮的 QtMainThread 有 97 个窗内样本。25 个 memcpy 叶中，**15 个**来自 libQt6Gui.so+0x429e7c 的 blitImage 对 memcpy@plt 的直接调用，**10 个**来自 libqohos.so+0x2689b8 的软件提交回调。源码 gui/painting/qpaintengine_raster.cpp:935–1007、2407–2415、3701–3725 对合成模式、格式、opacity、像素对齐和 clip 作判断；满足条件的 blit 已逐行复制。这个结论适用于采到的普通包路径，缩放、复杂裁剪和带 alpha 混合仍可走其他分支。

28 个 qt_memfill32 叶中，11 个回到 QRasterBackingStore::beginPaint，9 个回到 BrowserWindow 的矩形填充，8 个经抗锯齿圆角。独立 FP 轮对应为 10、10、3。两轮不合并分母。栈能证明清理路径发生，无法读出窗口所有像素的 alpha、清理字节数、去除后可节省的帧时间或 GPU 包上的相同比例。[FP、DWARF 和指令地址](../release58-qt-stacks-65.md)

#65 的十对 A/B 在稳定滚动终点的正文和全部八个外围区域逐像素一致。它验证的是先填外围、后画圆角的 Ladybird 候选；合成后的 PNG 无法分离应用缓冲 alpha、系统装饰和桌面背景，也没有观测到 B 每臂的快速分支。首次显示、暴露、大小变化及缓冲轮转时的原始 alpha 仍无逐帧对照。[外围像素、失效样本与补采](65-window-edge-results.md)

## 候选边界与风险

优先评估**保留原生 BGRA 格式，仅对单个普通 CPU 窗口、可证覆盖的内部区域省略重复清理**。判断点须掌握这次 Qt 重绘的实际 region、clip 和后续写入合约。仅观察到 opaque 属性、已有前帧，或预计子视图稍后 paint，都不足以省清。QtGui 通用层只收到 region 时没有这些证明；全局更改 QRasterBackingStore::beginPaint 会同时影响菜单、弹窗及其他窗口。

若试验 RGB32 工作图而继续向 BGRA 原生缓冲 memcpy，必须先证明每个被提交像素的高字节有效且为 0xff；包括首次分配、局部绘制后仍被保留的旧像素和跨 handle 补拷。工作图标为 RGB32 不会自动修复源高字节。若改原生格式，还需单独验证插件格式映射、系统合成、共享图像和窗口重建。当前两种改法均缺乏这些前提。

保留原路径的情况包括圆角 mask 与抗锯齿边缘、透明菜单/阴影/overlay、无图或旧尺寸 backup、分数 DPR、缩放、遮挡后仅 flush、部分损伤、共享图像等待或恢复，以及新 handle 或历史未知时的全可见区复制。若以后验证，应先按同一帧比较 CPU 工作图和提交缓冲的 RGBA，再核对不同底色下的合成角、暴露及队列轮转，最后对照同窗呈现栅栏。这样才能区分填充减少、像素漏写和系统装饰的影响。

## 构建工时依据

下一版若验证无 alpha 表面，需成对保存窗口最大化、还原到圆角自由窗和全屏返回三种切换前后的原生缓冲及系统截屏；在深、浅桌面上分别叠加带阴影的透明菜单。按原生 stride 读取边角 RGBA，再核对截屏中的圆角、阴影和半透明叠层，覆盖首次显示、局部更新与遮挡恢复。三种切换及截屏均在后续候选进入产品前复核。

以下是同一主机已有记录的**机器墙钟时间**，不含开发、像素验证、模拟器 A/B 或排队。本项没有启动构建。

| 构建范围 | 已有记录 | #66 排期估计 |
|---|---|---|
| 仅应用绘制与重签普通包 | #65 的 build/paint65-candidate/build.log 从 05:39:07 建立至 05:39:50 最后写入，约 43 秒；其中 Hvigor 自报 5.357 秒。该轮只替换 libLadybird.so。 | 已有可复用对象、工程与签名材料时为分钟级；应用层变更无法单独改变 qohos 的工作图格式。 |
| Qt 插件或 QtGui 的小范围增量 | qt-kit/.local/build/qt-ohos/.ninja_log 中，原 qohosplatformbackingstore.cpp 对象耗时 3.230 秒，qrasterbackingstore.cpp 对象 1.863 秒，插件链接 0.148 秒。它们是冷构建中各命令历时，未计依赖重编、重链接、安装、重新绑定 kit 凭据与打包。 | 有独立可用的增量树、原 ABI 不变且只重签普通包时，预留约 2–5 分钟机器时间；这是预算，尚无该 Qt 候选从修改到验签的实测。 |
| 新 kit 或正式双包 | 2026-11-25 的 final-release-24.GJOwYW/logs/qt.pid 建立于 16:47:06，qt-kit/plugin-proof.json 于 16:52:07 写完，相差 5 分 01 秒；host、OHOS 两份 Ninja 日志的最大结束时间分别为 44.368、224.353 秒。release58 的 start-receipt.json 记录 03:45:44 启动，pair.log 最后写于 04:20:53，使用已有 kit 串行完成双包约 35 分 09 秒。 | 新 kit 加完整双包按历史相加约 40 分钟，预留 40–50 分钟。若 Qt 补丁变化，原 kit 凭据不再匹配；不能把应用层的 43 秒套用到完整发布。 |
