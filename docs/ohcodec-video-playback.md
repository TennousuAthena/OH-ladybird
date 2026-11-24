# OHOS 网页视频硬解与软解回退

本次主机验证使用 Ladybird `d8ecca134`、截至 0045 的平台补丁和 FFmpeg 9.0.2。新增补丁为 `patches/ladybird/0046-ohos-ffmpeg-video-decode.patch`。

## 播放路径

`PerformanceOptions.h` 从随包 FFmpeg 查询两个具名解码器。两者都存在时，现有“视频硬件解码”选项才可用。默认关闭，修改后完全退出并重启。BrowserProcessBridge 将启动时的选择转换为 MediaServer 的 `--ohcodec` 参数。关闭时使用原注册顺序，开启时将 OHCodec 注册在 MediaServer 视频解码器列表首位。媒体进程沿用原有身份和隔离策略。

网页视频仍经过解复用器和 `DecodedVideoProducer`。工厂从 avcC/hvcC 的 SPS 取得编码宽高，检查帧尺寸限制后打开 `h264_ohcodec` 或 `hevc_ohcodec`。FFmpeg 的 `ohdec.c` 查询硬件类别并按名称创建解码器。FFmpeg 自带的 Annex B 过滤器处理视频包。每包携带关键帧标志，微秒时间基确保 Ladybird 用作 PTS 的帧编号可往返，播放时间、时长和丢帧意图继续由原帧表管理。

输出采用 OH_AVBuffer 内存模式。NV12/NV21 按 AVFrame 行距拆成 U、V 两个色度平面，I420 复用已有复制路径，再交给 VideoFramePool。配置不适用或打开失败时，生产者对同一首帧继续尝试后续解码器。硬解送包、取帧、排空或输出格式失败时，生产者可从最近关键帧重新提交，并跳过失败的注册项。0046b 补丁将 FFmpeg 实例的实际 decoder 和出帧数写入 HiLog，生产者另记录切换原因。

## 默认构建与路径覆盖

在集成主题提交的项目根目录执行，先按项目基线准备 dav1d、zlib 等依赖。

~~~sh
export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
python3 scripts/bootstrap-web-dependencies.py --only ffmpeg
~~~

默认使用 `.local/src/ffmpeg`、`.local/build/ffmpeg-ohos`、`.local/web-ohos`。FFmpeg 9.0.2 使用 OHOS SDK API 26 交叉编译到 `aarch64-linux-ohos26.0.0`，生成带 `-ladybird` 后缀的共享库。完整 bootstrap 和单独重建 FFmpeg 使用同一个 configure，固定启用 `--enable-ohcodec`、H.264/HEVC 软件与 OH 解码器，以及两种 MP4 到 Annex B 过滤器。验证时在隔离工作树实跑了无目录覆盖的默认命令。

如需单独安装，以下命令只改变 FFmpeg 的工作路径。旧参数 `--ohcodec-work-dir` 仍可作为别名使用。

~~~sh
work="$PWD/build/ohcodec-0046"
python3 scripts/bootstrap-web-dependencies.py --only ffmpeg --ffmpeg-work-dir "$work"
~~~

用 `scripts/bootstrap-ladybird-source.sh` 对独立的 `LADYBIRD_SOURCE_DIR` 重放补丁。用项目原有 `probes/core` arm64/API 26 浏览器服务配置创建新的 CMake 构建目录，传入 `-DLADYBIRD_SOURCE_DIR=<该源码目录>` 和 `-DOHOS_FFMPEG_PREFIX=<work>/prefix`。其余 Web 依赖继续由 `OHOS_WEB_PREFIX` 指定。只构建媒体服务即可验证解码链路。

```sh
cmake --build "$work/cmake" --target MediaServer --parallel 8
```

集成测试包使用同次构建的浏览器启动器、LibWebView 和媒体组件。顶层 HAP 配置从 `OH_LADYBIRD_CORE_BUILD` 的 CMake 缓存读取 `OHOS_FFMPEG_PREFIX`，并从该前缀收集 avcodec、avformat、avutil、swresample 四个库。也可显式传入同一前缀。旧原生构建未记录该变量时，默认仍从项目的 `.local/web-ohos/lib` 收集。SDK 提供的 `libnative_media_*.so` 由系统加载。

## 同包冷启动取证

在两个主机终端中设置同一 `DEVICE`。每轮选择相同的 `mode`（先 on，再 off），保持相同 HAP、视频、播放时长及其他设置。用可直接访问的 HTTP(S) 测试页播放单视频轨 8 位 4:2:0 H.264 MP4，避免同时打开其他视频。以下命令留给设备验收人员执行。

终端一在启动应用前开始记录，播放结束后按 Ctrl-C，每轮独立保存。

~~~sh
mode=on
hdc -t "$DEVICE" shell hilog -T OHVideoDecode > "video-$mode.hilog"
~~~

终端二将 URL 替换为实际测试页（示例命令适用于无引号的简单 URL）。冷启动覆盖只影响本次进程，省略参数会沿用保存的设置。

~~~sh
mode=on
url=https://example.org/video-test.html
bundle=moe.kiwi.ladybird
hdc -t "$DEVICE" shell aa force-stop "$bundle"
args=$(printf '["--performance-hardware-video=%s","%s"]' "$mode" "$url")
hdc -t "$DEVICE" shell aa start -a QAbility -b "$bundle" -m entry --ps io.qt.appArgsJson "'$args'"
~~~

播放后、下一次启动前提取本轮 loader 报告。

~~~sh
hdc -t "$DEVICE" file recv -b "$bundle" /data/storage/el2/base/files/browser-loader-report.json "loader-$mode.json"
rg 'event=(open|frame|eof|close)' "video-$mode.hilog"
~~~

两轮均核对报告中的 `hardwareVideoDecodeCommandLineOverride` 和 `performanceOptionsSaved/Requested/Active` 对应字段。HiLog 可能包含历史消息，以本轮冷启动时间、MediaServer PID 和实例 `id` 关联记录。`decoded` 统计成功取出的 AVFrame，`output` 统计成功交给播放管线的 VideoFrame。首次输出、每满 120 个输出帧、EOF 和正常关闭时记录累计数，seek 不清零。强停可能没有 close，保留播放期间的 frame 记录。

on 轮以 `decoder=h264_ohcodec`（HEVC 为 `hevc_ohcodec`）且 `output>0` 确认硬解实际出帧。off 轮应看到 `h264` 或 `hevc` 且 `output>0`。硬解实例零输出、随后软件实例出帧应记为软解回退。单独的 open 记录或 loader 开关不能证明硬解出帧，实际画面与上屏流畅度另行观察。

## 验证范围

主机从新的 CMake 构建目录交叉编译并链接了 LibMediaCodecs、LibMedia 和 MediaServer，也分别交叉编译了配置开关所在的 Qt 启动器翻译单元和 BrowserProcessBridge。生成的 AArch64 ELF 中，MediaServer 引用 LibMedia 的硬解注册函数，LibMedia 引用 LibMediaCodecs 的 OHCodec 工厂，libavcodec-ladybird.so 的动态依赖含 native_media_vdec、native_media_codecbase 和 native_media_core。FFmpeg 注册表同时包含 H.264、HEVC 的软件及 OH 解码器。

硬解候选限于单个可解析 SPS 的 8 位 4:2:0 H.264/HEVC。10 位、多 SPS 或无法预取尺寸的配置交给后续解码器。运行中恢复依赖解复用器仍能取得关键帧及配置，已逐出数据的实时流可能无法恢复。这条路径有内存复制，AAC 和 Surface 零拷贝均在本次范围之外。主机验证覆盖编译、链接和依赖关系；硬件首帧、画面颜色、音画同步、拖动、故障回退耗时及子进程访问解码服务仍需设备实测。
