# 第 55 批：旧签名双包的 Qt 原生接口分派

2026-11-26 在主机核对。指定源码范围有两个 Qt 原生接口查询，编入三个业务调用点。普通包和 GPU 包中，两个查询均由包内 QtGui 的八字节空指针桩处理。网页亮屏锁因此无法设置系统窗口属性；窗口工具栏和页内查找栏则继续布局，采用每 vp 一个 Qt 逻辑像素的回退值。

## 范围与包身份

对审计开始时的工作区（deb101e）和冻结源码 `build/final-release-24.GJOwYW/checkout` 分别执行以下检索，含隐藏及忽略文件。两个版本均仅命中 `OhosDisplaySleepInhibitor.cpp:52` 和 `OhosWindowDensity.h:14`。补丁没有直接写出接口名；按密度辅助函数名反查，找到 0042 和 0044 两个调用方。范围内直接调用 `resolveInterface`、`nativeResourceForWindow`、`platformNativeInterface` 均为零。

提交文档前，主线另行合入 9c16126，窗口亮屏路径已改为从平台 handle 转型。该改动未进入本次核对的两个旧 HAP；本表记录旧签名包的行为。

~~~sh
rg -uuu -ni 'resolveInterface|QNativeInterface|nativeResourceForWindow|platformNativeInterface|nativeInterface' platform/ohos patches
rg -uuu -n 'logical_pixels_per_vp|OhosWindowDensity' platform/ohos patches
~~~

两处 `nativeInterface<T>()` 都展开为 `resolveInterface(TypeInfo::name(), TypeInfo::revision())`，再把返回值转为接口指针。两个 OHOS 接口的 revision 均为 1。可在 Qt 的 `src/corelib/global/qnativeinterface.h:139`、`src/gui/kernel/qplatformwindow_p.h:173` 及 `qplatformscreen_p.h:75` 核对。

以 `build/final-release-24.GJOwYW/pair/verified-pair.json` 定位冻结提交 `377877080f84ca646ef5b7943f4cd5ad3d2687df` 的两份签名 HAP，重新计算 SHA-256。逐包比对其中的 libLadybird、liblagom-wakelock、libQt6Gui 和 libqohos 与本机第 53 批提取件，八项均逐字节哈希相符。

| 签名 HAP | SHA-256 |
| --- | --- |
| 普通 | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` |
| GPU | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` |

## 三个调用点与端到端证据

| 功能与入口 | 签名包实际执行路径 | 既有运行证据及边界 |
| --- | --- | --- |
| 网页亮屏锁，`OhosDisplaySleepInhibitor.cpp:52` | 首次为窗口取得 holder 时查询 `QOhosWindow`。两版 liblagom-wakelock 在 `0x2cf4` 调 QWindow 桩，下一条空指针分支返回 `Missing OHOS window ID`。插件的 windowId、系统 GetWindowProperties 和 SetWindowKeepScreenOn 均未由此申请执行。Tab 只在成功时保存 holder。 | 既有双包模拟器最小化及换标签共四场景：网页取得 sentinel，隐藏时释放，返回后重获。按原窗 ID 核对，申请后、离开、返回均无活动 SCREEN 锁。页面异步完成，未回传宿主错误。该轮没有 HAD-W32 系统锁回读。[运行回执](emulator-functional-51.md) · [逐包指令及 IPC 路径](wakelock-53-final-elf.md) |
| 窗口工具栏，0042 的 `WindowToolbar::update_ohos_layout` | 显示、DPR 或屏幕变化时经密度辅助函数查询 `QOhosScreen`。普通/GPU 的 libLadybird 在 `0x506b0c / 0x508ec8` 发起调用。查询为空，分支到 `0x506b70 / 0x508f2c`，保留比例 1；后续按可用宽度和字号计算 600vp 紧凑断点、地址栏位置及热区。 | 历史 HAD-W32 六档窗口有截图、几何、DPR 和字号；360vp 可见地址栏与溢出菜单，宽窗恢复桌面布局。该环境系统密度 1.9，几何与比例 1 相容。旧最终双包另有窗口矩阵原图（普通窗 77、GPU 窗 82）。这些原件能核对界面结果，未记录调用获得系统 displayId 或密度。不同密度/DPR 比值下的布局尚无对应端到端证据。[历史六档记录](ohos-responsive-window.md) |
| 页内查找栏，0044 的 `FindInPageWidget::event` | 显示、字体、DPR 或屏幕变化时查询同一接口。普通/GPU 在 `0x3d7818 / 0x3d9bd4` 调用，空指针分支到 `0x3d787c / 0x3d9c38`，按比例 1 重新计算横排或分行、按钮和栏宽。 | 源码与两包指令能证实回退。所查归档中未找到绑定这两个最终哈希、打开页内查找并跨宽窄断点核对按钮与输入框的端到端回执。菜单入口或普通窗口缩放原图不足以验证查找栏重排。 |

## 分派复核

两包共用的 libQt6Gui.so（SHA-256 `4b81ce60d29368d14a4886c993e87b623aab4e3d428e5568223ffb8feb364b6f`）中，`QScreen::resolveInterface` 位于 `0x35e1c0`，`QWindow::resolveInterface` 位于 `0x374038`。两者都只有 `mov x0, xzr; ret`。屏幕查询在普通/GPU 的 JUMP_SLOT 为 `0x673f30 / 0x67c170`；窗口查询在两版 liblagom-wakelock 的 JUMP_SLOT 均为 `0x5b38`。插件类实现了 displayId 和 windowId，但上述桩在虚调用前就已返回。密度辅助函数后方虽已链接 CreateDisplayById、DestroyDisplay，此路径取不到 displayId，故不会执行这两个调用。该结论限于这两个项目接口查询。

在各包提取目录可用 OHOS SDK 的 LLVM 复核。原窗口矩阵位于 `build/emulator-functional-47/{normal,gpu}/window/`，历史六档原件位于 `build/accept-final-d8ecca134-device/resize-matrix/`。本次没有新增真机或模拟器样本。

~~~sh
llvm-readelf -Ws libQt6Gui.so | rg 'Q(Screen|Window)16resolveInterface'
llvm-objdump -d --start-address=0x35e1c0 --stop-address=0x35e1c8 libQt6Gui.so
llvm-objdump -d --start-address=0x374038 --stop-address=0x374040 libQt6Gui.so
llvm-readelf -Wr libLadybird.so liblagom-wakelock.so | rg 'resolveInterface|NativeDisplayManager|SetWindowKeepScreenOn'
~~~
