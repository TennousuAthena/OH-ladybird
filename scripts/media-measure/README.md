# HAD-W32 无人值守媒体验收

## JetStream 与 MotionMark 静音采集

主代理持有 HAD-W32 独占权后，在仓库根目录指定设备序列号和新的输出目录。

```sh
bench=scripts/media-measure/quiet-browserbench.py
python3 "$bench" run --device "$DEVICE" --output "$RUN/quiet-browserbench"
```

默认依次采 JetStream 2.2 与 MotionMark 1.2，每套五对，Ladybird 与系统浏览器交替先后。脚本校验本地 WebKit 套件的 Git tree，复用配对采集器的供电、保活、窗口与 OCR 检查；准备独立的回环服务与转发。每次启动和回传后分别读取 SDK 静音位与音频服务快照，核验位于计时窗口之外。单套或少量轮次可指定 `--suite JetStream2.2 --pairs 1`。五对起生成各套件的 `paired.json`，原始网页回传位于 `results/`。

正常退出和可捕获的中断均尝试停止本轮浏览器、恢复原音量并回收探针与端口。断线或强制终止时，保留原目录及设备独占权；连接恢复后执行同一入口的恢复命令。已完成恢复的目录可重复调用。顶层 `summary.json` 记录采集结果，`recovery.json` 的 `finished` 记录清理完成状态。

```sh
python3 "$bench" restore --output "$RUN/quiet-browserbench"
```

仅在主机验证采集和恢复流程可执行 `PYTHONDONTWRITEBYTECODE=1 python3 scripts/media-measure/verify-browserbench.py build/accept-final-d8ecca134-device`。回放使用锁定资源、实际 HTTP 收件与汇总逻辑，设备传输、OCR 和成绩使用测试回执，覆盖错配成绩、采集中断和恢复时断线。

## 媒体播放采集

从仓库根目录运行。主代理取得设备独占后，可用一条命令执行九轮，也可将静音和恢复作为两次独立调用。所有输出目录必须是新路径，恢复操作使用原会话路径。

## 已在本机准备的输入


```
kit=scripts/media-measure
samples=build/media-measure-0046-host-samples
ls "$samples"/{h264,hevc,av1}.mp4 "$samples"/{media.html,samples.json}
```

三段均为 640×360、30 fps、30 秒、8 位 YUV420P、每秒一个关键帧，含 48 kHz 的 440 Hz AAC 音轨。samples.json 保存 SHA-256 与 ffprobe 双轨元数据。生成器逐段完整解码视频和音轨。换工作区时执行下列命令，另选一个新目录即可重建样本。

```
python3 "$kit/samples.py" "$samples"
```

## 主机验收


```
export PYTHONDONTWRITEBYTECODE=1
python3 "$kit/verify.py" build/accept-final-d8ecca134-device
python3 "$kit/verify-flow.py" build/accept-final-d8ecca134-device
python3 "$kit/suite.py" --plan --device HOST-ONLY --samples "$samples" --output "$(mktemp -d)/plan"
python3 "$kit/host-playback.py" --samples "$samples" --output "$(mktemp -d)/host-playback"
```

最后一项需要带同步客户端的 Python websockets 包及本机 Chromium，可用 --chromium 指定程序。它用隔离配置与静音输出，真实点击页面并切换标签。本次实播的逐页回传见 build/media-measure-0046-host-playback/summary.json。三段均到达 16 秒，记录 hidden → visible 并在恢复后继续播放；稳态窗口的总帧/掉帧分别为 H.264 302/0、HEVC 302/0、AV1 300/0。设备采集的正反例通过模拟传输验证，历史滚动轨迹只用于回放首个缓冲区与栅栏的关联。

## 主代理执行九轮

设备需安装集成 含出帧日志的 0046 及单次硬解覆盖的调试包。主代理传入其独占的设备序列号。套件自行编译只读 ARM64 探针，选择空闲回环端口，建立唯一的远端探针路径与本轮端口映射，结束后回收。页面服务支持 HTTP Range，以同样的源文件供两个浏览器读取。

```
python3 "$kit/suite.py" --device "$DEVICE" --hap "$HAP" --volume-backend service --rounds 2 --samples "$samples" --output "$RUN/new-media-suite"
```

每个编码依次运行 Ladybird 关闭硬解、Ladybird 开启硬解、系统浏览器对照。启动参数使用 --performance-hardware-video=off/on，脚本以 run ID、UI PID、Requested、Active 和专用覆盖字段核对。完整 loader 报告保留 Saved 字段；本工具只使用单次覆盖。若系统服务名称无法唯一识别，可传 --codec-service 服务名或编号。默认使用 AudioPolicyService 的 -v、-d 只读输出；可用 --policy-arg=参数、--routes-arg=参数适配设备版本。快照必须同时包含当前 MUSIC、设备路由、各流状态和铃声模式才能放行。

正式对照时，持机者为每个已安装的最终签名包分别指定 HAP 文件和新的输出目录，核对安装回执与 preflight.json 的 SHA-256。上例每包跑两轮九例，第二轮反序。主机演练可在同一命令添加 --plan 并使用 --device HOST-ONLY，只生成包与样本预检、网页和矩阵。results-summary.json 每行记录实测解码器、稳态总帧与掉帧、进程树 CPU 占整机的百分比、可归属的音频写回调数和首帧毫秒数。只使用 status 为 0 且 missing 为空的轮次作完整对照；缺项须保留。真机恢复时核对 volume/volume-session.json 的 restored 状态。主机 Chromium 实播与设备共用仓库当前网页，可用 host-playback.py 独立检验 seek 和回到前台后的回执。

## 单独静音、恢复与断线重试

套件在整个九轮矩阵外层建立一个静音会话。每个子轮次仍重新核验。调用方已有专用探针时，可只使用下列入口。READER 是设备上已部署且可执行的本轮 audio-read，SDK 为本机 OpenHarmony SDK 根目录。

```
"$SDK/native/llvm/bin/aarch64-unknown-linux-ohos-clang" --sysroot="$SDK/native/sysroot" "$kit/audio-read.c" -lohaudio -o "$RUN/audio-read"
common=(--device "$DEVICE" --reader "$READER" --output "$RUN/volume" --policy-arg=-v --routes-arg=-d)
python3 "$kit/measure.py" mute "${common[@]}"
python3 "$kit/measure.py" restore "${common[@]}"
```

两种后端都只使用键码 22 切换静音。每一步先写会话日志，再发键，回读 MUSIC 音量、静音位与输出路由。已静音或音量为零时保持原态。恢复校验包含输出类型、设备 ID、原级数、原静音位、服务各流音量与静音位以及铃声模式。路由变化、回读不符、按键无进展或设备断线会阻止继续验收。

套件在首次发键前写入 recovery.json，其中 restore 是可直接执行的参数数组。普通异常、SIGINT、SIGTERM 会进入恢复路径；断电、强杀或断线时，同一设备可在原路由恢复后重试。恢复未验证时保留读取器。成功返回后可由主代理删除 recovery.json 中 reader 指向的本轮探针。独立 restore 可重复执行，已结束会话若发现用户后来改变了音量会拒绝覆盖。

```
python3 -c 'import json,subprocess,sys; subprocess.run(json.load(open(sys.argv[1]))["restore"],check=True)' "$RUN/new-media-suite/recovery.json"
```

## 设备证据与通过条件

- plan.json 和 results-summary.json 对应九轮计划与各轮退出码，每轮有独立目录、日志、两个浏览器各自的实际启动 URL、同源运行编号及原始回传。
- first-frame.json 保留冷启动前的设备时间、目标 UI PID 所属表面的首个 AcquireBuffer、合成 vsync 与匹配的 PresentFence。耗时包含 aa 启动开销，以栅栏等待结束为终点。
- media.json 保存稳态视频总帧与掉帧增量。CPU 值为播放中约 4 秒内已归属进程的 tick 增量占全机 tick 增量的百分比，同时保留每 PID、总值和原始计数。进程重启、进程集合变化或跨过 seek 边界使样本失效。
- decoder.json 在 Ladybird 下要求同一冷启动中经令牌验证的 MediaServer PID、HiLog 时间窗、相同实例 ID 的 open 及正输出帧数。保留所有产生输出的解码器以暴露回退。系统浏览器采两次活动 codec 服务 dump，同一 client PID、实例 ID、解码器名及增长的输出计数才形成证据。非 FFmpeg 的 AV1 后端或不同厂商的 dump 如没有这些字段，记录缺项。
- seek.json、窗口快照与网页可见性序列用于核对 16 秒落点、同一页面和进程的前后台切换，以及恢复后的媒体时间前进。音频保持网页端未静音，audio-callbacks.json 须包含稳态采样窗口内可归属的系统 OnWriteData 跟踪事件。
- 缺少首帧、实际解码器、视频计数、生命周期或音频回调时，轮次返回非零。异常原文写入轮次日志。主机证据不能代替 HAD-W32 的媒体键效果、设备解码器、CPU 或系统回调实测。

## 两浏览器冷启动对照

API 26 的 2in1 模拟器已完成五对交替冷启动。Ladybird 与系统浏览器的应用首帧中位数分别为 3289 ms 和 3585 ms，首个可信 DOM 点击回执的设备端处理时间中位数分别为 4562 ms 和 4341 ms。逐轮目录保留原始 HiTrace、RSTree（gzip 无损压缩）、启动回执和线程映射。[十次采集记录](../../docs/evidence/2in1-cold-start-titlebar/cold-start/summary.json)

从项目根目录运行以下命令。脚本对已安装的 Ladybird 和系统浏览器各执行五次进程冷启动，奇数轮先跑 Ladybird，偶数轮反序。每次先结束该浏览器并确认主 PID 消失，保留应用数据和缓存。每轮使用唯一的回环 URL，页面由主机临时 HTTP 服务及本次 HDC 反向转发提供。

```sh
python3 scripts/media-measure/cold-start.py --device "$DEVICE" --output-dir "$NEW_EVIDENCE_DIR"
```

首帧从设备执行 `aa start` 前的毫秒时间戳起算，复用 `measure.first_frame` 和 HiTrace 的 realtime 时钟同步点。只认当前主 PID 的应用表面首个 AcquireBuffer 和配对的 PresentFence 等待结束。结果表示首个应用缓冲区已呈现，网页首次绘制另需内容证据。模拟器以匿名线程输出时，采集器还会保存 RenderService 线程号到内核线程名的核对记录。

交互采集在收到页面 GET 后向目标 PID 的焦点窗口中心注入点击，直至页面回传本轮路径、目标按钮、`isTrusted` 和事件坐标。窗口标题不参与计时。 `domClickMs` 表示启动后首次观察到真实点击处理的时间，包含采样与输入注入延迟。页面可能更早已可响应；`firstInteractiveBoundsMs` 的下界取主机收到 GET 与启动命令返回之差（最低为零），上界取主机收到 DOM 回执与发送启动命令之差，两端均用主机单调时钟。时间戳矛盾、PID 改变、轨迹缺失或回执缺失的轮次不能计入成对性能统计。原始轨迹、窗口表面树与逐次结果位于指定证据目录。
