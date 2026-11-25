# 九例媒体采集排障

先在主机检查将要验收的签名包和三份 MP4。此命令不调用 HDC。

~~~sh
kit=scripts/media-measure
samples=build/media-measure-0046-host-samples
python3 "$kit/preflight.py" --samples "$samples" --hap "$HAP"
~~~

预检输出包摘要以及 liblagom-mediacodecs.so 中的 0046b 事件格式。与操作者的安装回执对照摘要。三个样本分别核对文件摘要、视频编码、AAC 轨、声道和采样率，再从第 4 秒解一秒 PCM，记录样点数和 RMS。has0046bEventFormat 为 false 时预检返回 1。该检查只验证主机输入，设备音频回调与设备视频出帧仍需各自的实测证据。

主代理独占设备时运行九例。输出目录须为新路径。每个编码依次采 Ladybird 关、开及系统浏览器；各轮供数使用本轮归档的 pages/media.html 和校验过的样本。

~~~sh
python3 "$kit/suite.py" --volume-backend service --device "$DEVICE" --samples "$samples" --output "$RUN/media-nine"
~~~

| 现象 | 首先查看 | 判定 |
| --- | --- | --- |
| 某轮非零 | results-summary.json 的 missing、轮次日志、volume-session.json | 首帧和前后台证据缺失会保留该轮失败并继续其它独立采样及后续轮次。静音身份、路由或恢复无法验证时保留恢复记录。 |
| 首帧缺失 | first-frame.json、startup.trace、tree.txt、startup.trace-error.txt | 需同一启动时钟、主 PID 的表面和呈现栅栏。单有页面 ready 不算首帧。 |
| 前后台失败 | seek.json、background-windows.txt、media.json、cpu.json | seek 回执内先保存稳态总帧和掉帧数。前后台失败后仍解析音频轨迹、读取解码器日志。没有回执的字段保持缺项。 |
| 无 OHVideoDecode 事件 | decoder.json 的 diagnostics.queries、hilog-x.txt、hilog-z.txt | 先查 hilog -x -T OHVideoDecode，需要时单独查 hilog -z 5000 -T OHVideoDecode。检查退出码与原始 stdout/stderr；设备即使以 0 返回选项错误也会记为 query-error。empty 仅描述该次查询的缓冲区，redacted 表示可见记录内有隐私占位。 |
| 有事件却没有可归属的出帧 | decoder.hilog、browser-startup.log、processes-start/end.txt | 用冷启动主 PID、NativeReady 的 MediaServer PID/UID、令牌验证和两次进程快照交叉核对；日志带 UID 时须与服务 UID 相等。UI UID 与服务 UID 可不同。只接受时间窗内同 PID、实例和解码器名的 open 与正输出计数。私密字段不能还原为 PID、解码器名或帧数。 |
| AV1 有画面 | decoder.json 的 producing、path、ohcodecOutputObserved | 0046 的 OHCodec 注册只覆盖 H.264 和 HEVC。AV1 开关两档均须记录实际出帧解码器。识别到 libdav1d 等软件输出可满足 AV1 播放对照，OHCodec 出帧保持 false。 |
| AAC 有样本但缺设备音频证据 | audio.trace、audio-callbacks.json | AAC 是输入轨。设备验收要有本轮浏览器进程树中、时钟对齐到稳态窗口的 OnWriteData。系统服务里的 AAC 解码计数不能充当视频输出帧。 |

0046b 在 FFmpegVideoDecoder::log_output 中调用 OH_LOG_Print(LOG_APP, LOG_INFO, 0, "OHVideoDecode", …)，事件字段显式标为 public。实际交付点是应用类 HiLog。browser-startup.log 保存启动身份与重定向的诊断输出；FFmpeg ohdec.c 的 av_log 另走 FFmpeg 日志路径。open 只证明打开成功，frame 在首个交付帧和每 120 个交付帧记录。0046 的 ohcodec 解码器在 MediaServer 注册。FFmpeg OH 后端按硬件类别查询 capability，allow_sw 默认关闭。系统浏览器走独立的 codec 服务双快照，按客户端 PID、实例、视频编码与增长的输出计数归属。

主机回归分别运行 verify.py 和 verify-flow.py（参数 build/accept-final-d8ecca134-device），以及 verify-service.py（参数 build/device-batch-media-normal-1/volume 和样本目录）。这些回放覆盖查询错误、隐私占位、不同服务 UID、错误 UID、软件回退、首帧与前后台失败及九轮调度；产物不计入设备硬解成绩。
