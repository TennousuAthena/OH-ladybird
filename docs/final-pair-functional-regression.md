# 最终普通包与 GPU 包功能回归

在仓库根目录使用 Python 3.11+、Pillow、DevEco SDK、Node、Xcode 命令行工具和已编译的 build/read-device-screenshot。两版均为没有 JIT ACL 的常规签名。PAIR 指向正式双包构建根目录，SOURCE 指向带 PDF 样本的对应上游源码，DEVICE 是持机人本轮提供的无线 IP:端口，CONDITIONS 是该目标本轮空闲、交流供电和保活记录。OUT 必须是新目录。

    python3 scripts/final-pair-regression.py run --pair "$PAIR" --source "$SOURCE" --device "$DEVICE" --conditions "$CONDITIONS" --output "$OUT"

入口先复制两份 signed HAP，逐份计算整包 SHA-256，与各预设的 qt-plugin.json 比对，再向指定目标覆盖安装。历史 HAP 可用于离线回放。正式运行要求目标已安装同一包名，已有两份可回读的有效 JSON 设置，GPU 测试沿用用户既有 WebGL 同意。安装时核对实时供电与 Last Screen Off。无线目标不会通过枚举选择。

每包执行十次冷启动，比较安装前后、启动前后和各专项结束时的 browser-experimental.json 与 browser-performance-options.json。专项包括 JIT、标题栏和窗口尺寸、上游 JS/WASM/Canvas/WebGL 与 PDF、可信 HTTPS 与证书拒绝、中文字体与图像像素、中文输入、触摸、标签导航、下载与选择文件、权限、窗口亮屏锁和定向内存压力。GPU 包另测 NativeImage 共享、GPU 失效恢复、WebGL2 实例化与渲染到纹理。主机输入关闭，各收集器使用显式目标。

**JIT 验收。** 两版都执行 libjs-jit-0052/accept.py run --ui-ocr。在本轮 PID 的前台窗口打开左上角菜单，识别并点击性能设置、JIT 控件和「确认开启」。脚本保存风险框、重启提示、保存配置及重启前后的父子进程报告。冷启动后重新进入设置，OCR 需同时读到请求开启、对应 WebContent PID、实际关闭及「网页进程缺少可执行内存权限」，并与该子进程 READY 的 acl-denied 相符。窗口布局或文字无法识别即失败。专项退出时恢复两份设置原字节，通过回执包含整包 SHA；若中断留下 session.json，可在同一目标使用以下恢复入口。

    python3 scripts/libjs-jit-0052/accept.py restore --device "$DEVICE" --output "$OUT/normal/jit"

GPU 包使用 gpu/jit。各版的采集日志与原始文件在对应子目录。summary.json 逐项绑定包 SHA 和状态。安装或设置完整性失败会阻断后续设备操作；独立功能失败会保留证据并继续。专用 SSID 代理、跨应用剪贴板、需确认音量的媒体矩阵及需先退出浏览器的系统外观单列待手工。正式入口退出码 1 表示失败，2 表示仍有待手工项，0 表示全部通过。历史回放退出码 0 仅表示选中的历史回执核对成功。

## 本次主机核查

    python3 scripts/final-pair-regression.py replay --pair build/device-batch-release --history build --output "$OUT"

对历史双包实物重算 SHA 后回放安装和启动，每包各两项通过。普通包为 25344c0a0b17890cdbc6ef4f4b0251ef4374278ad35da8d78c0bfdb9b0c645f0，GPU 包为 f3411f74505ca8b46e84eb0b630ab402befec4f48d0125e6be8b9f38359c1758。独立的历史 JIT 手工包为 9c1009cd0081855726c241d2346f759c030a54dfb725a35edb6b08e9503af73a，重启后父 PID 29602、WebContent PID 30464，实际关闭，原因为 acl-denied。最终双包需各自生成当前回执。

    python3 scripts/test-final-pair-regression.py
    JIT0052_MANUAL_EVIDENCE="$PWD/build/accept-closeout-11/jit0052-menu-install" python3 -m unittest discover -s scripts/libjs-jit-0052
    python3 scripts/libjs-jit-0052/accept.py replay-manual --output build/accept-closeout-11/jit0052-menu-install --hap build/jit15-loader.SnlqoGQF/0052-menu-ordinary-signed.hap

第一条用替身运行两版编排，验正常、功能失败、设置变化及 GPU 实包被替换。第二条覆盖恢复路径，并用历史真屏逐步回放无人值守点击与 OCR。第三条直接验签历史 HAP，重新识别历史截图并核对恢复文件。
