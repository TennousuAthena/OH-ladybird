# #68 候选边带填充的运行时分支取证

**B 的独立诊断窗直接证实至少一次执行了快速边带填充。** 在单调时刻 38490172184 ns，Browser 的 QtMainThread（PID 3138，TID 3224）采在无符号内核叶 `0xffffff0000000170`。同一条 FP 栈保留了 QPainter::fillRect 及其调用者 BrowserWindow::paintEvent 的运行时返回地址 `0x7d04fb874c`。它对应 B 实包 ELF 的 `0x3b874c`，恰在边带循环的 `bl QPainter::fillRect` 后一条指令。首轮 B 没有捕获这个地址。该证据仅证明补采窗中这一调用发生过；执行频次、节省的 CPU、像素正确性及首轮分支选择仍须各自的证据。

## 从原始 PC 到专属分支

候选 HAP SHA-256 为 `3c6ef70ced504834a0ce712e6b0bafefc302ba82fe7c31080594fa5f69a55a17`。直接读取 ZIP 成员 `libs/arm64-v8a/libLadybird.so`，字节 SHA-256 为 `155a7c9fe3aae7bf1148ca41e0845e48216c773ffff7f93b7126e04694736bf9`。成员、完整符号 ELF、分离符号和两次 B 的运行时 dump 均给出 Build ID `721988579d5fbc8a1dad8c64d77db584e06fb3ed`。成员与未剥离 ELF 的可执行 PT_LOAD 字节一致，SHA-256 为 `9068fb94b36cd55d010438f1f1cf27bf57d10cb0fd783c5359a0e53d3778f340`。A 的 Build ID 为 `341a938d927e867f10880a9d6fbc4c13c10779e0`，采用自己的符号地址。

补采 perf 的 MMAP2 映射起点为 0x7d04f54000，长度 0x2f8000，文件偏移 0x353000。运行时 RA 换算文件偏移为 0x3b774c。可执行 PT_LOAD 的文件起点为 0x35325c，虚址起点为 0x35425c，故 ELF VMA 为 0x3b874c。dump 的独立符号记录同为 paintEvent 起点 0x3b83a8 加 0x3a4。原样本中，由内向外还可见 QtGui+0x6bba84（qt_memfill32 内）、fillRect_normalized、QRasterPaintEngine::fillRect、QPainter::fillRect，随后是该 RA。最内层采样 IP 仍保留为内核地址，这一条归入“其他叶”。

| B 的 paintEvent 操作 | 调用指令 VMA | FP 返回地址 | 能判定的范围 |
|---|---:|---:|---|
| 边带循环 fillRect | 0x3b8748 | 0x3b874c | 所有守卫通过；构造 QRegion、减 interior，再遍历区域矩形。快速专属指令段 [0x3b86d0, 0x3b8774)。 |
| 守卫回退，整窗 fillRect | 0x3b8584 | 0x3b8588 | 任一条件失配进入 0x3b8548。作为返回地址可判回退；0x3b8588 若只是采样叶 PC，也是快速段跳出的汇合位置。 |
| 无圆角时独立整窗 fillRect | 0x3b844c | 0x3b8450 | 与上述守卫回退分开。 |
| 共用 drawRoundedRect | 0x3b8688 | 0x3b868c | 只能证明进入随后圆角绘制。 |

## 全部叶及初末段

逐条读取原始 perf SAMPLE 的 IP 和完整已记录 FP 地址序列，与 dump 对照。对 Browser **所有 TID、所有叶及所有祖先**按 MMAP2 与 PT_LOAD 搜索 paintEvent，保留未解的内核叶。两次 B 所有 SAMPLE 都来自各自 QtMainThread。窗前、窗内、窗后按各自可信页面第 30 至 210 帧的墙钟与 trace 同步行切成左闭右开区间。下表的“非填充叶”表示采样 IP 位于 qt_memfill32 之外。

| B 采集 | 阶段 | 总样本（非填充叶） | 快速专属 PC/RA | 回退专属 PC/RA | 共用圆角 RA |
|---|---|---:|---:|---:|---:|
| 首轮 061528 | 窗前 | 13（11） | 0 | 0 | 1 |
| 首轮 061528 | 窗内 | 74（62） | 0 | 0 | 7 |
| 首轮 061528 | 窗后 | 6（5） | 0 | 0 | 0 |
| 补采 061742 | 窗前 | 12（9） | 0 | 0 | 3 |
| 补采 061742 | 窗内 | 76（59） | **1，内核叶** | 0 | 7 |
| 补采 061742 | 窗后 | 3（3） | 0 | 0 | 0 |

首轮窗内有一个非填充叶 QtGui+0x3f86f8（gray_convert_glyph），仅见共用 RA 0x3b868c。补采窗前一个非填充叶 QtGui+0x4cdcb4（qt_stroke_side）也仅见该共用 RA。两次全段均未见无圆角整窗调用。首轮页窗结束后，持机者分别对 hw-cpu-cycles、sw-cpu-clock 使用 `-j any,u`，均收到 `branch sample any,u is not supported`。直接证据来自独立补采 FP 中的返回地址。

## 页面内四类绘制叶

下列四类按采样**叶及绘制操作**计数；窗口填充类另拆为矩形和圆角。三个窗均使用同一页、周期截图关闭、sw-cpu-clock 99 Hz、10 秒 FP 录制，采集回执丢样均为零。分母仅取各自页面窗内的 QtMainThread 样本。

| 样本类别 | A 首轮 / 94 | B 首轮 / 74 | B 独立补采 / 76 |
|---|---:|---:|---:|
| memcpy，原生表面提交 | 25 | 14 | 18 |
| memcpy，网页视图绘图 | 13 | 13 | 5 |
| qt_memfill32，backing store 绘前清理 | 9 | 6 | 10 |
| qt_memfill32，窗口绘制（矩形 / 圆角） | 8（6 / 2） | 6（0 / 6） | 7（0 / 7） |
| 其他叶 | 39 | 35 | 36 |

A 的 6 个窗口矩形填充叶均保留 A 的整窗 RA 0x3b8438。两次 B 的矩形填充叶都为零，但补采的内核叶直接保留边带 RA。可见“矩形填充叶为零”本身不能判定走了哪一边。以下各窗独立，不以补采修改首轮分母。

| 原件 | run ID | 页面窗（单调 ns） | Browser PID / Qt TID | 全段 / 窗内 |
|---|---|---|---|---:|
| paint68-stack/run-061528/A/fp | b35e345f300048e2b0015be4663ca021 | [53571131000,56821131000) | 3213 / 3317 | 109 / 94 |
| paint68-stack/run-061528/B/fp | 72adc7b9a4994962b255a016b2b007d6 | [77785150000,81361150000) | 3920 / 3996 | 93 / 74 |
| paint68-confirm/run-061742/B/fp | 0d3d3a2aec9449109f77a5c92a090558 | [36198905000,39582905000) | 3138 / 3224 | 91 / 76 |

## 主机复算

原件目录以上表路径相对于 `build/` 定位。[小型归档](68-branch.zip)含三份原始 perf 和 dump、页面与时钟回执、从实包生成的反汇编、B 函数机器码及 ELF 身份。SHA-256 为 `a4ce35954c0af11321ef306a81b0e03b6bcbf106dedae2d8b401f48227003397`。从仓库根运行：

```sh
work=$(mktemp -d)
unzip -q docs/perf-candidates/68-branch.zip -d "$work"
python3 "$work/replay.py"
```

输出逐个命中样本的阶段、时刻、线程、原始叶 IP、运行时 PC/RA 与 ELF VMA，再列三阶段分母。在原主机重查机器指令，可直接反汇编已经与 HAP 成员逐字节对齐的 ELF：

```sh
llvm=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/native/llvm/bin
"$llvm/llvm-objdump" -dC --start-address=0x3b83a8 --stop-address=0x3b8778 build/paint65-candidate/packaged.so
```
