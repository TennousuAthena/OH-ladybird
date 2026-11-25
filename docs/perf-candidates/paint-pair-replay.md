# 绘制候选的主机离线复核

Avicenna 的采集器在每个 run 目录保存 plan.json、manifest.json、实际下发的网页和各臂目录。回放只读这些原件。需 Python 3 与 Pillow，从仓库根运行，将目录参数换成一次正式采集的根目录。

~~~sh
python3 docs/perf-candidates/replay-paint-pairs.py "$RUN_DIR" > paint-pair-report.json
~~~

按采集端约定，A 为正式普通包，B 的完整 SHA 取自本轮 manifest。脚本核对安装回执、逐臂包身份、唯一 runId、轮次顺序与实际页面时间。第 210 帧结束时 y 为 3360。截图前后页面须保持焦点、可见、视口、DPR 和可见正文行；两臂须有相同的窗口位置与尺寸、网页及正文物理矩形、屏幕尺寸和终点行位置。

- **像素**：从原始无损 endpoint.png 分别裁出完整网页视口和正文，按 RGBA 逐像素比较，报告差异像素数、占比、最大通道差、裁区内差异边界和双方像素哈希。完整网页视口保留页头的本轮 runId；正文区另与采集器保存的 endpoint-body.png 交叉核对。正文任一像素不同即返回非零。
- **呈现**：沿用 #64 入口从 samples.trace 重建本窗口 Surface → vsync → PresentFence 链，并与本臂 fence.json 比对。每臂记录窗内栅栏完成数、完成数除以窗长的 FPS，以及匹配帧相邻栅栏完成间隔的 P50/P95（ms）。
- **汇总**：保留每对顺序和原值，对 AB、BA 及全部十对分别给 A、B 和逐对 B−A 的中位数、最小值与最大值。配对回执缺失、几何不符、重复 runId 等保留错误，正式汇总留空。完整但有像素差异时保留测量值供诊断，报告注明正文不一致。单臂 pilot 单独使用，不进入十对。
