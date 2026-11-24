# HAD-W32 设置恢复回执

在项目根目录运行 `python3 scripts/collect-settings-restore.py --help`。采集器只读取主机文件，向标准输出写 JSON。只要一项不一致（fail）或缺少可解析的证据（unknown），退出码就是 1。全部通过时为 0。各项保留输入路径，便于与原导出复核。

## 一轮测试的输入

将同一台设备、同一次测试的原始导出放在同一证据根目录，或用命令行覆盖位置。按接管前、恢复后、最终熄屏的顺序留存快照。采集器无法从散落的主机文件验证导出时间和设备身份。

| 内容 | 默认路径及要求 |
| --- | --- |
| 型号 | `conditions.json` 中的 `model` 为 HAD-W32 |
| 电源 UI | `power/settings-before.json` 和 `power/close-power.json`。支持原始 UI 树或已有四行 value 摘录。交流熄屏、睡眠均为永不，电池分别为 15、30 分钟 |
| 前台 | `foreground-original.txt` 和 `power/close-windows.txt` 的 WindowManagerService 导出。默认核对前后焦点窗口名，记录两次窗口 ID。如接管前为临时系统浮层，事先约定交还桌面时可指定确切的 `--expected-window SCBDesktop4` |
| 最后熄屏 | `power/power-before.txt` 和 `power/close-power.txt` 的 PowerManagerService 导出。后者应在最后一次熄屏后读取；要有非亮屏电源状态，且 Last Screen Off 晚于起始熄屏记录及末次亮屏。仅系统时间戳不变的保活快照无法满足此项 |
| 两份设置 | `settings-before-normal/`、`settings-after-normal/` 下的 `browser-experimental.json` 和 `browser-performance-options.json`。比较原始字节数及 SHA-256。可用 `--settings-before`、`--settings-after` 指向已有导出目录，选测试前和全轮收尾时的副本 |
| 媒体 | 每个 `--media-dir` 指向现有媒体采集器的一次会话，读取 `original.json` 和 `restored.json`。分别核对 route、deviceId、level、muted；电平为零不能代替静音位。多轮请重复传入各轮目录 |
| 临时资源 | 给出本轮所有在 `/data/local/tmp` 创建的直接子项（含临时目录、媒体 reader）和测试 TCP 映射端口。对收尾时的完整目录名列表与转发列表逐项查找。未声明的资源不在回执覆盖范围内 |

设备持有人在原有清理流程之后保存资源列表。下面两行仅供实际验收时使用；先设好 `HDC`、`DEVICE` 和本轮证据目录 `RUN`。末行 READ_OK 区分成功的空列表与采集被中断；保留原始输出。

~~~bash
{ "$HDC" -t "$DEVICE" shell 'ls -1A /data/local/tmp' && echo READ_OK; } > "$RUN/close-tmp.txt"
{ "$HDC" -t "$DEVICE" fport ls && echo READ_OK; } > "$RUN/close-forwards.txt"
~~~

主机端用实际的 reader 文件名、端口和会话目录生成回执（多个临时资源或会话可重复给参数）。

~~~bash
python3 scripts/collect-settings-restore.py "$RUN" \
  --media-dir "$MEDIA_CASE" --temp-name "$READER_BASENAME" --port "$PORT" \
  > "$RUN/settings-restore-receipt.json"
~~~

## 回放历史导出

~~~bash
python3 scripts/collect-settings-restore.py build/accept-d8ecca134-device \
  --windows-before build/accept-foreground-original.txt --expected-window SCBDesktop4
~~~

这轮历史记录能验证型号、电源四项、回到桌面和两份设置文件。末次电源导出仍为 AWAKE，缺少临时资源清单和成对的 SDK 媒体恢复快照，预期退出码为 1。
