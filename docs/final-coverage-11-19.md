# 最终双包覆盖核查

本表按监督 #11 的官方三项剖析、#19 的 0054 普通包对照，以及交付记录中的四项目标核对。运行功能脚本只产生本次签名包的功能记录。性能、构建来源与独立候选各有自己的证据目录。

| 验收项 | 入口与通过证据 | 主机可复核的范围与剩余条件 |
|---|---|---|
| #11 SVG、NewsSite、jQuery | 两份正式 HAP 分别用 final-performance.py 与系统、0047 做五对。汇总读页面原始 JSON，要求默认 10 次迭代、每次 20 套 58 步，三项各自的指定步骤均有 Sync/Async，输出总分及三项每轮中位耗时（ms）。 | 0047/系统历史五对可回放。正式双包还需分别采样。Sync/Async 是套件的墙钟分段。 |
| #11 JS、样式与布局 | 归档 guesttrace 的 WebContent 调用树，另列 JS 与样式布局交集、可辨识 JS 叶节点。 | 已复算三套 Sanitizer 诊断，采样含嵌套和等待。 |
| #11 绘制、IPC | 归档 Compositor 调用树、显示列表接收处理器计时与 mach-final 发送计数、大小及线程 CPU 时间。 | 进程、计时口径和采样窗口各异，禁止相加为独占耗时。鸿蒙 IPC 归因需要对应包和平台的新跟踪。 |
| #11 可回退 GC 候选 | gc-hap-pair 的 ON/OFF 普通包。check-report.py 要求目标 WebContent、父进程、独立 UID 和启动校验匹配，ON 为 environment/2，OFF 为 default。 | 宿主报告判定器有正反例；旧主机收益判断已撤回。ON/OFF 在设备上的配置及其收益仍需同条件实测。见 [GC 双包](../scripts/gc-hap-pair/README.md)。 |
| #19 三个镜像加载和内存 | go、lua、python 每页五对。正式汇总校对网页 L2 原件、responseStart、DOMContentLoaded 结束、load 结束。同轮 PSS 要求正确设备、主包进程、唯一 PID 和进程和数。 | 诊断包 A、B 各有五对 Ladybird/系统，合计 60 行，263 份原件摘要可回读。诊断批次先 A 后 B，无法据此判定补丁收益。 |
| #19 普通包前后单变量与 Speedometer | parser-0054-control.py 产出同源普通包并核对补回 0054 的源码；report-parser-0054-pairs.py 配对安装 SHA、设置原字节、窗口与逐轮网页/进程数据。三个镜像页各五对，Speedometer 一对用于专项回归筛查。 | 诊断批次 Speedometer 静音预检失败。缺项保留读数并返回 2，报告 missingPairs。正式单变量与最终两版对系统、0047 的对照分别归档。见[构建、采集与复核命令](ohos-performance-comparison.md)。 |
| 上游、工具链与包来源 | build-browser-release-pair.sh 从冻结源码构建，按版本保存 Qt 构建证明。功能入口复制 HAP，复算整包 SHA 并核对 qt-plugin.json。 | 旧包安装与欢迎页各 10 次可回放。本轮无正式构建或新包实机回执。上游差距、依赖、签名与实际交还状态按[交付记录](delivery-d8ecca134.md)另核对。 |
| 页面与鸿蒙接口 | 功能入口两版分别测 PDF、证书正反例、字体与图像像素、JS/WASM/Canvas、IME、触摸、标签、文件选择与下载、传感器拒绝、内存压力；GPU 版另测 WebGL2、共享表面与失效恢复。 | 普通签名 JIT 验收到真实确认、重启、不可用原因和两份设置恢复。授权开启需相应签名；代理和跨应用剪贴板需合适网络、账户；真实手柄和触控板需外设。内存定向注入不支持时保留待实测。 |
| 网页与媒体亮屏 | 原 window 项单独验证媒体播放。新增 web-wake-lock 在无媒体页取得 screen sentinel，切后台、回前台重新申请、显式释放，核对两次 release 和同一窗口五阶段 PowerManager 记录。 | 主机回放检查缺少 release 与假释放均不能通过。最终两包需要各自的网页和系统锁记录。 |
| 媒体及系统性能 | final-performance.py 每版、每种对照分目录执行滚动 FPS/P95、冷启动首帧/可点击、JetStream、MotionMark、Speedometer、H.264/HEVC/AV1 各两种解码配置、三页加载和进程组 PSS。媒体核对实际解码器、CPU、帧、音频回调、seek 和前后台。 | 共 17 项/版/对照；同设备、安装身份、亮度、几何、负载和有效对数分别验收。音量和路由需具备可复核的基准。 |
| 响应式、平板与手机 | 主回归的 geometry/titlebar 与手机、平板独占脚本核对尺寸、避让、旋转和截图；2in1 空闲退出浏览器后单独串行测系统外观并恢复。 | 手机原生子进程不足时仅接受带证据的能力提示。正式模拟器、2in1 外观的命令与退出条件见[双包入口](final-pair-functional-regression.md)。 |

## 主机一键回放

在保留原始 build 目录的工作区执行，输出目录须为新路径。脚本读取归档、重算实际历史 HAP 的 SHA、复核安装和启动，并运行离线判定测试。无需 HDC、浏览器服务或模拟器。

    python3 scripts/replay-final-coverage.py "build/coverage-11-19-$(date +%Y%m%d-%H%M%S)"

输出包含 sanitizer-diagnostics.json（采样交集及 IPC）、0047-five-pairs.json（十次网页回传）、0054-diagnostic-sessions.json（六组镜像原件与缺失观测）、historical-pair/summary.json（两份历史实包）及各测试日志。主机回放成功只表示这些原件与判定可复现。最终包结果须以各自 HAP 的 SHA 查询。
