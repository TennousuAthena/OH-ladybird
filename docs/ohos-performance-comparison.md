# HAD-W32 浏览器性能对照方法

无线 HDC 已通过 bm dump -a 查实系统浏览器为 com.huawei.hmos.browser，Ladybird 为 moe.kiwi.ladybird。原始包名记录在 build/upstream-device-browser-bundles.txt。本文为测量协议，基线数据待采集。

同一台设备在充电保活、相同亮度、系统字号、刷新率和窗口尺寸下测试，记录版本、构建 SHA、GPU 开关、电源、温度和自由窗口几何。每对浏览器交替运行，交替改变先后顺序；每项至少五对有效样本。每条结果包含 runId、原始值、单位、证据文件和失败原因。报告中位数、最小和最大值，同时列启动失败、超时和测试无效的数量。两边保留原有数据；另记测试 URL、缓存、Cookie 和下载痕迹。

| 测项 | 计时边界与采样 |
| --- | --- |
| 冷启动 | 两包分别确认 UI 及专属子进程已退出。从发起启动到系统记录首个应用帧，再到本地页面首次处理测试输入并回显 runId。启动回归每包十次。系统共享服务的初始状态随条目保存。 |
| 加载 | Mac 以 hdc rport 提供同源镜像和本地固定资源，两个浏览器采集 PerformanceNavigationTiming 的导航、响应、DOMContentLoaded 和 loadEventEnd。外网常用站点单列，以相同入口采集 Navigation Timing，记录缓存、重定向和网络条件。 |
| 滚动 | 用相同 uitest 手势、位置、距离及速度滚动同一页。系统侧采集 RenderService/HiTrace，按窗口 surface 和刷新周期计算实际呈现间隔、丢失周期及卡顿占比。rAF 脚本间隔仅作辅助。 |
| 内存 | 同一页面和标签数，在交互后固定时刻采集进程树 PSS，包含页面、网络、媒体、GPU 及应用自有其他服务，保存 PID 与归属依据。系统共享进程无法归属的部分单列。 |
| 脚本和图形 | 本地锁定版本及内容哈希的 Speedometer 3、JetStream 2、MotionMark，逐轮保留分项和总分。WebGL 分别测绘制、读回、版本和错误。 |
| 媒体 | 两款浏览器使用相同分辨率、编解码器、帧率、时长与片段哈希。播放前记录媒体音量、静音状态和输出路由，设置媒体音量为零或静音并回读。播放中保留音轨，记录系统音频流、回调和采样帧数、实际播放时间、解码器、总帧、丢帧及各 PID 的 CPU 时间。切换路由后重新核实静音。结束或中断均恢复原值并回读，写入恢复回执。无法验证静音时延后媒体测试。 |

按基线中最大的三至五个可重复差距选择剖析项。每次改动记录开关、对应调用路径及样本；原条件重测系统浏览器、优化前和优化后版本，同时复跑显示、输入与前后台回归。现有旧包的 GPU 时间线只用于校准采集工具。

## 本地基准资源

本地加载页 navigation-comparison.html 使用 Navigation Timing，并在首次真实输入被处理时记录同一页面时间轴。运行 scripts/serve-browser-acceptance.py 时以 --results-dir 指定静态资源目录外的证据目录，以 ?run=32位十六进制编号打开页面。点击“记录首次交互”后服务器按编号原子写入 JSON，重复编号会被拒绝。首次输入包含注入前的等待；启动至首帧仍需系统时间线。主机 Chromium 已走通，样本在 build/local-timing-transport-smoke。鸿蒙两端实测另列。

scripts/collect-browser-pss.py --device 192.168.2.121:40679 --bundle moe.kiwi.ladybird --output-dir 新目录 读取 ps 和各 PID 的 hidumper --mem。按主应用 UID、带包名前缀的隔离进程和可证明的子进程归属；集合变动或缺失 PSS 时样本无效。系统浏览器换用 com.huawei.hmos.browser。共享系统服务及无法归属的渲染服务另外说明。旧包预检抓到了主进程和五个子进程，结果仅用于校验采集器。

两端复用 WebKit 仓库提交 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e 的 Websites/browserbench.org 已发布资源。Speedometer3.1、JetStream2.2、MotionMark1.2 的 Git tree 分别为 f67a67ef89ac4fd2bd53febfabfc0a326951da4c、632d159c8832b3c7c2996fe100ca9de243ef5d89、22541e7199ba3d0df0846b68bbbac28f66cfe2a7。可在 Mac 如下准备数据目录并启动服务。

```sh
bench=.local/src/ohos-browserbench-webkit
git clone --filter=blob:none --no-checkout https://github.com/WebKit/WebKit.git "$bench"
git -C "$bench" sparse-checkout set Websites/browserbench.org/Speedometer3.1 Websites/browserbench.org/JetStream2.2 Websites/browserbench.org/MotionMark1.2
git -C "$bench" checkout --detach 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e
python3 scripts/serve-browser-acceptance.py --directory "$bench/Websites/browserbench.org" --port 18785
```

在另一终端执行 `hdc -t 192.168.2.121:40679 rport tcp:18785 tcp:18785`，两端均访问设备回环地址 127.0.0.1:18785 下对应的套件目录。结束时移除本轮建立的反向转发。三套资源均已检出；设备分数仍待实测。
