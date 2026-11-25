# #65.2　最终包 Qt 窗口绘制与软件提交的源码核对

**普通包的 FP 栈确认了两个独立的填充来源。** 10 个样本经过 Ladybird 的 BrowserWindow 背景填充，另 10 个经过 Qt 的 raster backing store 清理。还有 3 个经过 BrowserWindow 的圆角绘制。页面控件即使声明不透明，也不能据此消除全部 23 个样本。当前源码不足以保证每次页面绘制都以不透明像素覆盖整个损伤区。最小候选应先限于窗口自身可证重复的同色填充，保留页面、暴露和平台提交的回退。

## 本次普通包的调用栈

原件为 `build/emulator-stack-65/run-053222/normal/fp/`。按 `sample-window.json` 截取页面区间，在 `window-stacks.json` 中复核叶、祖先和 TID，并与 `callers.json` 对账。runId 为 `ca29d20c1eb9434ead603e753beb8092`，周期 PNG 关闭。Browser PID 3017 的十秒录制有 123 个样本，页面区间有 100 个，其中 QtMainThread 3098 有 99 个。下表五行均来自该线程。

| 叶及样本数 | 从叶向上的可辨识帧 | 本轮可定位的工作 |
|---|---|---|
| memcpy，21 | QOhosSurface::paintOnNativeWindowSurface → QOhosPlatformBackingStore::flushImmediate | 向原生窗口缓冲提交时复制 |
| memcpy，11 | QRasterPaintEngine::drawImage → … → WebContentView::paintEvent | 页面图像绘入 Qt 目标 |
| qt_memfill32，10 | fillRect_normalized → QRasterPaintEngine::fillRect → QPainter::fillRect → BrowserWindow::paintEvent+0x118 | 圆角分支先填窗口底色（BrowserWindow.cpp:2129） |
| qt_memfill32，10 | fillRect_normalized → QRasterPaintEngine::fillRect → QPainter::fillRect → QRasterBackingStore::beginPaint | backing store 的绘制前清理 |
| qt_memfill32，3 | gray_convert_glyph → rasterize → fill → draw → drawRoundedRect → BrowserWindow::paintEvent | 窗口圆角路径光栅化；该栈未经过文字绘制 |

FP 展开可略过内联或没有帧指针的函数。这里按原件实际显示的祖先归类。32 个复制叶没有记录字节数、源地址与目的地址，也没有给出两个阶段处理的区域是否相同。#64 默认态两包都有相同的热点叶，本表的调用者计数只适用于这次普通包。参见[双包叶样本与 ELF 身份](release58-hiperf-64.md)。

## 如何定位实际构建

对上述两个窗口调用点另核了机器码。普通 HAP 的 libLadybird.so 与 native/UI/Qt/libLadybird.so 可执行 PT_LOAD 的 VMA 均从 0x3541d4 开始，段字节 SHA-256 同为 `09ce329269a5305cf7844d6842e7bba20e14f65fe1cd69bcc410fd52188ad3d8`。SDK llvm-objdump 在 BrowserWindow::paintEvent（0x3b8320）内显示：10 个返回地址 +0x118 前一条指令 0x3b8434 调用 fillRect，3 个 +0x214 前一条 0x3b8530 调用 drawRoundedRect（2135 行）。无圆角分支调用 fillRect 的位置是 0x3b83c0，本组 23 个填充叶中没有这个返回点。

- Ladybird 取两包 `build/release58.WJ3dbzYU/pair/*/native/compile_commands.json` 共同指向的 `checkout/.local/src/ladybird-release.0dnkH6`（相对于 release58 目录）。上游基线 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`，项目 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。下文 UI、Libraries 路径相对于这棵带补丁源码树。WebContentView.cpp SHA-256 为 `853186bc90f4a5ec75a151ad0e6b3fc663159d650c1a97fbc5b02287a47867e3`。OHOS 适配器取同一 checkout 的 platform/ohos。
- 两份 CMakeCache 的 Qt6_DIR 均指向 `build/final-release-24.GJOwYW/qt-kit` 的安装前缀。以下 Qt 行号相对于该 kit 的 `.local/src/qtbase/src`；Qt 基线 `025bdad181de241e81bf853c8a2d7bf3d19261a9`。kit 的 plugin-proof.json SHA-256 与 verified-pair.json 的 qtProofSha256 相同（`2272dac58ee50a44c2a2fc49c774a06eeacdc48c95d5a9d591eecf8bc3dfa565`）。独立读取两份签名 ZIP，成员 libs/arm64-v8a/libqohos.so 均为 `f060d924333498d1b520fdc0972eb1cf54f832f80893fa9b2ef0eb57b07a7e74`。该 kit 的 qohosplatformbackingstore.cpp 为 `f525e19dec668ed5fb0c5508fdd5724e55b7a6346e7190355d0ff0194c9445e5`。

## 谁负责覆盖哪些像素

| 边界 | 已编入的行为与限制 |
|---|---|
| 顶层窗口 | UI/Qt/BrowserWindow.cpp:362–368 按透明窗口属性设置 WA_OpaquePaintEvent；通常的 OHOS 顶层已设置。2091–2113 的非最大化、非全屏无框窗口有圆角 mask 和内容 inset。2116–2135 先调 QMainWindow::paintEvent；无边框绘制需求时 OHOS 显式填 palette().window()，需要圆角时，不透明窗口先填整个 rect，再用同一 brush 和 outline pen 画抗锯齿圆角。实际写入受 Qt 系统裁剪约束，rect() 参数本身不能证明每帧写满整窗。 |
| 页面正常帧 | UI/Qt/Tab.cpp:215 创建 WebContentView。WebContentView.h:50–62、101–105 选择 QWidget；WebContentView.cpp:156–173 的不透明及无系统背景属性组合仅在 IOSurface 分支。OHOS 软件路径 1258–1321 按逆 DPR 绘制，QImage 以 RGB32 包装 bitmap 的指针、宽高及 pitch；普通路径 drawImage 后补右、下边带。缩放适配先填 viewport 再画目标矩形，无 CPU bitmap 则用页面背景 RGB 填 viewport。RGB32 按 0xffRRGGBB 解释，构造包装并没有逐像素检查或改写高字节。LibGfx/SharedImageBuffer.cpp:34–35 的共享格式本身允许预乘 alpha。 |
| 缓存帧与尺寸 | Libraries/LibWebView/PageBackingStores.cpp:11–19、129–165 区分当前 front、保存的 backup 和无帧；backup 保留最后绘制尺寸与 DPR。WebContentView.cpp:1167–1177 取显示帧尺寸，2004–2048 在 resize 时要求全刷，但把 viewport 更新推迟至事件循环；2127–2134 的物理宽高又经 int 截断。新 widget 矩形、旧帧尺寸、缓存 viewport 或分数 DPR 的边缘可能不同。源码没有「每次 paintEvent 都覆盖当前事件区」这一不变量。 |
| 局部重绘与共享图像 | WebContentView.cpp:335–349 在页面被 overlay 覆盖时跳过页面帧更新。OhosRepaintAdapter.h:26–60 按配置、强制全刷和 damage 选择整区 update、向外取整的局部 update 或跳过。OhosSharedImageConsumer.cpp:277–289、305–335、360–377 有恢复中、无有效纹理、等待后重试、空 snapshot 等可返回 true 却未画出新像素的路径；调用点 1299–1301 会据此跳过 CPU drawImage。#64 两包默认回执的共享图像和局部重绘均关闭，这些分支约束跨设置的改动。 |
| 背景、暴露与 alpha | Qt widgets/kernel/qwidget.cpp:2158–2178、5536–5564 根据属性、窗口、调色板及不透明子控件决定父区裁剪与背景绘制；2261–2291 处理根背景和自动填充。qwidgetrepaintmanager.cpp:611–637 的 expose 在 backing store 干净时可直接 flush，存在脏区时先标记至少需要提交的暴露区。879–918 的 beginPaint 先于控件绘制。qohos 的 render/qohossurface.h:30、render/qohossurface.cpp:117–138 将 BGRA8888 映射为 ARGB32_Premultiplied；qohosplatformbackingstore.cpp:478–485 调用 gui/painting/qrasterbackingstore.cpp:63–80，重分配时透明初始化，有 alpha 的目标逐脏矩形以 Source 清透明。该层没有用某个页面控件的不透明标志来跳过清理。 |

## 两次复制与滚动历史

1. **页面 → Qt backing store。** Qt gui/painting/qpaintengine_raster.cpp:2407–2415、3701–3725 检查合成模式、源 alpha、opacity、像素对齐与格式兼容性；满足 blit 条件时 935–1007 按裁剪范围和两侧 stride 逐行 memcpy。变换或混合可走其他分支。本轮的 11 条栈确认 drawImage 层，未测出各行长度。
2. **Qt backing store → 原生缓冲。** Qt plugins/platforms/ohos/qohosplatformintegration.cpp:252–280 按窗口 surface、共享图像及 GL 配置选实现。软件路径的 qohosplatformbackingstore.cpp:316–351、362–369、517–577 合并多次 flush 的脏区及特定 buffer handle 自上次提交以来的历史；新 handle 或历史超出队列时复制可见区域。112–146 在源/目标裁剪后按行复制，仅在显式 stride 开关和连续整行条件满足时合并 memcpy。render/qohossurface.cpp:232–265 检查 handle、映射及 fence。仅 NativeWindowFlushBuffer 成功后记入 handle 历史。FP 的 21 条栈确认这一层，不能据此删除跨缓冲补拷。
3. **复用旧像素另有条件。** Qt widgets/kernel/qwidgetrepaintmanager.cpp:459–512 仅对适合的非重叠、不透明控件尝试 blt，成功后缩小暴露区。qohosplatformbackingstore.cpp:459–474 与 gui/painting/qbackingstore.cpp:305–350 做缓存图像移位；不同方向和重叠关系会用 memcpy 或 memmove。#64/#65 页夹具调用 window.scrollTo；这次 32 个 memcpy 叶均归于前两层。UI/Qt/WebContentView.cpp:1481–1486 另有明确的旧像素反例：崩溃复核界面的半透明子控件滚动时可能留下旧文字，因此其内容控件关闭自动填背景。

## 可以安全收窄的候选

**优先考察窗口自身圆角路径的重复着色。** 仅在 BrowserWindow 确实执行过本次不透明底色填充、brush 是同一不透明纯色、普通 SourceOver 且 opacity 为 1 时，评估省去圆角内部重复的同色 brush，仅保留原 mask、底色、抗锯齿边线及裁剪。无边框分支只见一次显式填充，保留原行为。更换 brush 会涉及抗锯齿边缘的混色和栅格化规则，必须逐像素比对边、角和 inset；FP 的 3 个圆角样本只说明到达该路径，不能估计可节省的比例。这一候选保留页面下方的底色，无图像和部分渲染仍有定义。

若进一步考虑从父窗口填充区中扣掉页面，必须能在**同一轮 QWidget 重绘**证明子控件随后会以不透明像素覆盖所扣区域。至少需确认可见且无覆盖层、当前 CPU front 可读且尺寸/DPR 匹配、无 backup 或恢复、实际损伤与系统 clip 一致，以及减区坐标包含分数 DPR 的边缘误差。仅凭有 front、GPU 包型、上一帧成功或当前导航已完成都不足。缺任一条件执行原窗口填充；不可直接给 WebContentView 全局设 WA_OpaquePaintEvent / WA_NoSystemBackground，也不可删去整个顶层 backing store 的 alpha 清理。

验证候选时，应与未改包比较相同窗口位置、像素格式和 DPR 下的颜色及 alpha，覆盖首次显示无帧、局部 damage、旧尺寸 backup、缩放/旋转与分数 DPR、遮挡后暴露、回切、透明 overlay、圆角/最大化切换、共享图像恢复及原生队列轮转。只有像素一致、呈现栅栏未退步且目标栈用时下降，才支持收益结论。本项只读源码和现有主机原件，未运行候选、模拟器或设备。
