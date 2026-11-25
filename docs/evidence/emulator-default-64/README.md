# 周期 PNG 关闭时的双包模拟器采样

API 26 项目二合一模拟器，目标为 `127.0.0.1:15285`。滚动和 Speedometer 3.1 三个子项分别在普通、GPU 两份最终签名包上运行。每格只传显式 URL 和 `--diagnostic-run-id`，并从正在运行的 Browser 回读 Loader。索引将 `periodicSnapshotsEnabled=false` 与该格的 URL、runId、前台 PID 和 HAP SHA-256 绑定。主机 OCR 使用模拟器系统截图。

滚动使用原始按钮的可信点击回执和第 30 至 210 帧间的 180 个间隔。八次迭代的单项 Speedometer 结果按各自页内开始和结束时间计量。两包各自的三类进程分别按存活 PID 录制，原始 perf 和逐样本 dump 在索引的对应目录。每格的 `window-samples.tsv` 仅收录页面区间内的原生采样记录，包含单调时钟时间、PID、TID、角色、指令地址和 SDK 提供的叶符号。

`sample-window.json` 保存 trace 的设备实时时钟同步锚点，依此将页面毫秒时间换算成单调时钟纳秒，再筛选 hiperf dump 中落在半开区间内的记录。两种采样使用同一单调时钟。十秒录制总样本量和页面区间样本量各自列出。首次并发录制有部分进程缓冲映射失败，原件在 `build/emulator-default-64/run-051814`。重采使用工具支持的 64 页缓冲。所有原始回执保留。

下表为各自页面窗口内 Browser / Compositor / WebContent 的样本数。横线表示该窗口缺少该角色的样本。索引保留各 PID 的附着结果、报错及整段采样计数。不同窗口分别解读。开启周期 PNG 的对照保存在同级 emulator-profile-64 目录。

| 负载 | 普通 051814 | 普通 052114 | GPU 051814 | GPU 052114 |
|---|---|---|---|---|
| 滚动 | 93/66/— | —/77/10 | —/70/6 | 89/63/— |
| SVG | 42/104/— | —/118/310 | 38/100/— | —/99/280 |
| NewsSite | —/70/190 | 48/84/— | —/66/213 | 56/85/203 |
| jQuery | —/75/241 | 67/95/— | 48/71/— | —/90/264 |

052441 在启动应用或负载前取消。最终交还时间为 2026-11-26 05:25:04（UTC+8）。八个实例已停止，三个监听列表及启动器列表均为空。两次实际测量结束时转发列表均为 [Empty]。

从项目根目录运行以下命令，可重新核对小包及本机大文件的 SHA-256。

~~~sh
python3 docs/evidence/emulator-profile-64/verify.py --directory docs/evidence/emulator-default-64 --full
~~~

在保留最终 HAP、项目模拟器辅助脚本、SDK、OCR 与锁定基准源树的原主机上，以下命令使用新的目录串行复跑八格。独占入口会核对模拟器身份和空闲状态。

~~~sh
work=$(mktemp -d build/repeat64-default.XXXXXX) && tar -xzf docs/evidence/emulator-default-64/raw.tar.gz -C "$work" build/emulator-default-64/owner.py build/emulator-default-64/capture.py && runner="$work/build/emulator-default-64" && touch "$runner/ready" && python3 -u "$runner/owner.py"
~~~
