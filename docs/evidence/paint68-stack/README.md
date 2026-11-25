# #68 模拟器滚动分支取证

候选 B 的独立确认窗实测执行了边带填充。原始 Browser FP 栈见 receipts.tar.gz 内的 run-061742/B/fp/dump-3138.txt 第 13729–13730 行。

| 窗口 | HAP | Browser PID | 页窗内样本 | paintEvent 调用点 |
| --- | --- | ---: | ---: | --- |
| 061528 A | 正式普通 | 3213 | 94 | 整窗填底返回 0x3b8438 命中 6 次 |
| 061528 B | 候选普通 | 3920 | 74 | 共用圆角返回 0x3b868c 命中 7 次 |
| 061742 B | 同一候选普通 | 3138 | 76 | 快速边带返回 0x3b874c 命中 1 次，共用圆角命中 7 次 |

三个窗口各自使用 #65 夹具、可信点击、关闭周期 PNG 的 Loader 和 Browser 单 PID 99 Hz FP。独立诊断均排除在正式 20 臂之外。两次 B 窗都未采到回退专属地址，采样不能排除回退曾执行，也不能据此估算分支比例。

确认窗 runId 为 0d3d3a2aec9449109f77a5c92a090558。单调时钟页窗为 36198905000–39582905000 ns；38490172184 ns 时 QtMainThread（TID 3224）的调用栈含 QPainter::fillRect，调用方运行时 RA 为 0x7d04fb874c。实包 libLadybird.so Build ID 为 721988579d5fbc8a1dad8c64d77db584e06fb3ed；映回 ELF 的 RA 0x3b874c 紧接快速边带循环中 0x3b8748 的 BL。堆栈、ELF 身份和反汇编均在包内。

原始目录分别为 build/paint68-stack/run-061528、build/paint68-confirm/run-061742、build/paint68-pc/run-062001。最后一个窗口在采样前取消，仅保留现场与交还回执。2026-11-26 06:20:42 +0800 已恢复正式 A，回读浏览器 PID 为空、转发为空、三组监听和启动器均为空。

A SHA-256 为 a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc，B 为 3c6ef70ced504834a0ce712e6b0bafefc302ba82fe7c31080594fa5f69a55a17。包内 index.tsv 列出原始路径、字节数、SHA-256 及对应归档成员；大 trace、perf 保留在原目录。在仓库根目录运行以下命令核验索引所列原件。

```sh
tar -xOzf docs/evidence/paint68-stack/receipts.tar.gz index.tsv | awk -F "\t" 'NR>1 {print $1 "  " $3}' | shasum -a 256 -c -
```
