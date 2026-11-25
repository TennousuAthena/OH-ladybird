# 最终签名双包模拟器采样原件 · #64.1

2026-11-26，API 26 二合一模拟器，序列号 `127.0.0.1:15285`。普通 HAP 的 SHA-256 为 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`，GPU 为 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`。最终交还时间为 05:14:36（UTC+8），八个实例均停止，三个端口无监听，启动器和临时转发均为空。

`index.json` 的八个成功项各自记录完整包哈希、入口 URL、runId、原始结果、启动日志中的进程角色、实际选择的 PID、逐 PID 样本数与丢样数。零样本的存活进程也列在索引中。样本计数覆盖每次 10 秒的采样，页面测量起止另见原始回执。

| 负载 | 完整原件目录（仓库根目录下） | 完成判据 |
| --- | --- | --- |
| Speedometer 3.1 的 React-Stockcharts-SVG、NewsSite-Next、TodoMVC-jQuery | `build/emulator-profile-64/run-051030/{normal,gpu}/<子项>` | 每格只含选定子项，八次迭代均有原版 Sync/Async 步骤计时。页面启动桥在实际点击前等待采样就绪。 |
| 程序化滚动 | `build/emulator-profile-64/run-051314/{normal,gpu}/scroll` | 两包均点击了带本轮 run 后缀的原始按钮，页面回传 trusted=true，帧 30→210、位置 480→3360、180 个间隔。 |

滚动夹具为 `probes/browser/scroll-comparison.html`。送入浏览器的副本仅追加按钮几何、可见性和焦点回传，保留原页可信事件和每帧位置校验。原始及实发文件均入包。Speedometer 锁定资源树为 `f67a67ef89ac4fd2bd53febfabfc0a326951da4c`，各批 `source-audit.json` 记录资源哈希。启动桥与每格实发入口均已归档。

`raw.tar.gz` 收录原始页面 POST、PID 与进程表、安装回执、按钮坐标及截图、hiperf record/report 文本、hitrace 日志。大文件的路径、长度和 SHA-256 均在索引的 `files` 中，`archived=false` 对应主机上保留的原始 perf、trace、dump。首批诊断位于 `build/emulator-profile-64/run-050440`。原始滚动首次识别或进程钩选失败的记录保留在原目录。

从仓库根目录运行以下命令可离线核对归档和本机大文件。仅复核提交内容时省略 `--full`。需要 Python 3.11 或更新版本。

~~~sh
python3 docs/evidence/emulator-profile-64/verify.py --full
~~~

现场运行命令为 `python3 -u build/emulator-profile-64/owner.py`。八迭代批次在准备标记 `ready` 存在时启动；最后一批还使用 `scroll-only` 标记。归档含最后修正的采集入口、带包身份核验的独占启动器和逐格原始命令（见每个 hiperf report 的 cmdline）。在原项目主机上复跑全部八项，可从仓库根目录执行下面这一条命令。它使用全新的运行目录，依赖本机已有的正式 HAP、验签与安装身份记录、Speedometer 源树、OCR、SDK 以及该项目的模拟器辅助脚本。

~~~sh
work=$(mktemp -d build/repeat64.XXXXXX) && tar -xzf docs/evidence/emulator-profile-64/raw.tar.gz -C "$work" build/emulator-profile-64/owner.py build/emulator-profile-64/capture.py && runner="$work/build/emulator-profile-64" && touch "$runner/ready" && python3 -u "$runner/owner.py"
~~~
