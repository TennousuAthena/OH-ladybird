# 最终签名双包的模拟器亮屏锁验收

2026-11-26，API 26 二合一模拟器 Ladybird_2in1_26，序列号 `127.0.0.1:15285`。构建修订 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。普通签名 HAP 的 SHA-256 为 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`，GPU 为 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`。真机由持机者另行验收。

| 包 | 真实窗口操作 | UI PID / 窗口 ID | 本窗活动 SCREEN 锁 |
|---|---|---|---|
| 普通 | 切标签、切回、关闭持锁页 | 6513 / 91 | 0 → 1 → 0 → 1 → 0 |
| 普通 | 最小化、唤回、从持锁页导航 | 24235 / 170 | 0 → 1 → 0 → 1 → 0 |
| GPU | 切标签、切回、关闭持锁页 | 15335 / 130 | 0 → 1 → 0 → 1 → 0 |
| GPU | 最小化、唤回、从持锁页导航 | 16229 / 134 | 0 → 1 → 0 → 1 → 0 |

五次锁表对应初始、申请后、隐藏后、回到原页并新申请、关页或导航后。网页事件同时记录同一 documentId 的旧 sentinel 在隐藏后收到 release，清理标志为 false。返回后页面发起新请求并取得不同的新 sentinel。关页前仍持有新锁，关页后原标签消失。导航场景还取得目的页的新 documentId 及来源文档回执。

完整原件根为 `build/verified-59-035018`。普通包最小化首轮的网页已释放并重新申请，导航按钮截图只识别到时钟，缺导航后的原表。表内该格采用 `normal/retry61/wake-minimize` 的完整独立复测；其余三格分别在两个包目录的 `wake-tabs` 或 `wake-minimize`。归档保留各轮安装哈希、启动报告、事件、五时点完整系统锁表与窗口表、收尾截图及转发表。

[归档原件](evidence/emulator-wake-62.tar.gz) 共 569,450 字节，SHA-256 为 `ff42b362ffecc338c16a6142371c3ec53bbee3c5e0978a75233643923c0c0b9a`。在仓库根目录运行以下命令可复核四行，仅读取主机文件。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-wake-62.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 scripts/window-acceptance/replay-emulator-wake-55.py "$d"
~~~
