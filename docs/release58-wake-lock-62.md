# #62 最终双包系统亮屏锁回归

API 26 二合一模拟器四条场景均通过。下表的六列来自六次独立系统电源转储，1 表示该窗口有活动的 SCREEN 锁，0 表示该窗口的活动记录消失。最小化两轮切到桌面焦点 7；切标签两轮焦点一直留在原浏览器窗口。四轮均在同一 UI PID、同一窗口完成收尾。

| 配置与操作 | 最终签名 HAP SHA-256 | UI PID / WinId | 完整系统锁名 | 申请前 | 申请后 | 隐藏 | 返回重申 | 关页或导航前 | 关页或导航后 |
| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 普通 · 切标签、关页 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 6513 / 91 | `windowLock_91_166693` | 0 | 1 | 0 | 1 | 1 | 0 |
| 普通 · 最小化、导航（补采） | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 24235 / 170 | `windowLock_170_897211` | 0 | 1 | 0 | 1 | 1 | 0 |
| GPU · 切标签、关页 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 15335 / 130 | `windowLock_130_540660` | 0 | 1 | 0 | 1 | 1 | 0 |
| GPU · 最小化、导航 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 16229 / 134 | `windowLock_134_563129` | 0 | 1 | 0 | 1 | 1 | 0 |

## 页面与窗口的对应

原件根目录为 `build/verified-59-035018/`。各行的 `events.json` 与该目录 `loader.json` 使用同一 runId，初始 URL 含完整 runId。以下序号取自源文档，原件中从 1 起连续；四轮的旧对象均在 hidden、cleaning=false 时收到 release。返回后同一文档在 visible 时再次 request，取得新 sentinel，回报 oldReleased=true、newReleased=false、sameObject=false。

| 原件子目录 | runId / 源 documentId | 申请、隐藏、返回的页面回执 | 收尾的独立凭据 |
| --- | --- | --- | --- |
| `normal/wake-tabs/` | `dea1a1cd06a74ea6ab564c499483731d` / `97cdf792-2c82-437a-a367-20036d84250f` | #4 请求、#5 取得、#6 释放；切回后 #9 请求、#10 取得。 | #12 sample 仍持新锁。关闭后窗口 91 在前台，Probe Tab 消失，Peer Tab 留存，当前页为 about:welcome。 |
| `normal/retry61/wake-minimize/` | `70c309acd49a46318c428bff8990b77f` / `804054fb-b41a-4c30-a7f4-667f3c043881` | #2 请求、#3 取得、#4 释放；焦点从桌面回到 170 后 #7 请求、#8 取得。 | #10 navigate-held 仍持新锁。目标文档 `50ed962f-9830-463b-a14c-395fe9eea99d` 回报 destination-loaded，source 指向原文档，窗口 170 仍在前台。 |
| `gpu/wake-tabs/` | `ae4898fac9b6429faa97d81eb3cb44c7` / `16f97ac4-b480-43e7-90ae-68bc7c0979c9` | #4 请求、#5 取得、#6 释放；切回后 #9 请求、#10 取得。 | #12 sample 仍持新锁。关闭后窗口 130 在前台，Probe Tab 消失，Peer Tab 留存，当前页为 about:welcome。 |
| `gpu/wake-minimize/` | `71ae0368d3994351961b1bbc19deff5f` / `6a272f36-03dc-4d51-a55e-a80292834db1` | #2 请求、#3 取得、#4 释放；焦点从桌面回到 134 后 #7 请求、#8 取得。 | #10 navigate-held 仍持新锁。目标文档 `f4952cb7-c92a-4520-a9c4-d377d6d2f8a5` 回报 destination-loaded，source 指向原文档，窗口 134 仍在前台。 |

## 复核办法与首轮缺项

- **包身份。** 重新计算 `build/release58.WJ3dbzYU/pair/verified-pair.json` 所列两个签名 HAP 的整包 SHA-256，与各版 `identity.json`、每个场景 `install.json` 的哈希及成功安装路径逐项核对。
- **锁归属。** 分别读 `before`、`acquired`、`away`、`returned` 和 `before/after-close` 或 `before/after-navigation` 的 `*-power.txt`。匹配 type=SCREEN、完整窗口号及 state=1。活动行的代持者为系统 PID 1443、UID 20020012；应用 PID 取自 loader，再在同阶段 `*-windows.txt` 按 PID/WinId 联合确认窗口及焦点。每轮三次活动行复用同一个系统锁名；页面事件另证返回后取得新的 JS 对象。
- **隐藏与销毁。** 两条切标签记录在 `away.json` 均识别到 Peer marker。关页后的 `after-close.jpeg/json` 保留相邻页面，源标签已消失。两条最小化记录均在 away 窗口表见桌面获焦，returned 恢复原窗。销毁后的系统释放由锁表实证；网页能提供最后一次仍持锁的回执，导航另有新文档到达回执。
- **普通最小化首轮。** `normal/wake-minimize/` 对应 PID 7349、窗口 93，前五点为 0、1、0、1、1。导航按钮三次 OCR 均未命中，末次仅读到时间和日期，缺 destination-loaded 和 after-navigation 锁表，退出 1。表内普通最小化的六点全部来自补采窗口 170，未拼接首轮。
- **范围。** 本次仅在主机离线复核持有者留下的模拟器原件。上述结果证明窗口级 SCREEN 锁随网页生命周期变化；HAD-W32 的系统行为与物理屏幕长时亮度需要各自的现场证据。
