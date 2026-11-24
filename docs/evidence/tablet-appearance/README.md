# 平板系统外观实测

2026-11-25，HarmonyOS 7.0.0.107、API 26、MatePad 模拟器，目标 127.0.0.1:15283。06:25:09 核对 Gauss 本轮释放记录，确认其他模拟器任务结束后启动平板。以下记录来自第二次完整切换。同一 Qt BrowserWindow，PID 5489、窗口 43、DPR 2，页面标题为“系统外观实测 - Ladybird”。

| 系统设置回读 | Qt 标签栏 RGB | Qt 地址栏 RGB | 网页 dark 查询 | 累计 change | 原始截图 |
|---|---|---|---|---:|---|
| [原始 Light](settings-original.json) | 220,219,224 | 234,234,234 | false | 0 | [浅色](original.jpeg) |
| [切换 Dark](settings-opposite.json) | 20,20,22 | 62,62,64 | true | 1 | [深色](opposite.jpeg) |
| [恢复 Light](settings-restored.json) | 220,219,224 | 234,234,234 | false | 2 | [恢复](restored.jpeg) |

通过系统 testhelper 改变外观；独立从系统“显示与亮度”页面的选中项回读。先抓取前台浏览器画面，再打开系统设置核对。工具栏取色为截图指定区域的通道中位数。网页以同一文档标识回传初始查询及两次变化事件，页面还以不同色块显示查询值和事件计数，供截图交叉核对。[窗口、取色矩形和网页回传](result.json) · [最后一次系统回读](settings-final.json)

复跑前先完成模拟器交接，只启动已安装适配包的 Ladybird 平板实例，使用 15283、英文系统设置及此 API 26 布局。在仓库根目录运行 `python3 scripts/tablet-appearance/run.py "build/tablet-appearance-$(date +%s)"`。需要 Python、Pillow 和本机 DevEco SDK。脚本使用临时回环 HTTP 服务及 HDC 反向转发，在 finally 中核对并恢复系统外观。本轮结束时转发表为空，平板已停止，DevEco 六个实例均回报已停止。
