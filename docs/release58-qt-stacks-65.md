# #65 普通包滚动期间的 Browser 绘制调用栈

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

55 条目标栈最外侧均为 `ld-musl-aarch64.so.1+0x1eaee8`、`+0xb61c0`。匹配 Build ID `6875209418b77a14a363cb4fef22036c` 的主机归档系统 ELF 已剥离。第一个地址无符号；第二个地址的最近导出符号 `__sigsetjmp` 起于 0xb6158，符号大小为零，无法据此确定包含关系。两处均保留原始偏移。持有者的 `decision.txt` 为 `skip`，本次只收到普通包 FP 栈；DWARF、GPU 包与其他工作负载均无本轮调用链覆盖率。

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
