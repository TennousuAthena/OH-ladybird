# 最终普通包与 GPU 包功能回归

在仓库根目录使用 Python 3.11+、Pillow、DevEco SDK、Node、Xcode 命令行工具和已编译的 build/read-device-screenshot。两版均为没有 JIT ACL 的常规签名。PAIR 指向正式双包构建根目录，SOURCE 指向带 PDF 样本的对应上游源码，DEVICE 是持机人本轮提供的无线 IP:端口，CONDITIONS 是该目标本轮空闲、交流供电和保活记录。OUT 必须是新目录。

    python3 scripts/final-pair-regression.py run --pair "$PAIR" --source "$SOURCE" --device "$DEVICE" --conditions "$CONDITIONS" --output "$OUT"

入口先复制两份 signed HAP，逐份计算整包 SHA-256，与各预设的 qt-plugin.json 比对，再向指定目标覆盖安装。历史 HAP 可用于离线回放。正式运行要求目标已安装同一包名，已有两份可回读的有效 JSON 设置，GPU 测试沿用用户既有 WebGL 同意。安装时核对实时供电与 Last Screen Off。无线目标不会通过枚举选择。

每包执行十次冷启动，比较安装前后、启动前后和各专项结束时的 browser-experimental.json 与 browser-performance-options.json。专项包括 JIT、标题栏和窗口尺寸、上游 JS/WASM/Canvas/WebGL 与 PDF、可信 HTTPS 与证书拒绝、中文字体与图像像素、中文输入、触摸、标签导航、下载与选择文件、权限、窗口亮屏锁和定向内存压力。GPU 包另测 NativeImage 共享、GPU 失效恢复、WebGL2 实例化与渲染到纹理。主机输入关闭，各收集器使用显式目标。

**JIT 验收。** 两版都执行 libjs-jit-0052/accept.py run --ui-ocr。在本轮 PID 的前台窗口打开左上角菜单，识别并点击性能设置、JIT 控件和「确认开启」。脚本保存风险框、重启提示、保存配置及重启前后的父子进程报告。冷启动后重新进入设置，OCR 需同时读到请求开启、对应 WebContent PID、实际关闭及「网页进程缺少可执行内存权限」，并与该子进程 READY 的 acl-denied 相符。窗口布局或文字无法识别即失败。专项退出时恢复两份设置原字节，通过回执包含整包 SHA；若中断留下 session.json，可在同一目标使用以下恢复入口。

    python3 scripts/libjs-jit-0052/accept.py restore --device "$DEVICE" --output "$OUT/normal/jit"

GPU 包使用 gpu/jit。各版的采集日志与原始文件在对应子目录。summary.json 逐项绑定包 SHA 和状态。安装或设置完整性失败会阻断后续设备操作。独立功能失败会保留证据并继续。历史回执中 media-volume 的“待手工”标签表示该次主回归没有运行媒体专项。本轮由持机者用 service 音量后端执行硬软解和 OHAudio 对照，记录并回读静音，播放结束后恢复并逐项核对全音量表。2in1 外观在浏览器退出后续跑。

以下四项需要专用环境或外设。

| 项目 | 人工操作及判定 |
| --- | --- |
| 系统代理 | 在可恢复的专用 SSID 设置测试代理，访问第一个唯一 URL，再清掉该网络的代理并访问第二个唯一 URL。比对代理、源站和页面的请求 ID，最后回读网络原配置。见[代理专项](system-proxy-0048-measurement.md)。 |
| 实体手柄 | 连接手柄，打开网页手柄测试页，逐个操作按键与轴。记录系统设备标识、网页连接事件和对应值，断开后核对网页断开事件。 |
| 实体触控板 | 在同一页用触控板滚动与捏合，核对页面位移、缩放和系统边缘手势，留存窗口尺寸和屏幕录制。 |
| 跨应用剪贴板 | 使用允许覆盖剪贴板的测试账户，在浏览器与另一应用之间双向复制带本轮标记的文本并核对。个人账户仅在能无损保存并恢复原剪贴板所有类型时执行。 |

## 2in1 外观续跑

主回归结束后，在同一台 HAD-W32 保存并正常退出 Ladybird，打开系统设置并留在前台。使用原回归证据目录 OUT 和同一无线目标 DEVICE。

    python3 scripts/final-pair-appearance.py "$OUT" --device "$DEVICE"

入口逐份核对原回归的 HAP、正式构建回执和安装前设置原件。普通包和 GPU 包依次覆盖安装，复用 tablet-appearance/had.py 测工具栏、菜单、设置页及同一网页的 matchMedia。每轮回读系统原始外观、原前台 PID 和窗口、浏览器已退出，以及两份浏览器设置原字节。结果写回 OUT/summary.json。尚在使用浏览器或系统设置未聚焦时返回 2，可以原命令续跑；恢复失败返回 1 并保留本次目录。必要时使用 had.py --had 同一目标 --recover --output 本次目录重试恢复，再运行专项。通过的版本会跳过。

## 最终双包的平板和手机复测

正式双包构建成功后，由模拟器验收负责人独占运行。PAIR 为 build-browser-release-pair.sh 的正式输出目录。核对 Gauss 本轮对两台或全部模拟器的释放交接；默认读取 build/tablet-appearance-coordination/gauss-ready.txt 的最新段落。沿用 API 26 的 Ladybird_Tablet_26 和 Ladybird_Phone_26 测试实例及其自动旋转配置，平板系统设置使用已有英文布局。在仓库根目录执行一次：

    python3 scripts/final-mobile-emulators.py run --pair "$PAIR" --output "build/final-mobile-$(date +%Y%m%d-%H%M%S)"

入口复制两包并核对各自 qt-plugin.json 的整包 SHA，检查独占锁、实例清单、启动进程和端口。先冷启动平板 15283，按普通/GPU 顺序验收，停止并回读后才启动手机 15281。HDC 仅定向本轮启动进程持有的回环端口，并回读设备型号和类型。使用保留数据的冷启动和覆盖安装，测试实例最终保留最后安装的包。

两台都测原方向、转 90 度和转回后的同一 PID 与焦点窗口，留存每阶段的截图、Qt 客户区、字号、DPR、安全边距和系统栏几何。平板另测两版的深浅色切换、网页事件和恢复。手机若缺少原生子进程，要求实际截图可读出原因、网页视图数为零，汇总明确标为「能力提示」。正常网页路径要求真实欢迎页和网页视图。证据在各设备/版本目录，summary.json 按包 SHA 记录，实例退出后的清单见各自 after.json。

只读主机回放可核对已有手机、平板两种方向的原件，并以替身核对 2in1 的等待、失败、恢复、续跑与四次模拟器调度：

    python3 scripts/final-mobile-emulators.py replay --output "build/mobile-replay-$(date +%s)" && python3 scripts/test-final-mobile-regression.py

## 本次主机核查

监督 #11、#19 的逐项入口、专项前提和一次离线复核见[双包覆盖表](final-coverage-11-19.md)。

    python3 scripts/final-pair-regression.py replay --pair build/device-batch-release --history build --output "$OUT"

对历史双包实物重算 SHA 后回放安装和启动，每包各两项通过。普通包为 25344c0a0b17890cdbc6ef4f4b0251ef4374278ad35da8d78c0bfdb9b0c645f0，GPU 包为 f3411f74505ca8b46e84eb0b630ab402befec4f48d0125e6be8b9f38359c1758。独立的历史 JIT 手工包为 9c1009cd0081855726c241d2346f759c030a54dfb725a35edb6b08e9503af73a，重启后父 PID 29602、WebContent PID 30464，实际关闭，原因为 acl-denied。最终双包需各自生成当前回执。

    python3 scripts/test-final-pair-regression.py
    JIT0052_MANUAL_EVIDENCE="$PWD/build/accept-closeout-11/jit0052-menu-install" python3 -m unittest discover -s scripts/libjs-jit-0052
    python3 scripts/libjs-jit-0052/accept.py replay-manual --output build/accept-closeout-11/jit0052-menu-install --hap build/jit15-loader.SnlqoGQF/0052-menu-ordinary-signed.hap

第一条用替身运行两版编排，验正常、功能失败、设置变化及 GPU 实包被替换。第二条覆盖恢复路径，并用历史真屏逐步回放无人值守点击与 OCR。第三条直接验签历史 HAP，重新识别历史截图并核对恢复文件。
