# #65 普通包滚动期间的 Browser 绘制调用栈

独立 DWARF 复测补齐了 FP 中叶函数与绘制路径之间的一层。DWARF 窗内 53 个目标样本均能定位到显式调用指令，完整到线程根的机器调用链仍未证实。两轮分别计数。

## FP 首轮

Avicenna 交回的 `build/emulator-stack-65/run-053222/normal/fp` 中，页面滚动期间 Browser 的 QtMainThread 有 99 个样本。32 个采在 `memcpy`，23 个采在 `qt_memfill32`。55 个都能沿 FP 栈归到具体操作。原始记录不足以逐层证明真实机器调用链，也无法据此计算复制字节数或各操作耗时。

| 采样叶 | FP 中紧邻的调用方 | 同一样本向外追到的操作 | 样本 / 该叶样本 | FP 深度 |
|---|---|---|---:|---:|
| memcpy | QOhosSurface::paintOnNativeWindowSurface | QOhosPlatformBackingStore::flushImmediate，刷新原生窗口表面 | 21/32 | 29 |
| memcpy | QRasterPaintEngine::drawImage | QPainter::drawImage ← Ladybird::WebContentView::paintEvent，绘制网页视图图像 | 11/32 | 47 |
| qt_memfill32 | fillRect_normalized | QRasterPaintEngine::fillRect ← QPainter::fillRect ← QRasterBackingStore::beginPaint | 10/23 | 33 |
| qt_memfill32 | fillRect_normalized | QRasterPaintEngine::fillRect ← QPainter::fillRect ← Ladybird::BrowserWindow::paintEvent | 10/23 | 37 |
| qt_memfill32 | gray_convert_glyph | rasterize ← fill ← drawRoundedRect ← Ladybird::BrowserWindow::paintEvent，窗口圆角轮廓 | 3/23 | 39 |

**直接、完整与未知。** 以下各层分别统计同一批样本。另有 44 个该线程样本采在其他叶函数。

| 可核验的层次 | memcpy | qt_memfill32 |
|---|---:|---:|
| 直接相邻 FP 帧已符号化 | 32/32 | 23/23 |
| 从叶到上述绘制操作可归类 | 32/32 | 23/23 |
| 操作归属未知 | 0/32 | 0/23 |
| 已证实相邻函数直接调用采样叶 | 0/32 | 0/23 |
| 已证实从叶到线程根的完整机器调用链 | 0/32 | 0/23 |

**调用点核验。** 在与本包可执行段一致的 AArch64 ELF 上，取相邻帧保存的返回地址减 4。下表列 ELF 虚拟地址和指令字。三个间接调用现场没有分支寄存器值，44 个样本的真实直接调用方仍未知。另 11 个的已知调用目标是 `blitImage`，FP 跨过了这个步骤，后续到 `memcpy` 的直接调用方也未证实。

| ELF | 地址 | 指令字 | 反汇编 | 样本 |
|---|---:|---:|---|---:|
| libqohos.so | 0x343704 | d63f0120 | blr x9 | 21 |
| libQt6Gui.so | 0x431b44 | 97ffe033 | bl 0x429c10，QRasterPaintEnginePrivate::blitImage | 11 |
| libQt6Gui.so | 0x42cb34 | d63f0360 | blr x27 | 20 |
| libQt6Gui.so | 0x3f8e20 | d63f0100 | blr x8 | 3 |

55 条目标栈最外侧均为 `ld-musl-aarch64.so.1+0x1eaee8`、`+0xb61c0`。匹配 Build ID `6875209418b77a14a363cb4fef22036c` 的主机归档系统 ELF 已剥离。第一个地址无符号；第二个地址的最近导出符号 `__sigsetjmp` 起于 0xb6158，符号大小为零，无法据此确定包含关系。两处均保留原始偏移。

## 时间窗与复算

普通 HAP SHA-256 为 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`。run ID 为 `ca29d20c1eb9434ead603e753beb8092`，周期截图关闭。页面回执为 scroll-frames-v1 第 30 至 210 帧，滚动位置 480 至 3360。以 trace 同步点 45.477108 秒对应墙钟 1795642390788 毫秒，结合页面起止墙钟，得到单调时间窗 [37064108000, 40067108000) ns。墙钟回执精度为毫秒。10 秒录制共 123 个 Browser 样本，丢失 0；3.003 秒页面窗内有 100 个，其中 PID 3017、TID 3098 的 QtMainThread 占 99 个。每个目标样本的 CPU period 均为 10101010，按 period 加权的目标内占比与按样本数相同。

从仓库根目录运行。第一条仅依赖 Python 标准库，第二条显示逐样本时间、权重和完整的已记录帧序列。最后一条使用本机冻结 ELF 重新生成地址表，并检查记录 Build ID 与 #64 的 HAP 可执行段 SHA。

```sh
s=docs/evidence/qt-stacks-65
python3 "$s/replay.py"
python3 "$s/replay.py" --chains
llvm=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/native/llvm/bin
python3 "$s/replay.py" --llvm "$llvm"
```

复算器从 perf 的 MMAP2 和采样记录读取 PC、TID、时刻、period 和调用链，再与 dump 逐地址比对。dump 按叶到根排列，最后的 `01:` 是最外侧帧。包内帧以映射文件偏移和 ELF 可执行 PT_LOAD 换算 VMA，缺名的帧按非零长度符号区间还原。复查调用指令可对 #64 `identity.json` 的对应 source 运行 `llvm-objdump -d --start-address=地址 --stop-address=地址加4 ELF`。

小包 `docs/evidence/qt-stacks-65/fp.zip` 的 SHA-256 为 `62fcaa4cecb9b406afe985c6e9ad2e4825e60713b5f693f5ea42d08ff5da9e57`。内含原始 perf（SHA-256 `36a28f0ac006fc9e34c757992f8a946224a20d1521fc99614fa8d6f49f9ca0a9`）、dump（`18671ba1cde3d0a7bf2afced6bebc73fcfe8337a9555f09a84be9e58dc527f5b`）、页面与采集回执及同步行。

## DWARF 独立复测

原件位于 `build/emulator-dwarf-65/run-053937/normal/dwarf`，run ID 为 `a570d100e846493886d60b05eecb5fe0`。与 FP 使用同一普通 HAP、周期截图关闭、同一页面第 30 至 210 帧和滚动位置 480 至 3360。trace 的 49.237073 秒对应墙钟 1795642827584 毫秒；页面回执换算为 [40728073000, 43730073000) ns。10 秒录制共 119 个 Browser 样本，丢失 0。3.002 秒页面窗内 98 个，其中 Browser PID 3127 的 QtMainThread TID 3267 有 97 个。以下分母仅取该线程。53 个目标样本的 period 均为 10101010。

| 叶与样本数 | DWARF 紧邻调用方 | 冻结 ELF 调用点与指向 | 同一条栈的外层操作 | 栈深 |
|---|---|---|---|---:|
| memcpy，10/25 | flushImmediate 中的 Qt OHOS 回调 operator() | libqohos.so+0x2689b8，bl 0x3a7160 memcpy@plt | paintOnNativeWindowSurface ← flushImmediate | 30 |
| memcpy，15/25 | QRasterPaintEnginePrivate::blitImage | libQt6Gui.so+0x429e7c，bl 0x8a6a90 memcpy@plt | drawImage ← QPainter::drawImage ← WebContentView::paintEvent | 48 |
| qt_memfill32，11/28 | qt_rectfill_argb32 | libQt6Gui.so+0x7b7e50，bl 0x6bb9dc qt_memfill32 | fillRect_normalized、QPainter::fillRect、QRasterBackingStore::beginPaint | 34 |
| qt_memfill32，9/28 | qt_rectfill_argb32 | 同上 | fillRect_normalized、QPainter::fillRect、BrowserWindow::paintEvent | 38 |
| qt_memfill32，8/28 | blend_color_argb | libQt6Gui.so+0x7b7488，bl 0x6bb9dc qt_memfill32 | gray_convert_glyph、rasterize、drawRoundedRect、BrowserWindow::paintEvent | 40 |

**覆盖率。** 指令级调用点及绘制操作均可归因：memcpy 25/25（通过其 PLT 入口，叶由 musl 的 memcpy 符号确认），qt_memfill32 28/28（同 ELF 直接分支）。操作未知分别为 0/25、0/28，另有 44/97 个线程样本在其他叶。已证实到线程根的完整机器调用链分别为 0/25、0/28。53 条目标栈末端都保留原始 `ld-musl-aarch64.so.1+0x1eaee4` 与 `+0xb61bc`。两轮同类操作的样本来自独立录制，DWARF 的结果不能逐样本补写 FP，亦没有 GPU 包的外推依据。

**展开与复算。** 原始 dump 记录 `--call-stack dwarf --disable-callstack-expand`。采集端已生成各样本的调用链，归档 perf 的用户寄存器 ABI 和原始用户栈长度均为零，主机能重解地址、核验显示帧与 perf 原始调用链一致，无法从寄存器和栈字节再次独立展开。本轮非叶 PC 已指向上述调用指令，复核时直接反汇编表中 VMA。原始 dump 的无符号行逐字保存在归档中，符号补注另存 `dwarf-symbols.json`。

```sh
python3 docs/evidence/qt-stacks-65/replay.py --mode dwarf
python3 docs/evidence/qt-stacks-65/replay.py --mode dwarf --chains
```

小包 `docs/evidence/qt-stacks-65/dwarf.zip` 的 SHA-256 为 `c63d149f3cafe72171772f1d29f1f0a61b4daca2cbf14da0ebfc3c2026a820a6`，内含原始 perf（`0a08daf53be729f458608bf0813985ea30932d4f614976d55a4ddb78822c601c`）、dump（`1c50dd6d306ab93589c5ecbc8d248da6a5d349de5b580b0768b630cbb8bf4247`）、页面与采集回执及同步行。
