# GPU 绘制与视频硬件解码调查

调查日期：2026 年 10 月 5 日。

后续实施：10 月 6 日已完成周期截图对照、WebGL 读回优化与本机系统解码能力查询；最新结果见 [第一阶段实施记录](performance-and-media-progress.md)。本文保留调查时的事实与方案。

范围：当前 OH Ladybird 工作区、固定 Ladybird 和 Qt 源码、API 26 本机 SDK，以及华为和 Skia 官方文档。本次只调查并整理方案，没有修改浏览器实现、构建新 HAP 或运行新的性能和硬解测试。

## 结论

**网页 GPU 加速值得推进，视频硬件解码也有可接入的系统接口。** 当前的普通网页绘制仍使用 CPU，已经实现的 WebGL 使用真实 GPU，但输出仍需读回 CPU 内存。视频部分使用 FFmpeg 软件解码，尚无鸿蒙硬解后端。

这台真机此前已经成功创建 WebGL 2 上下文，实际驱动报告 `ANGLE (HUAWEI, Maleoon 916, OpenGL ES 3.2)`，因此本项目调用 GPU 的基本可行性已有真机证据。该结果不能证明 Skia GPU 绘制、Vulkan 共享图像或视频硬解已经可用。

建议先建立性能基线并处理已有的额外开销，再接入普通网页 GPU 绘制与高效显示。视频先查设备实际解码能力，之后接入系统硬解，并尽量复用网页 GPU 显示通道。当前无法承诺具体提速倍数、帧率或 4K 视频能力。

## 当前代码中的事实

| 项目 | 已核对的情况 | 影响 |
| --- | --- | --- |
| 浏览器启动 | `probes/browser/main.cpp` 向原版前端传入 `--force-cpu-painting` | 普通页面强制使用 CPU 绘制 |
| Skia 构建 | `scripts/bootstrap-skia.py` 关闭 GL、Vulkan、Metal、Dawn 和 Graphite；`cmake/ohos-gfx-dependencies.cmake` 设置 `HAS_VULKAN=OFF` | 当前图形库没有可直接启用的 OHOS GPU 绘制后端 |
| 图形上下文 | 上游 `SkiaBackendContext::create_independent_gpu_backend()` 有 Metal、Direct3D 和 Vulkan 分支，没有 OHOS GLES 分支 | 删除 CPU 启动参数不足以完成 GPU 加速 |
| 页面显示 | Qt `WebContentView::paintEvent()` 将共享 bitmap 包装成 `QImage`，交给 `QPainter::drawImage()` | 当前页面输出仍走 CPU 可见位图路径 |
| WebGL 输出 | `OpenGLContext::present()` 在 OHOS 调用 `glFinish()`，随后读回像素 | CPU 等待 GPU 完成，画面再搬回内存 |
| WebGL 读回 | 当前函数每次分配 bitmap，按图像高度循环调用 `glReadPixels()`，最后再写入页面绘制表面 | 每次呈现有多次驱动调用、内存分配和像素搬运 |
| 窗口诊断 | 普通包也启动 5 秒定时器，在 Qt 线程中抓窗口、编码 PNG、保存报告 | 存在可能造成周期性停顿的诊断开销；耗时尚未测量 |
| 媒体后端 | `LibMedia/DecoderRegistry.cpp` 的 OHOS 路径只有内置 FFmpeg，未注册 OHOS AVCodec | 没有系统硬件解码集成 |
| 视频格式 | 当前 FFmpeg 配置启用 VP8、VP9、libdav1d AV1 等；H.264、HEVC 和 AAC 解码未启用 | 常见 H.264 加 AAC 的 MP4 还需要补齐格式支持 |
| 视频共享图像 | `LibMedia/VideoSurface` 的实际硬件表面和 IPC 实现只覆盖 macOS IOSurface | 鸿蒙硬解画面传到页面合成器需要新增平台适配 |

这里确认的是代码路径，不是性能占比。用户反馈的卡顿可能同时涉及页面绘制、布局、JavaScript、输入响应、帧调度和显示搬运。尚未采集耗时，不能把全部卡顿归因于其中某一项。

当前 WebGL 呈现可以简单理解为：

```text
GPU 画出 3D 图像
    ↓ 等待 GPU 完成并逐行读取像素
CPU 内存中的图像
    ↓ 与普通网页内容合成
Qt 显示页面
```

优化目标是让 GPU 绘制的页面和视频画面尽量保留在 GPU 可使用的图像中，减少上述等待和往返搬运。页面的 JavaScript 和布局计算仍有 CPU 工作，GPU 加速不保证解决所有响应问题。

## 网页 GPU 加速路线

### 先处理容易隔离的开销

以下是建议实施后做对照测量的项目，本次没有执行：

- 把周期性窗口 PNG 截图改为按需采集，或只在诊断模式启用；普通模式保留必要的错误记录。
- 复用 WebGL 读回缓冲区，调查整幅或批量读回替代逐行驱动调用；保留像素方向、WebGL 2 的读缓冲与打包状态语义。
- 测量绘制、IPC、窗口呈现、输入处理和截图各自耗时，检查是否重复绘制未变化区域。
- 核对参与热点代码的实际优化参数。原生引擎当前使用 `RelWithDebInfo`，不能简单认为换成名为 Release 的包就会解决卡顿。

这些改动范围较小，适合作为前置优化。整幅读回仍然是读回，不能替代最终的 GPU 图像共享；也不能直接删除 `glFinish()` 而不补充正确的同步机制。

### 让 Skia 负责 GPU 绘制

Skia 提供 GPU 绘制表面，但需要应用提供 GPU 上下文并负责其线程和生命周期。具体接口见 [Skia GPU 表面说明](https://skia.org/docs/user/api/skcanvas_creation/)。

| 路线 | 可复用的基础 | 新增工作 | 评估 |
| --- | --- | --- | --- |
| OpenGL ES 加 Skia Ganesh | 系统 EGL/GLES 和现有 ANGLE 已在真机跑通 | 打开 Skia GL 构建，新增 OHOS 图形上下文、函数加载、绘制表面、提交与状态管理 | 值得优先做小规模验证；当前上游没有现成的 OHOS GLES 上下文分支 |
| Vulkan 加 Skia Ganesh | 上游已有 Vulkan 图形上下文和 GPU 表面代码，SDK 提供 Vulkan | 补齐 Vulkan 与内存分配器依赖、设备初始化及 OHOS 图像共享和显示 | 有正式平台接口；本设备的实际扩展、驱动表现和互操作尚未验证 |

建议比较的是同一页面在两条路线中的实际结果。GLES 的优势是本项目已经验证了驱动调用；Vulkan 的优势是 Ladybird 有更多现成的 GPU 后端代码。不能仅凭这两个优势认定某一路线一定更快或工作量一定更小。

初期可以让 GPU 绘制后回填原有共享位图，保留现有显示通道。这适合检查文字、图片、裁剪和透明混合是否正确，也方便回退，但仍有每帧读回成本。应将它作为中间阶段，而不是最终性能目标。

### 减少图像读回并接通窗口显示

鸿蒙 NativeImage 可以消费图像队列，并把最新图像用于 OpenGL ES 外部纹理；对应生产端是 NativeWindow。见 [NativeImage 开发指导](https://developer.huawei.com/consumer/en/doc/harmonyos-guides-V14/native-image-guidelines-V14)。

Vulkan 的 `VK_OHOS_external_memory` 可以把 OHNativeBuffer 导入 GPU 图像，官方文档也覆盖视频解码输出的共享用途。见 [Vulkan 外部内存开发指导](https://developer.huawei.com/consumer/cn/doc/doccenter-references/api/vulkan-oh-external-memory-guidelines)。

因此，存在把页面或视频图像传给 GPU 显示端、减少整幅像素读回的路线。仍需解决：

- Compositor 与 Qt 窗口之间的原生图像传递，以及生产者和消费者的归属。
- 图像格式、行距、透明度、颜色空间、缩放和 DPI。
- 缓冲池、同步 fence、窗口 resize、前后台切换及图形上下文丢失。
- WebGL 与页面绘制使用的 EGL 上下文、纹理和驱动状态如何互操作。
- 页面截图和网页主动读取像素时的按需读回。

Linux 的 DRM dma-buf 与 OHNativeBuffer 不是相同的接口，不能直接打开现有 Linux 零拷贝代码。API 26 SDK 已有 NativeBuffer 的 `OHIPCParcel` 序列化接口和 NativeWindow 的 surface ID 接口，但当前 Ladybird 主要使用自己的 socket IPC，需要设计明确的适配方式，不能跨进程传裸指针。

Qt OHOS 插件另有 `io.qt.experimental.enableGlBackingStore` 实验选项。它可以作为窗口呈现的对照方案，但仅调整窗口后端不会自动把 Ladybird 的 CPU 页面绘制变成 GPU 绘制；它也不是已经完成的跨进程共享方案。

## 视频硬件解码路线

### 系统接口可用

API 26 SDK 包含原生 AVCodec 头文件及 `libnative_media_vdec.so`、`libnative_media_codecbase.so` 和 `libnative_media_core.so`。

可通过 `OH_AVCodec_GetCapabilityByCategory(..., false, HARDWARE)` 查找硬件解码器，再核对 `OH_AVCapability_IsHardware()`、格式、尺寸和帧率能力。应按返回的名称创建解码器，避免把框架自动选择的软件解码器误报成硬解。见 [获取编解码能力](https://developer.huawei.com/consumer/cn/doc/harmonyos-guides-V5/obtain-supported-codecs-V5)。

这里的硬件解码通常使用专门的视频解码单元，GPU 主要承担视频图像的合成和显示。这两项可以配合，也可以分别优化。

**尚未查询本机实际支持的硬解格式和规格。** H.264、HEVC、VP9、AV1，8 位或 10 位，以及 1080p 或 4K，均应以这台设备的查询和解码结果为准。此前 WebGL 测试不能证明这些视频能力。

### 两种接入方式

| 方式 | 工作路径 | 优点和代价 |
| --- | --- | --- |
| 硬解后取得内存中的帧 | 系统硬解输出缓冲区，再转换或复制到当前软件页面表面 | 比较容易接入现有显示路径；仍有颜色转换、内存搬运和 CPU 合成成本 |
| 硬解后直接交给 GPU 使用 | Surface 输出，经 NativeImage 或 NativeBuffer 进入 GPU 合成 | 性能目标更完整；需要图像共享、同步和资源生命周期适配 |

系统解码器可以通过 `OH_VideoDecoder_SetSurface()` 指定输出 NativeWindow，也提供播放呈现时间控制。见 [Surface 模式解码播放控制](https://developer.huawei.com/consumer/en/doc/harmonyos-guides/video-decoding-play-remote)。

建议在 Ladybird 的 `VideoDecoder` 和解码器注册表中增加 OHOS 后端，继续使用现有媒体解析、播放时钟和网页视频元素。直接交给独立系统播放器打开 URL，不能完整替代网页内部的视频裁剪、透明叠层、CSS 变换、控制和画布取帧行为。

接入时要覆盖输入输出队列、码流配置、时间戳、seek、flush、分辨率改变、播放结束及失败回退。零拷贝路径还需增加 OHOS 的 `VideoSurface`、共享协议和合成器图像导入。

常见 MP4 的音轨也需要处理。当前 AAC 未启用，可以调查系统音频解码后端或其他合适的软件后端；只实现 H.264 硬解不代表已有完整的带声音 MP4 播放。

现有 FFmpeg 可以保留作已支持格式的软件回退。但当前没有的 H.264、HEVC 或 AAC 软件解码不能被当成现成的回退路径，应分别查询系统软件能力或补齐相应支持。

### 多进程调用需要确认

现有真机验证发现独立 UID Compositor 无法创建 GPU 上下文，使用用户确认后的应用 UID 策略才成功。视频系统服务在 Native Child Process 中的调用条件也需要单独验证，不能推定与 EGL 完全相同。

方案应保留网页进程现有隔离。若媒体服务确需应用身份，可以研究独立的可信媒体服务或 broker，向网页提供受控的解码请求和图像结果；是否需要增加该服务，要由能力验证结果决定。

## 建议的实施顺序

| 阶段 | 要得到的结果 | 相对改动范围 |
| --- | --- | --- |
| 性能基线和设备能力查询 | 找到主要卡顿阶段，取得本机硬解格式和规格 | 较小，是后续选型依据 |
| 减少诊断和读回开销 | 比较按需截图、缓冲复用和批量读回的收益 | 较小到中等 |
| 普通网页 GPU 绘制 | 实际创建 Skia GPU 上下文，文字、图片、滚动、动画正确并有耗时对照 | 中等到较大 |
| GPU 图像共享和窗口呈现 | 减少正常显示的整幅读回，处理窗口和图像生命周期 | 较大，是完整链路改造 |
| 视频硬解接入 | 从已确认的格式开始，验证网页内播放、音画同步、拖动和异常回退 | 中等到较大，可复用前面的显示能力 |

为了尽早得到视频结果，可以在网页 GPU 改造前做独立硬解验证，或先接缓冲区输出版本。但最终追求低 CPU 占用和流畅高分辨率视频时，GPU 合成与显示仍很重要。

## 下一步应测什么

以下为建议验收内容，本次未执行：

- 对普通文字长页、图片页、连续滚动、Canvas2D 动画和已验证的 3D 网页分别记录输入延迟、帧时间分布、CPU 与内存；GPU 工具支持时增加 GPU 耗时。
- 比较相同包和页面在周期截图开启与关闭时的差异，确认是否有每 5 秒出现的卡顿。
- 区分网页绘制完成、提交到窗口和实际呈现。以前三分钟测试中的计时器与变动像素计数不等于屏幕 FPS。
- 在相同窗口尺寸、DPI 和设备状态下，比较 CPU、GPU 加读回以及 GPU 共享图像三种路径。
- 硬解先查询格式、profile、位深、尺寸和帧率能力，再用固定视频样本测试实际输出、丢帧、CPU 占用、seek、音画同步和回退；更高规格逐步扩展。
- 核对 GPU 和媒体接口在当前 NCP 身份下的创建、运行和退出行为。

可调查使用 [华为 Graphics Profiler](https://developer.huawei.com/consumer/cn/doc/tools-guides/graphic-usage-guide-0000001678525281) 观察 CPU、GPU 和帧时间；工具能否在当前主机、设备和多进程包上完整采集仍需确认。应用内分阶段计时可以补足工具未覆盖的链路。

## 代码和已有证据入口

- [浏览器启动与定时截图](../probes/browser/main.cpp)
- [Skia 构建选项](../scripts/bootstrap-skia.py)
- [图形依赖与 Vulkan 开关](../cmake/ohos-gfx-dependencies.cmake)
- [FFmpeg 构建选项](../scripts/bootstrap-web-dependencies.py)
- [WebGL GPU 与 CPU 表面补丁](../patches/ladybird/0025-ohos-angle-webgl-cpu-surface.patch)
- [已完成的 WebGL 真机验证](stage5-webgl-validation.md)

上游代码核对位置均位于 bootstrap 生成的 `.local/src/ladybird/`：`Libraries/LibGfx/SkiaBackendContext.cpp`、`Services/Compositor/BackingStoreManager.cpp`、`Services/Compositor/OpenGLContext.cpp`、`UI/Qt/WebContentView.cpp`、`Libraries/LibMedia/DecoderRegistry.cpp` 和 `Libraries/LibMedia/VideoSurface.cpp`。

当前生成的 FFmpeg 配置为 `.local/build/ffmpeg-ohos/config_components.h`，可核对已启用的解码器。此前真实 WebGL 2 驱动记录位于 `build/stage1/zhuoyuan-li-runtime/enabled-observed/browser-startup.log`。这些既有记录保留原样，本次没有更新它们。
