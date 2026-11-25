# 最终包性能汇总

从仓库根目录运行。普通包和 GPU 包分别指定自己的签名 HAP 与归档目录。输出为 JSON，退出码 0 表示该包的两组对照全部齐备，1 表示缺项。命令只读主机文件。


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

在 source 的同一目录保留每次运行的 RUNID.identity.json，其中包含 bundle、device、runId、startNs、endNs、conditions，以及安装时核对的 hapSha256（系统浏览器为 versionName）。此记录将同包名的最终包和 0047 区分开来。汇总器以采集方的原始身份记录为信任来源，重新核对索引、安装回执与采集输出；缺失身份记录的历史轮次保持缺项。

至少五对合格且交替先后才输出该项统计。保留原始值、证据路径及拒绝原因。medianPairedDelta 以每对的最终包读数减对照方读数，再取中位数，单位与读数一致。单个索引无效不影响其余项目。运行主机回归测试可用 python3 scripts/test-summarize-final-performance.py -v。
