# OHOS 网页视频硬解与软解回退

本次主机验证使用 Ladybird `d8ecca134`、截至 0045 的平台补丁和 FFmpeg 9.0.2。新增补丁为 `patches/ladybird/0046-ohos-ffmpeg-video-decode.patch`。

## 播放路径

`PerformanceOptions.h` 从随包 FFmpeg 查询两个具名解码器。两者都存在时，现有“视频硬件解码”选项才可用。默认关闭，修改后完全退出并重启。BrowserProcessBridge 将启动时的选择转换为 MediaServer 的 `--ohcodec` 参数。关闭时使用原注册顺序，开启时将 OHCodec 注册在 MediaServer 视频解码器列表首位。媒体进程沿用原有身份和隔离策略。

网页视频仍经过解复用器和 `DecodedVideoProducer`。工厂从 avcC/hvcC 的 SPS 取得编码宽高，检查帧尺寸限制后打开 `h264_ohcodec` 或 `hevc_ohcodec`。FFmpeg 的 `ohdec.c` 查询硬件类别并按名称创建解码器。FFmpeg 自带的 Annex B 过滤器处理视频包。每包携带关键帧标志，微秒时间基确保 Ladybird 用作 PTS 的帧编号可往返，播放时间、时长和丢帧意图继续由原帧表管理。

输出采用 OH_AVBuffer 内存模式。NV12/NV21 按 AVFrame 行距拆成 U、V 两个色度平面，I420 复用已有复制路径，再交给 VideoFramePool。配置不适用或打开失败时，生产者对同一首帧继续尝试后续解码器。硬解送包、取帧、排空或输出格式失败时，生产者可从最近关键帧重新提交，并跳过失败的注册项。日志中的 `FFmpegVideoDecoder: opened` 给出实际打开的解码器，生产者另记录切换原因。

## 隔离构建

在项目根目录执行以下命令。普通依赖按项目基线准备，dav1d、zlib 等沿用已安装的目标依赖。新 FFmpeg 源码、构建树、安装前缀和日志都位于单独目录。

```sh
export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
work="$PWD/build/ohcodec-0046"
python3 scripts/bootstrap-web-dependencies.py --ohcodec-work-dir "$work"
```

用 `scripts/bootstrap-ladybird-source.sh` 对独立的 `LADYBIRD_SOURCE_DIR` 重放补丁。用项目原有 `probes/core` arm64/API 26 浏览器服务配置创建新的 CMake 构建目录，传入 `-DLADYBIRD_SOURCE_DIR=<该源码目录>` 和 `-DOHOS_FFMPEG_PREFIX=<work>/prefix`。其余 Web 依赖继续由 `OHOS_WEB_PREFIX` 指定。只构建媒体服务即可验证解码链路。

```sh
cmake --build "$work/cmake" --target MediaServer --parallel 8
```

集成测试包使用同次构建的浏览器启动器、LibWebView 和媒体组件。顶层 HAP 配置从 `OH_LADYBIRD_CORE_BUILD` 的 CMake 缓存读取 `OHOS_FFMPEG_PREFIX`，并从该前缀收集 avcodec、avformat、avutil、swresample 四个库。也可显式传入同一前缀。旧原生构建未记录该变量时，默认仍从项目的 `.local/web-ohos/lib` 收集。SDK 提供的 `libnative_media_*.so` 由系统加载。

## 验证范围

主机从新的 CMake 构建目录交叉编译并链接了 LibMediaCodecs、LibMedia 和 MediaServer，也分别交叉编译了配置开关所在的 Qt 启动器翻译单元和 BrowserProcessBridge。生成的 AArch64 ELF 中，MediaServer 引用 LibMedia 的硬解注册函数，LibMedia 引用 LibMediaCodecs 的 OHCodec 工厂，libavcodec-ladybird.so 的动态依赖含 native_media_vdec、native_media_codecbase 和 native_media_core。FFmpeg 注册表同时包含 H.264、HEVC 的软件及 OH 解码器。

硬解候选限于单个可解析 SPS 的 8 位 4:2:0 H.264/HEVC。10 位、多 SPS 或无法预取尺寸的配置交给后续解码器。运行中恢复依赖解复用器仍能取得关键帧及配置，已逐出数据的实时流可能无法恢复。这条路径有内存复制，AAC 和 Surface 零拷贝均在本次范围之外。主机验证覆盖编译、链接和依赖关系；硬件首帧、画面颜色、音画同步、拖动、故障回退耗时及子进程访问解码服务仍需设备实测。
