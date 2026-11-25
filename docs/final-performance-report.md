# 最终包性能汇总

### HAD-W32 已有实测与最终包状态

圆角窗口预填实验已在线下收口。独立滚动栈证实候选快速分支命中；原十对模拟器的 Qt 主线程调度 CPU 配对差中位数为 −64.513 ms，但端到端滚动没有可测收益（−2.55 FPS、呈现间隔 P95 +1.80 ms）。候选未通过完整窗口像素验收，未合入。实际设备上的 CPU、绘制与呈现收益仍待真机 A/B。[分支证据及配对结果](perf-candidates/65-window-edge-results.md#68-分支命中与-qt-主线程-cpu)

模拟器没有发现足以解释历史滚动差距（43.87 对 113.20 FPS）的单点。默认软件路径中，最值得真机验证的结构性成本是 CPU 栅格，以及页面位图到 Qt backing store、再到原生窗口缓冲的两段复制；损伤区域覆盖全窗时可以发生两次整窗级复制。调用栈证明两个位置都在工作，未记录每帧的复制面积。真机调优第一项在同一 GPU 包分别对照「CPU → GPU 绘制」和「GPU 绘制下共享图像关 → 开」。[滚动调用栈](release58-qt-stacks-65.md) · [真机配对手册](device-rerun-47.md#64-真机调优-ab待测)

release58 两包在模拟器默认态的 loader 都记录了 `paintingBackendRequested=CPU`。要评估 GPU 绘制，需要在同一 GPU 签名包打开普通网页 GPU 绘制选项、确认并冷启动，与关闭状态做真机配对。模拟器图形栈不能代表 HAD-W32。[真机 A/B 手册](device-rerun-47.md#64-真机调优-ab待测)

最大已知差距是滚动和 Speedometer。最终普通包（a5a85388）和 GPU 包（aaa8fc85）只有构建级优化（Release、ThinLTO、Rust release），尚无真机实测收益。[最终包性能状态](ohos-performance-comparison.md)

11 月 25 日的旧普通包（8efa6cab）与系统浏览器的 Go、Lua、Python 暖进程导航各收齐五对，另有五轮单臂冷启动首帧，中位数 2057.77 ms（2045.45–2139.09 ms）。系统浏览器与原六窗共享进程，缺冷启动对照，系统侧 PSS 含原有窗口，不可比。旧 GPU 对 0047 的 Go 两次尝试均为 0/5。[旧普通包的三页导航](ohos-performance-comparison.md#30-最终包三镜像实测2026-11-25)

下表给出已归档的 **0047 普通包**（SHA-256 `3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62`）与系统浏览器 6.1.9.351 的历史实测。每格为五次运行的中位数（最小–最大），两端外窗均为 3120×2080。

| 项目 | Ladybird 0047 | 系统浏览器 |
| --- | ---: | ---: |
| Speedometer 3.1 总分，越高越好 | 3.89（3.77–3.93） | 11.30（11.10–11.40） |
| Go 规范镜像 loadEventEnd，ms | 699.17（666.56–797.32） | 1070.50（1062.60–1083.20） |
| Lua 手册镜像 loadEventEnd，ms | 879.06（840.64–913.48） | 1161.30（1149.60–1174.00） |
| Python 教程镜像 loadEventEnd，ms | 627.15（617.96–636.87） | 879.60（876.00–892.60） |

Speedometer 按五对交替先后执行，每次含十个内部迭代。镜像只覆盖这三份本地文档，Ladybird 与系统浏览器的 CSS 视口分别为 1641×977 和 1643×964；Python 第五对使用归档补采。四份汇总的 SHA-256 已在主机复核。[原始文件路径与摘要](evidence/jetstream-0047/parser-0054-control.json)

0047 的 JetStream 2.2 首轮标签崩溃，未回传得分。MotionMark 1.2 第三对亮度不同，冷启动两端窗口尺寸不同，这两批仅供诊断。0047 三页镜像均缺同轮 PSS。最终普通包对系统的手指滚动、程序化滚动与暖 Speedometer 均为 0/5，最终双包缺 JetStream、MotionMark 和视频的正式五对结果。视频及 OHAudio 待用户在场接管音频输出。[逐项条件与诊断结果](ohos-performance-comparison.md)

### 持机者采集

从仓库根目录运行。普通包和 GPU 包分别使用自己的签名 HAP 与归档目录。持机者在原有固定亮度、接电保活和空闲检查通过后，将该次检查生成的 JSON 传给 --conditions。--device 使用回执中的目标，运行期间由同一持机者独占设备。

~~~sh
python3 scripts/final-performance.py run --device "$device" --conditions "$idle_receipt" \
  --archive "$archive" --final-hap "$signed_hap" --baseline-hap "$hap_0047" \
  --samples build/media-measure-0046-host-samples --return-hap "$handback_hap"
~~~

默认每项五对，逐对反转实际执行顺序，两组对照分别采集。--against system 或 --against 0047 可分批；--case 可重复，镜像加载和同轮 PSS 一起保存。安装器沿用现有覆盖安装及设置核对。三个 BrowserBench 套件和视频走 service 静音与恢复。批次交还包可用 --return-hap 指定，默认交还最终包。原始资料写入 runs 和 installs，每次执行自动发布索引。失败保留日志并停止当前批次。补采在同一归档用 --first-pair 指定新的对次，已有对次受到保护。

### 输入守卫与就绪回执

普通和 GPU 的正式采集命令均为每个测量臂自动启动 #22 输入守卫，使用该次选择的 SDK 和设备。日志在该臂的 `input-guard/events.jsonl`。若持机者已用同一守卫包住整条命令，采集器沿用外层日志，并在子采集前后向守卫核对设备和状态。守卫失败时该臂记为失败，原有交还流程照常执行。

三个 BrowserBench 套件的 `capture/pages/<runId>/start-state.json` 起初为等待状态，点击完成守卫核验后才放行。采集器核对就绪值、运行标识和套件，把文件的 SHA-256 写入 `end.json`，离线回放复核同一文件。提交 5a502ca 已登记视频前后台切换使用的 Home 键 1，按下、抬起及活动广播均按本次输入核对。最终包的切换结果随静音视频实测归档。

### 主机回放

整份归档可复制到另一目录。replay 从采集开始、结束、安装、包管理器及测量回执重建索引，输出 final-performance.json。持机者此前由 export19.py 产出的 19-report.json 可通过 --holder-report 指定；若在归档根目录，脚本自动识别。逐页核对包摘要、原始行摘要、runId 顺序、网页回传、PSS 进程与系统条件后，按真实包哈希保留在 holderSessions。missingObservations 列出原样本缺少的条件。满足完整条件且命中最终包摘要的数据可直接进入系统对照。最终包对 0047 需两包交替的原始配对。

~~~sh
python3 scripts/final-performance.py replay --archive "$archive" --final-hap "$signed_hap"
~~~

仅需将当前索引汇总到标准输出时可用下列命令。退出码 0 表示两组全项齐备，1 表示仍有缺项。指定局部采集时，run 的退出码按所选项目判断。


```sh
python3 scripts/summarize-final-performance.py "$archive" --final-hap "$signed_hap" > "$report"
```

每个 archive 下有 system 与 0047 两个目录，各自保存以下逐项索引。每个索引是 JSON 数组，每次运行一条。两种对比独立验收。

| 索引文件名（省略 .json） | 原始采集器与指标 |
| --- | --- |
| fps | collect-paired-navigation 的 scroll/summary.json，目标 surface 的区间 FPS 与 P95 ms |
| cold | media-measure/cold-start 的 summary.json，首呈现与首次处理点击 ms |
| JetStream2.2、MotionMark1.2、Speedometer3.1 | collect-paired-navigation 的完整套件总分，另核对网页回传与 run-id.txt |
| video-{h264,hevc,av1}-{on,off} | media-measure/suite 的单次 measure 目录，核对启动 URL、实际出帧解码器、seek、前后台、音频回调、CPU、首帧与丢帧。on/off 指 Ladybird 请求的模式，AV1 可走软件回退 |
| mirror-{go,lua,python} | 各镜像的 DOMContentLoaded 和 loadEventEnd，单位 ms |
| pss-{go,lua,python} | 各镜像同次运行的可归属进程合计 KiB，需启用 --mirror-pss |

### 采集索引

下表描述一次运行的记录。原始证据与采集时的身份记录是离线复核的输入。身份记录由掌握安装与执行顺序的采集方在该次运行时留存；仅有历史总分或事后指定包路径的归档缺少这项证据。

| 字段 | 内容 |
| --- | --- |
| pair、side、runId | 正整数配对编号；final 与当前对照方 system 或 0047；采集器实际生成的 32 位十六进制运行标识。冷启动取 URL 路径中的标识 |
| startNs、endNs | 同一主机时钟的单次执行起止纳秒。覆盖采集过程；按真实时间排序，同项目内应串行 |
| source、sourceSha256 | 原始采集器 summary.json 的路径与归档完成后文件字节的 SHA-256。路径相对于 archive，亦可使用绝对路径 |
| conditions | 同机同条件字段 device、power（AC）、fontScale、refreshHz、screenRect（x,y,w,h）、brightness、workloadSha256。负载摘要取锁定套件、镜像或视频素材。对象中的其他条件也参与相等比较。供电、亮度、保活另从采集器保存的前后快照回读 |
| hapSha256、install | Ladybird 实际签名包 SHA-256 与对应安装目录（相对于 archive）。目录需含 package.sha256 和成功的 install.log。0047 固定为已归档的普通包；final 取命令行 HAP 的文件字节摘要 |
| versionName、bundleInfo | 系统浏览器的实际版本与包信息 JSON 路径（相对于 archive），其中 name 为 com.huawei.hmos.browser，versionName 为实测版本 |
| webReceipt | 三个套件的网页原始回传 JSON 路径，相对于 source 的父目录 |
| error | 采集失败时保留原始失败原因、runId 和起止时钟；相应配对会列入 rejected |

正式编排器自动记录每次执行的 begin.json 与 end.json，包括设备、包、工作负载摘要、时钟和安装实例。系统浏览器直接使用 bm dump 的包名与版本。Ladybird 还核对覆盖安装时的 SHA-256 及前后 updateTime。原始字号参数、显示服务快照和包信息随目录保存。旧索引可继续引用同目录 RUNID.identity.json；若原始行已包含同等身份和时间字段，也可直接复核。

至少五对合格且交替先后才输出该项统计。保留原始值、证据路径及拒绝原因。medianPairedDelta 以每对的最终包读数减对照方读数，再取中位数，单位与读数一致。单个索引无效不影响其余项目。主机回归分别运行 python3 scripts/test-final-performance.py -v 和 python3 scripts/test-summarize-final-performance.py -v。
