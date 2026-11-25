# 滚动候选的配对采集

在签名候选交付目录中运行 measure.py。直接使用源码入口时传入 --package-dir，指向含 normal.hap、gpu.hap 和相应 final-verification/comparison.json 的交付目录。安装、恢复和 timeline 用法保持原样。swipe 每次新建会话，第一行打印路径。普通包和 GPU 包分别采集。

~~~bash
D=build/scroll-candidate-ab.PHklJciU
python3 "$D/measure.py" swipe normal "$DEVICE"
python3 "$D/measure.py" swipe normal "$DEVICE" --session "$SESSION" --pair 02-refresh
python3 "$D/measure.py" swipe normal "$DEVICE" --session "$SESSION"
python3 "$D/measure.py" summary normal "$DEVICE" --session "$SESSION"
~~~

六个区组各含“仅刷新 / 双关”和“仅复制 / 双关”两对。奇数区组顺序为双关、刷新、复制、双关，偶数区组为双关、复制、刷新、双关。每个候选六次，双关十二次，每个 OFF 只服务一对。每臂采 Ladybird 和系统浏览器各一次。候选差值只用同一尝试内的 Ladybird 两臂。系统浏览器的 run ID、刷新档与数据保留作环境对照。

swipe-summary.json 按候选分别输出 intervalFps、fps、p50Ms、p95Ms。intervalFps 是滑动区间内呈现数除以区间时长，fps 根据匹配帧的首尾间隔计算。P50 与 P95 沿用每轮呈现栅栏间隔定义，P95 为排序后下标 floor(0.95×(n−1)) 的值。每项列出 OFF、ON 和逐对 ON−OFF、ON/OFF 的中位、最小、最大及对数。保留每对的原始指标、顺序和证据路径。每个候选收齐六对才发布该组统计；整个会话有缺对时返回状态 1。

首次失败继续其他配对。用 --pair 只补指定配对，省略该参数则补齐缺对；两臂重新采集，旧 attempt 保留。accepted.json 只在两臂完整并通过回读后原子写入。重算时重新核对原始摘要、PID、设置哈希、绘制开关和唯一 run ID。summary 只读已有采集证据并重新生成汇总，不需要设备在线。老六次启动的会话没有这套配对身份，须另开新会话。
