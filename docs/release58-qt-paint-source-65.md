# #65.2　最终包 Qt 窗口绘制与软件提交的源码核对

**#67 正式定性（选择 2）：未验证全部覆盖场景，不推荐采用，仅作分析。** 普通包的 FP 栈中，10 个样本经过 Ladybird 的 BrowserWindow 背景填充，另 10 个经过 Qt 的 raster backing store 清理，还有 3 个经过 BrowserWindow 的圆角绘制。实际候选缩小了第一项的预填范围。其依据是同一窗口稍后的圆角填充，见文末对交付补丁的核对。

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

## #67 对交付候选的核对

此前草案讨论过保留整窗预填、删减第二次圆角填色。已签 B 包实际缩小**第一次**填色，**第二次**圆角的笔、刷和几何均保留。主机将归档补丁应用到冻结普通包 A 的源码并把输出逐字节与 B 的编译输入比较，一致。补丁 SHA-256 为 `127d2aa54a5661322d661c6f386a00817d7b8a882b0fea57f5bd2306c076a54f`；B 的 `build/paint65-candidate/src/UI/Qt/BrowserWindow.cpp` 为 `69ad643b82dca2ca596fc0aaa6ddc4047ab28261856e155282cf295e8528cb4e`。[实际补丁](perf-candidates/65-rounded-window-prefill.patch) · [签名包身份](perf-candidates/65-rounded-window-prefill.md)

B 的 BrowserWindow.cpp:2119–2152 中，操作顺序如下。

1. 先调 QMainWindow::paintEvent。若无需绘制窗口边框，OHOS 仍按原路径整窗填底并返回。圆角分支要求无框、非全屏且非最大化。
2. 圆角分支内，只有 WA_OpaquePaintEvent 为真才执行预填。OHOS 快速路径还要求按半径 6 加 2 个逻辑像素内缩后中央非空、DPR ≥ 1、Raster 画引擎、单位 worldTransform、opacity 为 1、SourceOver、窗口 brush 为 alpha 255 的纯色。全部满足才用该 brush 填“整窗减中央”的外围带；额外条件失配则整窗预填。opaque 属性为假时沿用原有行为，跳过此次预填。
3. 随后仍在**同一次 BrowserWindow::paintEvent、同一个 QPainter** 中开启抗锯齿，设置 1 像素宽的轮廓笔，重新从同一调色板角色取 `palette().window()` 设为 brush，再执行原来的 `drawRoundedRect`。快速路径依靠这次同色填充覆盖系统裁剪内的中央，外围保留原来的两次绘制。没有删掉中央的最终背景，也没有把中央交给 WebContentView 或下一帧补画。若另行提出扣除子视图面积，那才需要证明本轮子视图在无图、旧帧、透明或部分重绘时仍能完整覆盖；B 没有实施这项改动。

**覆盖边界。** 主机 QImage 光栅对照 165 组通过，其中 40 组进入快速分支，125 组回退，比较包含 alpha。普通包模拟器十个有效 A/B 对在稳定滚动终点的正文、四角和四条边带逐像素一致。模拟器没有逐臂快速分支命中记录；终点合成 PNG 也无法分离应用缓冲 alpha。首次显示、遮挡后暴露、缩放或最大化切换时的部分损伤、分数 DPR 边缘及缓冲复用过渡，仍缺实际窗口的逐帧覆盖证据。这是保留分析、不给出采用建议的原因；现有证据也没有显示 B 在这些场景已经发生漏绘。[主机光栅对照](perf-candidates/65-prefill-raster.md) · [模拟器终点与失效样本](perf-candidates/65-window-edge-results.md)
