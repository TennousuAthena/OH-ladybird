# 性能优化与系统解码：第一阶段

开始日期：2026 年 10 月 5 日。真机对照：2026 年 10 月 6 日。

这是 [GPU 与视频硬件解码调查](gpu-and-video-acceleration-research.md) 后的实施记录。第一阶段建立真机对照数据，再采用有证据支持的优化。

## 当前进展

- 已实现固定滚动、Canvas 2D 和 WebGL 2 页面，应用启动后预热 15 秒，随后测量 30 秒；固定页面在第 7 秒导航，避开首次欢迎页初始化。
- 已实现两种对照模式：保留每 5 秒窗口 PNG 截图的 `baseline`；关闭周期截图的 `quiet`。
- 记录 Qt 主线程定时事件的延迟、窗口观察总耗时、周期截图耗时。事件延迟和 JavaScript 回调数都不能当作屏幕帧率。
- Compositor 分别记录 `glFinish()` 等待和 WebGL 读回／写入 CPU 绘制表面的耗时；每 5 秒汇总，最多 12 条，避免逐帧日志。这里测量 CPU 侧墙钟时间，不能当作 GPU 内部执行时间。
- 已实现系统媒体能力查询。分别查询软解和硬解、720p／1080p／2160p 的 30／60 帧声明、像素格式、profile，并尝试创建和销毁视频解码器。全部格式使用 SDK 导出的 MIME 常量。
- 已实现应用私有报告采集工具，核对当前运行 PID、测量模式、页面状态、原生服务来源及 PNG 完整性；每次运行使用新目录。
- 已应用 WebGL 整幅读回和缓冲复用：1024×768 画布每次呈现由 768 次读回调用改为 1 次；bitmap 与翻转行缓冲在 resize 时重建，其他帧复用。保留现有 `glFinish()`、framebuffer、read-buffer、PBO 和像素打包状态恢复。每个 1024×768 上下文保留约 3 MiB 的读回 bitmap 和一行翻转缓冲，resize 时替换，上下文销毁时释放。

诊断代码和原生 Compositor 已编译通过。10 月 6 日签名恢复：DevEco 中修复后的工程配置已同步至私有本地副本，命令行重新构建也通过。旧配置副本保留，口令未输出。基线、优化和正确性诊断包均通过签名、96 个原始 ELF 比对与 46 个资源检查。

**普通网页 GPU 绘制和系统视频解码尚未接入。能力查询也不等于成功播放视频。**

## 真机性能结果

设备：HUAWEI MateBook Pro，连接标识 `3BT0226106000273`，API 26。窗口逻辑尺寸 800×600，证据图像 1520×1140；WebGL 固定画布 1024×768。全部使用同一设备、相同固定页面和 30 秒测量区间。

### 周期截图造成的停顿

| 固定页面 | 保留截图：主线程最大延迟 | 关闭截图：主线程最大延迟 | 单次截图平均耗时 |
| --- | ---: | ---: | ---: |
| Canvas 2D 动画 | 143.015 ms | 4.505 ms | 133.731 ms |
| 长页面滚动 | 151.446 ms | 3.145 ms | 147.980 ms |

每个场景、每种模式各一轮。保留截图时 30 秒内采集 6 次；关闭时为 0 次。普通包默认关闭周期 PNG，仍保留错误及运行报告；需要截图可用 `--diagnostic-snapshots` 显式启动。上述数字来自固定页面对照，不能当作所有网站的响应保证。

### WebGL 画面读回

| 方式 | 第一轮平均耗时 | 第二轮平均耗时 | 按呈现次数加权平均 |
| --- | ---: | ---: | ---: |
| 逐行读回，每帧新建 bitmap | 8.642 ms | 9.024 ms | 8.829 ms |
| 整幅读回，复用缓冲 | 1.873 ms | 1.706 ms | 1.790 ms |

读回及写入 CPU 绘制表面这一步耗时降低约 **79.7%**。两种方式均关闭周期截图。原始方式汇总 2,499 次呈现调用，优化方式 2,911 次；这里的调用次数不是实际屏幕显示帧数。

`glFinish()` 等待仍保留，加权平均约 1.804 ms → 1.735 ms。优化前后差异主要来自读回阶段，不能据此宣称整个浏览器提速 80%。普通网页仍使用 CPU 绘制，WebGL 仍需 GPU 到 CPU 的像素传输。

共 8 轮性能采集，每轮 13 项检查通过。原始报告、PID、窗口图像、日志、采集结果保存于 `build/stage1/performance-runtime/baseline-v2/` 与 `optimized-v2/`。

第一轮诊断包曾因 `QLineEdit::setText()` 没有更新上游地址栏的实际编辑状态，停留在欢迎页；修正为 Qt 焦点与输入法提交事件后重新构建和采集。该轮未通过的证据保留在 `build/stage1/performance-runtime/canvas2d/baseline-01/`，没有纳入以上性能比较。

## 优化后的功能检查

WebGL 2：28 项功能全部 PASS；连续 180,010 ms，7,303 次变色像素检查，73 次 resize；采集器 17 项全部 PASS。优化前后固定 WebGL 2 页面截图已人工检查，渐变方向一致。

用户看到验证页的三角形闪烁属于预期动作：测试在两种蓝／青颜色之间逐轮切换，用实际中心像素核对每次变化。测试结束会恢复固定颜色。

WebGL 2 首次采集的 28 项页面检查已全部通过，但收集器末尾仍用旧 `org.ohladybird.qtprobe` 包名检查进程，导致 16／17 项通过。修正为传入的新包名后复采，17／17 通过；原始未通过收集记录保留于 `webgl2-regression-v2-final/`，通过记录位于 `webgl2-regression-v2-final-02/`。

WebGL 1：16 项功能全部 PASS；连续 180,004 ms，7,322 次变色像素检查，73 次 resize；采集器 17 项全部 PASS，记录位于 `webgl1-regression-v1-final/`。最终窗口截图已人工检查，页面显示全部项目通过、固定蓝色三角形。本轮未验证上下文丢失恢复或完整 WebGL 一致性。

已重新安装冻结的优化普通 v2 包，并以无诊断参数方式冷启动。当前 PID 为 61292，窗口为 `Welcome - Ladybird`；10 项启动检查通过，周期截图关闭，用户已确认开启的 WebGL 保持 saved／active 均为 true。证据位于 `ordinary-optimized-v2-default-final/`，安装记录为 `build/stage1/browser-performance-optimized-v2-restore-install.log`。

恢复期间曾带诊断截图打开 Zhuoyuan.li，12 项进程、服务和标题检查通过，但实际窗口仍显示 `Opening the desk…`。本轮没有重新确认该网站的完整 3D 场景，也没有把这些机械检查作为网站渲染或性能通过的依据。此前该站的渲染记录保留在历史目录。

普通包首次恢复启动时，远端 shell 移除了 JSON 启动参数中的引号，应用退出且留下旧报告；改用保留远端引号的参数后启动正常。[编译和打包说明](build-and-package.md) 已修正示例。采集仍需核对当前 PID，不能仅以 `aa start` 成功作为运行证据。

## 系统解码能力结果

以下来自优化 v2 包内的实际 SDK 常量查询，所有 MIME 都由系统导出的常量解析。旧版 VP8／VP9 的网页 MIME 拼写查询未用于判断设备能力。

| 格式 | 系统查询结果 | 实际完成的步骤 |
| --- | --- | --- |
| H.264 | 硬件 `OMX.hisi.video.decoder.avc`；另有软件解码器 | 两种解码器均创建和销毁成功 |
| H.265 / HEVC | 硬件 `OMX.hisi.video.decoder.hevc`；另有软件解码器 | 两种解码器均创建和销毁成功 |
| VP8、VP9、AV1 | 本轮系统 API 未返回对应硬件或软件能力 | 浏览器现有 FFmpeg／dav1d 后端不受此查询结果替代 |
| AAC 音频 | 系统返回软件解码器 | 查询完成，未创建音频实例或解码音频 |

H.264 与 HEVC 硬件解码器声明支持本轮查询的 720p／1080p／2160p，30 和 60 帧组合；像素格式为 NV12、NV21。这只是系统能力声明，本轮没有输入视频帧，不能声称已验证 4K60 播放。

证据：`build/stage1/performance-runtime/optimized-v2/webgl2/quiet-01/browser-media-capabilities.json`。解码器在浏览器应用 UID 内逐个创建、销毁，未同时持有多个实例。

## 冻结产物

| 用途 | HAP / SHA-256 |
| --- | --- |
| 修正导航后的逐行读回基线 | `browser-performance-baseline-v2-signed.hap` / `857a2480819e742658e5b94d75b669fc154ee24f644433225834b5940b2b866b` |
| 优化后的普通浏览器 | `browser-performance-optimized-v2-signed.hap` / `ac0af388c1255032400862f14854a9dcc5df7bdc54147f286e304bf82f9d63a0` |
| WebGL 2 正确性诊断 | `browser-performance-webgl2-regression-v2-signed.hap` / `caf3a3c2bdc26af705f1fe7adcbce9597a34c4281f2131475156dce1715099e9` |
| WebGL 1 正确性诊断 | `browser-performance-webgl1-regression-v1-signed.hap` / `abb6b63e4c3be0de4bf4400b8e3104fd150e813b7cc02b924d3f5f9d363b0f65` |

文件位于 `build/stage1/artifacts/`。对应 `*-build-evidence.json`、`*-inputs.json`、`*-elf-comparisons.json`、资源清单、签名验证和安装日志位于 `build/stage1/`。基线与优化普通包只有 `libCompositor.so` 和诊断入口 `libqt_widgets_probe.so` 不同，其余 94 个打包原生库相同。

第一阶段汇总证据：[browser-performance-phase1-acceptance.json](../build/stage1/browser-performance-phase1-acceptance.json)，包含 8 轮性能数据、WebGL 1／2 正确性、媒体能力、冻结产物及最终普通启动记录。原始未通过或未完成的记录保留，并说明排除原因。

## 复现方法

使用普通 WebGL 包的构建入口，诊断由启动参数选择：

```bash
bash scripts/build-browser.sh ohos-browser-webgl-shared
```

构建与本机签名配置见 [编译和打包说明](build-and-package.md)。当前浏览器使用 `moe.kiwi.ladybird`，此前 `org.ohladybird.qtprobe` 的探针记录属于另一个包。能力和设置需要按实际安装包核对。

签名成功后，先把 HAP、资源清单、原始 ELF 对比、签名验证和源码输入清单保存到唯一版本名，再用 `hdc install -r` 安装。不要覆盖此前冻结的包。以下命令会重新启动指定浏览器，不会卸载应用：

```bash
python3 scripts/collect-browser-performance.py \
  --device 3BT0226106000273 \
  --bundle moe.kiwi.ladybird \
  --mode baseline \
  --workload canvas2d \
  --hap /绝对路径/已冻结的签名包.hap \
  --output-dir build/stage1/performance-runtime/canvas2d/baseline-01
```

分别使用 `baseline`、`quiet` 两个模式；工作负载支持 `canvas2d`、`scroll`、`webgl2`。WebGL 2 测量要求用户已在该包内确认开启实验性 WebGL；工具不修改设置或代替用户确认。

建议复现时每个模式重复运行，并交换顺序，尽量保持窗口尺寸、前台状态、设备电源和温度条件一致。固定页面不访问外网，可减少下载和站点变化对结果的影响。

输出包含：

| 文件 | 用途 |
| --- | --- |
| `browser-performance-report.json` | 30 秒主线程延迟、观察与截图耗时 |
| `browser-media-capabilities.json` | 系统解码能力和创建／销毁结果 |
| `browser-loader-report.json` | 当前浏览器 PID、页面与实验设置 |
| `browser-startup.log` | 此应用的启动、原生服务与 WebGL 汇总记录 |
| `browser-performance-window.png` | 测量结束后才采集的一次窗口图像 |
| `acceptance.json` | PID、时长、页面、服务、PNG 等核对及 HAP 来源 |

窗口截图在测量区间结束后获取，不计入 30 秒统计；元数据包含当前 PID，避免沿用旧截图。HAP 哈希由调用者指定的冻结文件计算，安装记录需另外保存。

WebGL 正确性复现可使用以下专用诊断包入口，不包含自动关闭、确认或修改用户设置的控件操作。需要此前由用户确认开启，再冷启动等待三分钟：

```bash
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --validate-webgl2-rendering
# WebGL 1：将参数改为 --validate-webgl1-rendering
```

## 结果边界

1. Qt 主线程顺畅，不保证 WebContent 的 JavaScript、布局或 Compositor 的绘制顺畅。
2. Native WebGL 汇总窗口与 Qt 测量区间并非严格对齐。采集工具跳过前两条预热汇总，并保留全部原始条目。
3. 创建硬件解码器成功，仍需验证配置、输入、输出、播放、音视频同步和错误恢复。
4. 能力声明支持某分辨率／帧率，不代表这台设备在当前视频内容与浏览器集成下能持续达到该性能。
5. 整幅读回可以减少驱动调用，仍然保留 GPU 到 CPU 的像素传输。它不构成普通网页 GPU 绘制或零拷贝显示。

## 下一步

第一阶段性能对照与 WebGL 1／2 正确性核对已完成，优化后的普通包已恢复到真机。

随后根据绘制与搬运的耗时决定 Skia GPU 表面及窗口图像共享的接入顺序。系统视频解码需要单独接入 Ladybird 媒体后端和视频表面，不能用能力查询或外部播放器替代。
