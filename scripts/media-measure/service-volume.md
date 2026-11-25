# HAD-W32 音频服务静音模式

两个入口都接受 `--volume-backend service`，使用 hidumper 回读当前输出路由及 MUSIC 的静音位。默认 SDK 后端使用设备上的读取器。两种后端都只用键码 22 切换静音。原已静音或音量为零时保持原值。持有设备的执行者从仓库根目录串行调用，每个输出目录须为新路径。

~~~sh
kit=scripts/media-measure
python3 "$kit/suite.py" --volume-backend service --device "$DEVICE" --samples "$samples" --output "$RUN/media"
python3 "$kit/quiet-browserbench.py" run --volume-backend service --device "$DEVICE" --output "$RUN/bench"
~~~

服务后端要求输出设备的 MUSIC 路由级数与数值流 1 的 volumeLevel 一致，命名 MUSIC 的 mute 与数值流 1 的 streamMuteStatus 也须一致。仅在两个静音位均为 1 时，允许命名 MUSIC 生效音量为 0、保存级数仍大于零。2026-11-25 15:24 的 HAD-W32 键 22 记录中，扬声器 ID 1 的保存级数始终为 11，命名 MUSIC 从 11 变为 0，两个静音位同时从 0 变为 1。15:26 的人工恢复及复核均回到原值。会话将保存级数记入 level，生效音量保留在 streamLevels.MUSIC。恢复仍核对完整流表、路由、设备身份和铃声模式。

普通退出或中断会尝试恢复。重试使用原输出目录，媒体矩阵若有未恢复的内层会话，先执行 current.json 中的 restore，再执行 recovery.json 中的 restore。浏览器基准的恢复入口从日志读取后端。

~~~sh
python3 -c 'import json,subprocess,sys; subprocess.run(json.load(open(sys.argv[1]))["restore"],check=True)' "$RUN/media/recovery.json"
python3 "$kit/quiet-browserbench.py" restore --output "$RUN/bench"
~~~

主机回放使用原始文件和模拟传输，同时覆盖原静音位为 0 和 1 的情形。

#36 的多输出回执仅用于归档。服务后端保存策略、路由和所有设备音量行，包括重复项。多输出还保存渲染流与第二次路由回读。只有唯一媒体渲染流的设备类型唯一对应最高优先输出，两次路由身份、集合及音量表一致时，才接受该快照。历史交还原件是分次读取的，能识别所分配的输出，不能证明期间持续发声或始终没有切换。

测量要求单一 SPEAKER。播放前和每个播放样本必须同时读到 MUSIC 已静音、数值流 1 已静音、命名 MUSIC 生效音量为零。保存的扬声器级数可非零。出现蓝牙时停止，不向蓝牙发音量键。静音条件或全表变化时中止该轮；安全恢复需要原路由、原可用集合和会话记录，缺证时保留恢复日志。暖进程 Speedometer 每一臂独立保存测量前后原表。播放采样之间的瞬时变化超出轮询观测范围。

仅主机复算 #33 的交还差异和 #36 拒绝路径（含播放期间模拟切换）：

~~~sh
python3 scripts/media-measure/verify-returned-routes.py build/acceptance-24-holder
~~~

~~~sh
python3 "$kit/verify-service.py" build/device-batch-media-normal-1/volume build/media-measure-0046-host-samples
~~~

复算上述真实读数时，在命令末尾增加 `--speed-volume build/had-fixed16.qkvvEaA5/19-before/speed-volume/volume`。该用例读取原始快照，在临时目录重建按键已生效但回执缺失的日志，并回放恢复和重复恢复。

官方 OpenHarmony multimedia_audio_framework 固定提交 c2e9f5b190a63f14017e42f8a496e2d965a32e52。内部枚举定义 STREAM_MUSIC = 1。SafeVolumeDump 对同一个 streamType 调用 GetStreamVolume 和 GetStreamMute，源码也使用 samplingAudioStreamTypeate 这一拼写。[枚举第 55 行](https://gitee.com/openharmony/multimedia_audio_framework/blob/c2e9f5b190a63f14017e42f8a496e2d965a32e52/interfaces/inner_api/native/audiocommon/include/audio_stream_info.h#L55) · [服务导出第 3278–3284 行](https://gitee.com/openharmony/multimedia_audio_framework/blob/c2e9f5b190a63f14017e42f8a496e2d965a32e52/services/audio_policy/server/domain/volume/src/audio_adapter_manager.cpp#L3278)
