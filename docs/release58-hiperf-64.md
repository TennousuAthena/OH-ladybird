# #64 最终双包默认态 CPU 叶地址还原

仅使用项目 2in1 模拟器已落盘的采样。普通 HAP SHA-256 为 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`，GPU 为 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`。排名中的运行须有同一 runId、页面结果、显式 URL 与 Loader 的 `periodicSnapshotsEnabled=false` 回执。早先 051030 三项和 051314 滚动开启了周期窗口 PNG，可能引入 Qt 截图开销，仅用来交叉检验地址换算。

## 从运行 PC 到函数

两个默认态批次的 16 个页面区间共保留 3,531 个叶样本（十秒录制合计 3,719 个）。其中 2,128 个由打包 ELF 和 nm 函数范围确认，261 个归到 LibJS 汇编解释器，339 个采用设备已命名叶，803 个未解析。未解析项为内核 790、musl 9、libc++ 2、hitrace 和 hilog 各 1。另有已识别的 PLT 桩，其最终被调函数未知。附加失败的 PID 没有进入这些分母。

两包滚动均采到合成进程的 Skia NEON 装载、存储、颜色混合或填充，以及 Browser QtMainThread 的 memcpy 与 qt_memfill32。React-Stockcharts-SVG 的 WebContent 在普通版 052114 采到 67 个 LibJS 汇编分派样本，GPU 同批为 57 个；按原始 ELF 可将 GetById、Call 标签和 Rust descriptor_array::find 从同一 liblagom-web.so 中区分出来。样本不含用户态调用栈，不能确定 memcpy 的上层调用方。

1. 逐个 PID 读取原始 perf 的 MMAP2、COMM 和 SAMPLE。用记录当时的进程、路径及虚拟区间选映射。文件偏移 = PC − 映射起点 + MMAP2 文件偏移。匹配 HAP 内 ELF 的可执行 PT_LOAD，再用 VMA = 文件偏移 − p_offset + p_vaddr。按 PC 与 dump 逐条对齐，对已有符号复核起点加函数内偏移，对未命名条目复核报告中的 DSO+VMA。
2. 对实际签名 HAP 计算 SHA，再对 ZIP 内成员取 SHA、Build ID、可执行段参数和段字节 SHA。仅在独立 native ELF 或 Qt/Skia 构建件的可执行段位置、长度、字节摘要及 Build ID 匹配时使用其符号。两包 LibWeb Build ID 分别为 `3d157f943cfad920598c4d6873e3611e23cd6f62`、`b8509821a0bcc68c6d3cc648e2f2d467e397b08d`。两包 Skia 都无 GNU Build ID；普通版执行段 SHA-256 为 `92e8f6564582f2b94715e9b3c73c71f97b40ea5afc09929448b92e9fc86a0f00`，GPU 版为 `0ba32213e025c597fb4725996f2a3ff824a7f77ae8e66b52297f21a23bd6c4c4`。两包 QtGui 的 Build ID 同为 `61b2523793eb9d566ab76e74c10c2829ddfdde2a`。
3. 使用 SDK 的 llvm-symbolizer --no-inlines 解出叶函数，并以 llvm-nm -n -S 确认 PC 位于非零长度的代码符号内。LibJS 汇编标签长度为零时，只在 js_interpreter 的受限标签区间内归为分派家族，保留标签供复核。系统库的已命名叶标为 device；内核无符号、匿名偏移和 PLT 不推断调用者。按 PID、TID、DSO、设备叶名重加样本 period，与每份 report 的 Heating count、总事件量和样本数对账。

默认态 051814 的三个换算实例（仅用于验证方法）：

| 普通包样本 | PC | MMAP2 起点 / 文件偏移 | ELF 文件偏移 → VMA | 函数 |
| --- | --- | --- | --- | --- |
| React-Stockcharts-SVG，QtMainThread 3717 | 0x7f8613ba20 | 0x7f85d05000 / 0x284000 | 0x6baa20 → 0x6bba20 | qt_memfill32 |
| NewsSite-Next，WebContent 4311 | 0x7f7347cc88 | 0x7f72b02000 / 0xf81000 | 0x18fbc88 → 0x18fcc88 | libjs_rust::runtime::descriptor_array::find，代码位于 liblagom-web.so |
| NewsSite-Next，Compositor 4188 | 0x7f77df03a4 | 0x7f77c9b000 / 0x1da000 | 0x32f3a4 → 0x3303a4 | neon::lowp::store_8888，Skia 栅格流水线 |

## 统计口径

录制为约十秒的 sw-cpu-clock、99 Hz。逐点按单调时钟筛入页面回执的半开区间，与 window-samples.tsv 的时间、TID、IP 逐项对照。Speedometer 采用该子项八次迭代的页面起止，滚动采用可信点击后第 30 至 210 帧。函数结果是这些区间内的采样叶；无法由此还原某一个 DOM 操作的调用栈或独占时间。GPU 版表示签名包配置，Compositor 中 Skia NEON 的 CPU 样本不衡量 GPU 执行时间。

样本占比以本格所采进程的页面区间样本数为分母，CPU 权重占比以相同样本的 period 总和为分母。period 是采样 CPU 时钟权重（纳秒）；多核多进程可并行。线程专表仅以该次 Browser 的 QtMainThread 为分母。每个 workload 的完整录制表另列 record 口径。

## 默认态各次页面区间

051814、052114 是相互独立的八格运行。每行分母为该次有效采样的角色，附加失败不会记作零。下表的“项 样本/权重%”同时给出叶样本数及 CPU 权重占比。所有记录的 period 恰为 10,101,010 ns，两种排序和百分比相同；完整精度的 period 总和、两种百分比与函数全名在 ranks.tsv.gz。

| 包 / 负载 | 批次 | Browser / WebContent / Compositor 样本 | 前三项（样本/权重%） |
| --- | --- | --- | --- |
| normal / NewsSite-Next | 051814 | 缺测 / 190 / 70 | LibWeb 77/29.6%，Skia NEON 35/13.5%，LibJS 其他函数 32/12.3% |
| normal / NewsSite-Next | 052114 | 48 / 缺测 / 84 | 内核未解析 50/37.9%，Skia NEON 38/28.8%，libQt6Gui 20/15.2% |
| normal / React-Stockcharts-SVG | 051814 | 42 / 缺测 / 104 | 内核未解析 62/42.5%，Skia NEON 35/24.0%，libQt6Gui 20/13.7% |
| normal / React-Stockcharts-SVG | 052114 | 缺测 / 310 / 118 | 内核未解析 103/24.1%，LibJS 其他函数 70/16.4%，LibJS 汇编分派 67/15.7% |
| normal / TodoMVC-jQuery | 051814 | 缺测 / 241 / 75 | 内核未解析 71/22.5%，LibWeb 69/21.8%，LibJS 其他函数 46/14.6% |
| normal / TodoMVC-jQuery | 052114 | 67 / 缺测 / 95 | 内核未解析 59/36.4%，Skia NEON 35/21.6%，libQt6Gui 31/19.1% |
| normal / scroll | 051814 | 93 / 缺测 / 66 | Skia NEON 47/29.6%，memcpy 37/23.3%，内核未解析 37/23.3% |
| normal / scroll | 052114 | 缺测 / 10 / 77 | Skia NEON 59/67.8%，内核未解析 7/8.0%，Skia 其他函数 4/4.6% |
| gpu / NewsSite-Next | 051814 | 缺测 / 213 / 66 | LibWeb 90/32.3%，内核未解析 35/12.5%，Skia NEON 33/11.8% |
| gpu / NewsSite-Next | 052114 | 56 / 203* / 85 | LibWeb 75/21.8%，内核未解析 54/15.7%，Skia NEON 38/11.0% |
| gpu / React-Stockcharts-SVG | 051814 | 38 / 缺测 / 100 | Skia NEON 50/36.2%，内核未解析 44/31.9%，libQt6Gui 19/13.8% |
| gpu / React-Stockcharts-SVG | 052114 | 缺测 / 280 / 99 | 内核未解析 87/23.0%，LibWeb 65/17.1%，LibJS 汇编分派 57/15.0% |
| gpu / TodoMVC-jQuery | 051814 | 48 / 缺测 / 71 | 内核未解析 38/31.9%，Skia NEON 33/27.7%，libQt6Gui 27/22.7% |
| gpu / TodoMVC-jQuery | 052114 | 缺测 / 264 / 90 | 内核未解析 69/19.5%，LibWeb 65/18.4%，LibJS 其他函数 52/14.7% |
| gpu / scroll | 051814 | 缺测 / 6 / 70 | Skia NEON 64/84.2%，内核未解析 5/6.6%，libCompositor.so 2/2.6% |
| gpu / scroll | 052114 | 89 / 缺测 / 63 | Skia NEON 53/34.9%，内核未解析 39/25.7%，memcpy 30/19.7% |

* 表示该角色部分 PID 附加失败，其余 PID 确有样本。缺测格的原始原因见对应 hiperf-PID.txt；出现 Operation not permitted / create mmap fail 时无法估算遗漏线程权重。两次录制各自归一化。

### Browser 的 QtMainThread

按 COMM 的 TID 与 Browser PID 同时筛选，表中只列实际获得该线程样本的窗口。缺测时保留上一表标记。

| 包 / 负载 | 批次 | 线程样本 | 前三叶（样本/线程权重%） |
| --- | --- | ---: | --- |
| normal / NewsSite-Next | 052114 | 46 | memcpy 14/30.4%，内核未解析 13/28.3%，void (anonymous namespace)::expblur<12, 10, true>(QImage&, double, bool, int) 7/15.2% |
| normal / React-Stockcharts-SVG | 051814 | 39 | 内核未解析 12/30.8%，void (anonymous namespace)::expblur<12, 10, true>(QImage&, double, bool, int) 8/20.5%，memcpy 7/17.9% |
| normal / TodoMVC-jQuery | 052114 | 61 | 内核未解析 22/36.1%，qt_memfill32(…) 13/21.3%，memcpy 9/14.8% |
| normal / scroll | 051814 | 93 | memcpy 36/38.7%，内核未解析 30/32.3%，qt_memfill32(…) 23/24.7% |
| gpu / NewsSite-Next | 052114 | 52 | 内核未解析 11/21.2%，memcpy 9/17.3%，qt_memfill32(…) 8/15.4% |
| gpu / React-Stockcharts-SVG | 051814 | 36 | 内核未解析 14/38.9%，qt_memfill32(…) 8/22.2%，memcpy 4/11.1% |
| gpu / TodoMVC-jQuery | 051814 | 44 | 内核未解析 12/27.3%，qt_memfill32(…) 7/15.9%，memcpy 6/13.6% |
| gpu / scroll | 052114 | 89 | 内核未解析 35/39.3%，memcpy 30/33.7%，qt_memfill32(…) 19/21.3% |

### 可复算原件

[逐样本 PC 与映射](evidence/hiperf-64/samples.tsv.gz)、[各次样本与权重排名](evidence/hiperf-64/ranks.tsv.gz)、[ELF 身份与执行段](evidence/hiperf-64/identity.json)、[输入原件 SHA-256](evidence/hiperf-64/inputs.json)。rank.py 可仅凭随附逐样本表复算；resolve.py 另需原始主机上的采样及构建目录。

~~~sh
e=docs/evidence/hiperf-64
python3 "$e/rank.py" "$e/samples.tsv.gz" | gzip -n | cmp - "$e/ranks.tsv.gz"
~~~

在原主机仓库根用 zsh 重跑符号还原：

~~~sh
r=build/emulator-default-64
e=docs/evidence/hiperf-64
out=$(mktemp -d)
python3 "$e/resolve.py" "$r/run-051814" build/release58.WJ3dbzYU /Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/native/llvm/bin "$out" "$r"/run-{051814,052114}/{normal,gpu}/{NewsSite-Next,TodoMVC-jQuery,React-Stockcharts-SVG,scroll} && cmp "$out/samples.tsv.gz" "$e/samples.tsv.gz"
~~~
