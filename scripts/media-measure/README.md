# HAD-W32 静音媒体与应用首帧

在仓库根目录执行。离线验收只读已有证据，并在新临时目录编译 SDK 探针。

```sh
kit=scripts/media-measure
native=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/native
work=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 "$kit/verify.py" build/accept-final-d8ecca134-device
"$native/llvm/bin/aarch64-unknown-linux-ohos-clang" --sysroot="$native/sysroot" "$kit/audio-read.c" -lohaudio -o "$work/audio-read"
file "$work/audio-read"
```

历史音量快照的 Stream Volumes 给出 MUSIC 11，路由快照给出 SPEAKER、设备 ID 1、MUSIC 11。回放覆盖合成的零级、原值恢复和冲突拒绝；滚动轨迹仅作缓冲区到显示栅栏的回归样本。运行时探针使用 SDK 的 GetVolumeByUsage 和 IsMuteByUsage 读取 MUSIC。音量由操作者在系统面板调整。每轮启动前、播放前、结束后均重新读取同一输出路由。仅接受音量为零或 SDK 返回静音。原始音量与静音位分别保存；正常完成或采样异常时均进入恢复核验。主机断电、强制终止或 HDC 断线后，按本次 original.json 恢复，再用 SDK 和服务重新核对。

## 预约到独占设备后运行

脚本会依次停止并冷启动两个浏览器。选新端口、新结果目录和唯一远端探针路径；页面服务单独在前台运行。准备至少 15 秒、有音轨、可重复访问的同一视频，将其复制到新页面目录的 clip.mp4。下列命令使用同一个 work。HDC 为 SDK toolchains/hdc；DEVICE 为设备序列号，PORT 为本轮空闲端口。

```sh
mkdir "$work/pages" "$work/results"
cp "$kit/media.html" "$work/pages/"
cp "$MEDIA_FILE" "$work/pages/clip.mp4"
python3 scripts/serve-browser-acceptance.py --directory "$work/pages" --results-dir "$work/results" --port "$PORT"
```

在另一终端沿用相同变量。先从该版本 AudioPolicyService 帮助确认输出 Stream Volumes 与 Output local Devices 的两个只读参数，分别填入 POLICY_ARG 与 ROUTES_ARG。开始前确认端口没有既有映射。预检或解析失败会中止播放。

```sh
remote=/data/local/tmp/media-reader-$(uuidgen)
"$HDC" -t "$DEVICE" file send "$work/audio-read" "$remote"
"$HDC" -t "$DEVICE" shell chmod 700 "$remote"
"$HDC" -t "$DEVICE" rport "tcp:$PORT" "tcp:$PORT"
python3 "$kit/measure.py" --hdc "$HDC" --device "$DEVICE" --reader "$remote" --output "$work/run" --results "$work/results" --policy-arg="$POLICY_ARG" --routes-arg="$ROUTES_ARG" --page "http://127.0.0.1:$PORT/media.html" --source "http://127.0.0.1:$PORT/clip.mp4"
```

在主机出现播放提示后点击浏览器内按钮。两个浏览器使用同一视频 URL，每次页面及回传带独立 ID。完成后删除本轮远端探针、移除本轮转发并结束本轮前台页面服务。保留 work 下所有证据。

## 判读结果

- original.json、restored.json 和同名原始服务快照用于逐字段核对路由、设备 ID、音量和静音位。系统静音状态属于软件证据。
- first-frame.json 使用设备端紧邻 aa start 前的毫秒时间和 HiTrace 的 realtime_ts 同步点，以新 UI PID 的窗口或内容表面首次 AcquireBuffer、合成 vsync 和对应 PresentFence 等待结束计算耗时。起点包含 aa 调用开销，终点是系统呈现栅栏。无法关联首个缓冲时记录缺项。
- media.json 保存页面回报的真实 URL、媒体时间进度、总视频帧及掉帧增量。CPU 为同一播放区间约 4 秒内的进程 tick 增量占全设备 tick 增量的百分比，包含按 UID、名称与父子关系归属的进程；保留每 PID 值及原始计数。
- audio-callbacks.json 收录播放采样窗口内、可归属到浏览器进程的 HiTrace OnWriteData 事件。系统版本未开放该 tracepoint、独立音频进程身份无法归属时，保留原始 audio.trace，summary.json 列出缺项，退出状态为非零。网页播放进度与音量变化均不能证明系统写回调。
- 完整采集需两轮都有首帧、视频计数和可归属回调，并通过恢复核验。当前离线验收尚未覆盖 HAD-W32 上的 SDK 探针执行、系统面板操作与两浏览器实播。
