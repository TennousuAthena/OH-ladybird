# d8ecca134 真机验收记录

## 0045 普通包复验

SHA256 前缀 75a7df4c。build/accept-0045-device/normal-startup 中十次均到达欢迎页，前后两份用户设置的 SHA256 相同。normal-pages 记录了 PDF 可见正文在放大前后为 296、340 物理像素。normal-pixels 的截图及页面回传覆盖中文独立字形、首选字体缺字后的回退，以及 JPEG、PNG、WebP、AVIF 各四个象限的实际像素。normal-ime 第一次缺少 submit-acceptance.js，截图虽有“我我”和“你好”，页面脚本未运行。normal-ime-retry 在同一包上取得三次组合提交和最终 DOM 值。

normal-https 中 example.com 与 debug.kiwi.moe 实际显示了预期内容。下表区分设备错误页与同轮 Mac 上对公开站点执行 openssl s_client 的独立核验。设备错误页没有展示 X.509 数字错误码；独立核验的证书链、指纹、有效期、SAN 和验证输出在 certificate-controls/。

| 负例 | 0045 设备页面 | Mac 独立核验原因及 OpenSSL 代码 |
| --- | --- | --- |
| self-signed.badssl.com | SSL verification failed | 叶证书自签且不受信，18 |
| expired.badssl.com | SSL verification failed | 叶证书已过有效期，10 |
| wrong.host.badssl.com | SSL verification failed | 请求主机名与证书不匹配，62 |
| untrusted-root.badssl.com | SSL verification failed | 链中自签根不受信，19 |

正常业务中的大 IPC 仍有失败。Speedometer 3.1 首轮到达结果页时，接收端对 76125 字节的共享内存调用 fstat 得到 EACCES，随后网页进程断连。失败回执及屏幕在 build/accept-final-d8ecca134-device/speedometer-0045。正式普通包在打开新标签时也遇到相同错误（85528 字节），见 build/accept-0045-device/normal-tabs/browser-startup.log。该 Speedometer 样本无有效分数。

HAD-W32 通过无线 HDC 连接。系统报告 OpenHarmony 7.0.0.109，软件标识 HAD-W24 7.0.0.115(SP11C00E100R13P5)。正式安装和回归的证据目录为 build/accept-d8ecca134-device。

## 保活和静音

2026 年 11 月 25 日 13:52，设备转为电池供电，系统将熄屏超时切至原有的 15 分钟。期间停止真机测试。约 14:08 设备按电池策略熄屏，约 14:15 插电唤醒，最近熄屏时间从 23440592 更新为 70470075。14:16:53、14:21:55 两次独立回读相隔 301 秒，均为交流供电、AWAKE、ScreenOffTime=-1ms，Last Refresh 均为 70916094。按新基线恢复测试；该段断电期排除出性能采样。接电、空闲、亮度及前台的原始回读位于 `build/accept-closeout-11/plug-resume/`。14:22 的设备亮度为 20，自动亮度开启；本机 power-shell 的命令清单没有 display 子命令。

设置 → 系统 → 开发者选项从顶到底的重叠界面导出保存在 build/accept-9b0af880d-device/developer-{top,1,2,3,4,5}.json。该机型显示充电温度限制、USB 调试及无线调试等选项，未找到充电时保持唤醒开关。经确认，使用设置 → 电源和电池 → 屏幕与睡眠的交流供电项执行等价流程。

接通电源时闲置熄屏与睡眠原值均为永不，电池供电时分别为 15 分钟和 30 分钟。界面节点见 power/settings-before.json。无线连接时读到 pluggedType=1、AWAKE、ScreenOffTime=-1ms、Last Screen Off=23440592。原值已经满足保活需求。静置观察以 power/before.time 和 after.time 为界，比较两次 PowerManagerService 与 BatteryService 快照。验收关闭时另行回读原设置并记录前台。

音频、视频和双浏览器媒体基准须在媒体音量置零或系统静音并回读后运行，结束恢复原值。当前预检未播放媒体。

2026-11-25 03:21:36 至 03:36:36（香港时间），设备静置 15 分钟。前后均为 AWAKE、交流供电，最近熄屏时间均为 23440592。结束本次启动诊断时，重新从设置界面读取了四项策略。交流供电两项仍为永不，电池两项仍为 15、30 分钟。系统回读和界面导出在 power/close-{power.json,power.txt,battery.txt,windows.txt}。设置窗口已关闭，焦点回到桌面 SCBDesktop4（7）。接管前的系统浮层 SCBSystemMomentXPane（94）已经消失。此次没有播放音频、调整音量或改变电源策略。

## 普通包启动故障与修复验证

| 样本 | 欢迎页 | 证据及原因 |
| --- | --- | --- |
| 普通包 701e9731 | 0/2 | normal-first、normal-second 和 normal-second-dfx.log。网页进程在初始化 JS 控制台时崩溃。 |
| 仅调整 TLS 链接顺序 f8f228cb | 0/1 | shared-tls/startup 和 shared-tls/dfx.log。栈前进到创建 JS HostObject，两个 JS 运行时各自拥有堆基址。 |
| 按上游将 JS 运行时并入 LibWeb，a775761d | 1/1 | folded-js/startup/summary.json。欢迎页、窗口、服务进程和事件循环均就绪。6265 ms 为采集器轮询到就绪的上界。 |

启动修复提交为 fa0cf7e。覆盖安装前后的两份用户设置逐字节一致，原文件和回读位于 folded-js/settings-before 与 folded-js/startup/settings-after。这三组包均早于第三方库统一升级。正式双包十轮回归另行计数。

## 升级依赖后的正式构建

源码和依赖锁见 e5c72b9。空源码目录的 bootstrap 日志为 build/accept-final-d8ecca134-bootstrap.log。两个配置各用独立的空原生和 HAP 构建目录，复用的第三方前缀见 upstream-dependencies-d8ecca134.md。主机 ctest 实跑 process-regression、certificate-binding、touch-gestures、settings-geometry，4/4 通过，日志为 build/accept-final-d8ecca134-host.log。

| 包 | HAP SHA256 | arm64 库 |
| --- | --- | ---: |
| 普通 | 5801fd5108d51e9552de287bb9833e443c168f33f1b9457220e27081d6963229 | 98 |
| GPU | 690e90dfd36171b078aa7bbbb658179a0a3482dcde61609638c18f8c0a821698 | 100 |

两个包均通过 SDK 验签和库依赖检查。各自原生目录中的 152 个资源与 HAP 内资源逐字节相符，包括 PDF 查看器、worker 和传输模块。包内均只有一份 JS 运行时。证据位于 build/accept-final-d8ecca134-normal/verification 和 build/accept-final-d8ecca134-gpu/verification。用 bash scripts/verify-browser-release.sh 加上签名包路径、对应原生构建目录和新证据目录即可复核。

正式设备证据另存于 build/accept-final-d8ecca134-device。2026-11-25 04:01:18 至 04:16:18（香港时间）二次静置前后均为 AWAKE、交流供电、26°C，Last Screen Off 保持 23440592。power/settings.json 摘录四项电源策略。普通包覆盖安装的回执及安装前后两份相同的设置见 normal-install-verified。第一次安装脚本的只读预检误判了有尾随空格的供电字段，原输出留在 normal-install；修正解析后才执行安装。

## 双包启动与专项

| 正式包 | 欢迎页冷启动 | 启动日志中的 16000050 | 轮询到窗口就绪的中位数及范围 |
| --- | --- | ---: | --- |
| 普通 | 10/10 | 0 | 5713.5 ms，5364–6257 ms |
| GPU | 10/10 | 0 | 5635 ms，5556–6130 ms |

原始记录为 normal-startup、gpu-startup 各自的 summary.json 和十份 attempt 目录。窗口就绪时间是轮询上界。GPU 覆盖安装见 gpu-install。安装与冷启动前后两份设置均按字节核对一致。

JS 计算、两个 Wasm 陷阱及陷阱后的继续执行、Canvas 实色、渐变和重复图案像素检查均在两个包上通过。普通包未创建 WebGL 上下文。GPU 包的 WebGL 1/2 版本和着色语言版本均与预期一致，记录在 normal-pages-2 和 gpu-pages-screen。PDF.js 在两个包上都显示了单页样本 Hello PDF。初版父页面探针在查看器的独立来源上超时；gpu-pages 中的 SecurityError 和上游 DocumentLoading.cpp 的独立来源设置相符。最终 GPU 采集器从屏幕读取页数、正文，按下查看器的加号后再次读取，文本宽度从 229 增至 283 物理像素。证据为 gpu-pages-screen/pdf-viewer-check/viewer-screen。

GPU 包的单指与鼠标合成回退见 gpu-touch。一次点击新增两帧真实触摸，DOM 只收到一次点击。慢拖滚动 229 CSS 像素，选择长度为零，松手后位置不变；相同几何的快扫滚动 607 CSS 像素，产生 74 次惯性更新。长按收到一次 contextmenu；关闭触控手势后由 Qt 接管，touchFrames 为零，passedToQt 为一，点击仍然生效。用 python3 scripts/collect-touch-gestures.py --device 无线目标 --output-dir 新目录复跑。

第二轮 gpu-touch-multi 使用设备系统自带 uinput -T -m 同时移动两根手指。双指平移滚动成功，捏合产生 120 次缩放更新，visualViewport.scale 从 1.00 升至 2.50；惯性中轻点终止滚动且未触发点击。普通包使用独立屏幕采集器重新打开 PDF，正文宽度从 255 增至 296 像素，见 normal-pages-screen。普通包在 example.com 与 debug.kiwi.moe 的内容、四个 badssl 负例的证书验证拒绝均通过标题、进程和系统截图检查，详见 normal-https。GPU 包的同四个错误页均显示证书验证失败；首次 GPU 采集仍按旧版错误页标题判断就绪，原始记录见 gpu-https。

## 网页首次聚焦的输入法修复

含 0045 的普通和 GPU 发行包于 2026-11-25 04:59 香港时间完成独立全量构建及 SDK 验签。bootstrap 从空源码目录核对了 38 个补丁。两种配置各自核对 152 个资源、8367147 字节。主机实际运行 process-regression、certificate-binding、touch-gestures 和 settings-geometry，4/4 通过。见 build/accept-0045-bootstrap.log、build/accept-0045-host-ctest.log 和以下两个目录的 verify.log。

| 构建目录 | HAP SHA256 | arm64 库 |
| --- | --- | ---: |
| build/accept-0045-normal | 75a7df4c28ce016584113b2df403668b95a4966bb913629221b855ee6fb99b18 | 98 |
| build/accept-0045-gpu | 0c62dc1619be33fbc4332105caec4c5dfe47bfde858ce67521788bc91396850c | 100 |

每个目录下 verification/package.sha256 记录实际 HAP 路径。scripts/run-frozen-device-regression.sh 按普通包、GPU 包顺序执行覆盖安装、两份设置逐字节比较、十次冷启动、引擎和 PDF 专项、HTTPS、中文组合输入以及触控。该轮输出目录为 build/accept-0045-device；本节仅确认两份包的构建和主机验证。

普通包 5801fd51 冷启动后直接点击第一个网页输入框，在小艺输入法中输入 wo 和空格，DOM 得到拉丁字母及空格，组合事件为零。先在地址栏激活输入法，再回网页则可选词。证据见 ime/direct-run-id 对应回传，以及 ime/address-pinyin.jpeg 和 ime/reentry.jpeg。

鸿蒙 Qt 插件收到 ImQueryAll 时会刷新状态并提早返回；在首次聚焦后网页进程才通知编辑状态可用，此时需要明确刷新 ImEnabled 与光标信息才能让平台附着输入法。0045 在当前聚焦视图上发送具体查询。修复候选普通包 SHA256 为 0f875bff5c1fe96f6dddaccf393d037b92560a4b46185bda5959cf4f5aefd08d。冷启动首次输入 wo 得到“我”，第二框选择“你好嗷”再删一字得到“你好”，回第一框再输入“我”得到“我我”。三次 compositionstart、compositionupdate、compositionend 均回传，见 ime-0045/events.json；安装前后用户设置一致，见 ime-install-0045。前述双包启动和专项证据保留各自 HAP 哈希。
