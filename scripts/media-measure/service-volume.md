# HAD-W32 音频服务静音模式

两个入口都接受 `--volume-backend service`，使用 hidumper 回读当前输出路由及 MUSIC 的静音位。默认 SDK 后端使用设备上的读取器。两种后端都只用键码 22 切换静音。原已静音或音量为零时保持原值。持有设备的执行者从仓库根目录串行调用，每个输出目录须为新路径。

~~~sh
kit=scripts/media-measure
python3 "$kit/suite.py" --volume-backend service --device "$DEVICE" --samples "$samples" --output "$RUN/media"
python3 "$kit/quiet-browserbench.py" run --volume-backend service --device "$DEVICE" --output "$RUN/bench"
~~~

开始播放或跑分前，当前输出的 MUSIC、命名流及数值流 1 的音量必须一致。音量大于零时，还须读到数值流 1 的静音位为 1。每次切换前保存状态，切换后回读。恢复核对所有命名流、数值流 level/mute、各设备流音量、输出身份和铃声模式。路由变化、服务字段缺失或其他流未复原时返回失败并保留日志。

普通退出或中断会尝试恢复。重试使用原输出目录，媒体矩阵若有未恢复的内层会话，先执行 current.json 中的 restore，再执行 recovery.json 中的 restore。浏览器基准的恢复入口从日志读取后端。

~~~sh
python3 -c 'import json,subprocess,sys; subprocess.run(json.load(open(sys.argv[1]))["restore"],check=True)' "$RUN/media/recovery.json"
python3 "$kit/quiet-browserbench.py" restore --output "$RUN/bench"
~~~

主机回放使用原始文件和模拟传输，同时覆盖原静音位为 0 和 1 的情形。

~~~sh
python3 "$kit/verify-service.py" build/device-batch-media-normal-1/volume build/media-measure-0046-host-samples
~~~

官方 OpenHarmony multimedia_audio_framework 固定提交 c2e9f5b190a63f14017e42f8a496e2d965a32e52。内部枚举定义 STREAM_MUSIC = 1。SafeVolumeDump 对同一个 streamType 调用 GetStreamVolume 和 GetStreamMute，源码也使用 samplingAudioStreamTypeate 这一拼写。[枚举第 55 行](https://gitee.com/openharmony/multimedia_audio_framework/blob/c2e9f5b190a63f14017e42f8a496e2d965a32e52/interfaces/inner_api/native/audiocommon/include/audio_stream_info.h#L55) · [服务导出第 3278–3284 行](https://gitee.com/openharmony/multimedia_audio_framework/blob/c2e9f5b190a63f14017e42f8a496e2d965a32e52/services/audio_policy/server/domain/volume/src/audio_adapter_manager.cpp#L3278)
