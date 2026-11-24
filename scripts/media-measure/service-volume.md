# HAD-W32 音频服务静音模式

两个入口都接受 `--volume-backend service`，自动使用逐级减音量。默认 `--volume-backend sdk` 保留原读取器和旧恢复日志的行为。服务模式只通过系统自带的 hidumper 读状态，改变音量仍使用已记录的媒体键。主代理持有设备独占权后从仓库根目录串行调用，每个输出目录须为新路径。

~~~sh
kit=scripts/media-measure
python3 "$kit/suite.py" --volume-backend service --device "$DEVICE" --samples "$samples" --output "$RUN/media"
python3 "$kit/quiet-browserbench.py" run --volume-backend service --device "$DEVICE" --output "$RUN/bench"
~~~

开始播放或跑分前，当前本地输出的 MUSIC、Stream Volumes 的 MUSIC、数值流 1 的 level 须同时为零。数值流 1 的 mute 单独读取，允许设备在零级报告 0 或 1。每次发键前持久化状态，发键后重新读取。恢复核对所有命名流、数值流 level/mute、各设备流音量（含重复 UNKNOWN）、输出身份和铃声模式。路由变化、服务格式不完整或其他流未复原时返回失败，保留日志。当前解析器按本轮 HAD-W32 表结构检查，固件改变字段或缩减流表时需要重新验证。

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
