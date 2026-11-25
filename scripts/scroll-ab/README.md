# 滚动候选的配对采集

从当前工作树运行 measure.py。D 指向含 normal.hap、gpu.hap 和相应 final-verification/comparison.json 的签名包目录。CONDITIONS 为同设备空闲保活回执，正常接管可用 check-device-resume.py --scroll --current 读取一次；断电恢复使用两次相隔至少五分钟的回读。连续采集及恢复基础包可复用同一回执，见 docs/scroll-frame-identity.md。swipe 新建会话时第一行打印路径。普通包和 GPU 包分别采集。

~~~bash
M=scripts/scroll-ab/measure.py
python3 "$M" swipe normal "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS"
python3 "$M" swipe normal "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS" --session "$SESSION" --pair 02-refresh
python3 "$M" swipe normal "$DEVICE" --package-dir "$D" --conditions "$CONDITIONS" --session "$SESSION"
python3 "$M" summary normal "$DEVICE" --package-dir "$D" --session "$SESSION"
~~~

六个区组各含“仅刷新 / 双关”和“仅复制 / 双关”两对。奇数区组顺序为双关、刷新、复制、双关，偶数区组为双关、复制、刷新、双关。每个候选六次，双关十二次，每个 OFF 只服务一对。每臂采 Ladybird 和系统浏览器各一次。候选差值只用同一尝试内的 Ladybird 两臂。系统浏览器的 run ID、刷新档与数据保留作环境对照。

swipe-summary.json 按候选分别输出 intervalFps、fps、p50Ms、p95Ms。intervalFps 是滑动区间内呈现数除以区间时长，fps 根据匹配帧的首尾间隔计算。P50 与 P95 沿用每轮呈现栅栏间隔定义，P95 为排序后下标 floor(0.95×(n−1)) 的值。每项列出 OFF、ON 和逐对 ON−OFF、ON/OFF 的中位、最小、最大及对数。保留每对的原始指标、顺序和证据路径。每个候选收齐六对才发布该组统计；整个会话有缺对时返回状态 1。

首次失败继续其他配对。用 --pair 只补指定配对，省略该参数则补齐缺对；两臂重新采集，旧 attempt 保留。accepted.json 只在两臂完整并通过回读后原子写入。重算时重新核对原始摘要、PID、设置哈希、绘制开关和唯一 run ID。summary 只读已有采集证据并重新生成汇总，不需要设备在线。老六次启动的会话没有这套配对身份，须另开新会话。
