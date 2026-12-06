# 网站问题：Mac 对照与移植修复（2026-12-01，HAD-W32）

[常用网站测试](site-sweep-1201.md)留下四个问题：12306 样式丢失、AAC 不能播放、京东/虎扑图片不显示、政府网快滑不滚动。
做法是先在这台 Mac 上用同一上游提交（d8ecca13）的 Ladybird 打开同样的页面：Mac 上也有的问题属于上游，不在移植范围内；
Mac 上正常的就是移植问题，需要修。结论是这四个问题都属于移植，三处修复已在真机上验证。

## Mac 对照

- 方法：WebDriver 驱动无窗口模式（capability `ladybird:headless`），或直接用 `--headless=screenshot`。京东会因为 WebDriver
  设置的 `navigator.webdriver` 弹出登录墙，京东和虎扑改用后一种方式截图。脚本在 `build/manual-1130/maccheck/`，结果在其中的 `out/`。
- **属于上游，不修**（Mac 上同样缺失或不支持）：Service Worker、View Transitions、WebCodecs、WebGPU、MediaRecorder、WebAuthn、EME；
  CSS 的 `text-emphasis`、`text-combine-upright`、`ruby-position`、`@starting-style`；MSE 不支持 MP3、FLAC、WAV、Vorbis。
- **属于移植**：12306 样式完整，AAC 可以播放，京东商品图和虎扑缩略图全部显示，政府网能正常滚动。

更正：上一份报告写的「MP3 不能播放」不准确。真机上 `canPlayType('audio/mpeg')` 返回 `maybe`，MP3 可以播放；
只有 MSE 不接受 MP3，而上游在 Mac 上也是如此。

## 1. 12306 样式丢失：OpenSSL 误判 CPU 支持 SVE2

- **现象**：网络进程（RequestServer）收到 SIGILL 后重启，正在加载的 CSS 随之丢失。修复前冷启动 5 次，5 次都崩溃，崩溃线程均为 `RequestServer`。
- **原因**：OpenSSL 在 musl/OHOS 上没有走 `getauxval`，而是执行一条指令、看是否触发 SIGILL 来探测 CPU 能力。真机的
  `AT_HWCAP=0xffffffff`（SVE，第 22 位已置位），`AT_HWCAP2=0xaf381`（SVE2 未置位），但探测结果认为支持 SVE2，
  于是选用了 SVE2 实现。出错的指令是 XAR（SVE2）。推测是大小核之间 SVE2 支持不一致：探测时恰好在有 SVE2 的核上，
  之后的加密运算被调度到没有 SVE2 的核上。
- **修复**：`patches/openssl/0002-ohos-cpu-features-from-hwcap.patch`，在 `crypto/armcap.c` 中加入 `__OHOS__` 分支，
  改为按系统给出的 HWCAP 判断（`OSSL_IMPLEMENT_GETAUXVAL`）。`scripts/bootstrap-openssl.sh` 会自动应用这个补丁。
- **验证**：修复后冷启动 5 次，0 次崩溃，12306 首页样式完整（`fix1201/runs/fix12306-*`，修复前为 `base12306-*`）。

## 2. AAC 不能播放：鸿蒙没有平台 AAC 解码器

- **原因**：上游的 AAC 解码在 macOS 上用 AudioToolbox，Windows 上用 Media Foundation，Linux 上用系统 FFmpeg。
  鸿蒙只有随包附带的 FFmpeg，原配置没有启用 aac 解码器；FFmpeg 的 ohcodec 也只支持 H.264/HEVC 视频。
- **修复**：`scripts/bootstrap-web-dependencies.py` 在 FFmpeg 的 `--enable-decoder=` 中加入 `aac`。
  `FFmpegAudioDecoder::capabilities` 会对 AAC 调用 `avcodec_find_decoder`，所以无需改 LibMedia。
- **验证**（`fix1201/mediacheck.py`，测试文件是 afconvert 生成的 2 秒 440 Hz 正弦波）：

  | 检查项 | 修复前（真机） | 修复后（真机） | Mac |
  |---|---|---|---|
  | `canPlayType` AAC-LC / HE-AAC | no / no | probably / probably | probably / probably |
  | `canPlayType` H.264+AAC | no | probably | probably |
  | MSE AAC-LC / HE-AAC | false / false | true / true | true / true |
  | `decodeAudioData`（m4a 与 ADTS） | Unable to decode | 440 Hz，双声道 | 440 Hz，双声道 |
  | 静音 `<audio>` 播放 1.5 秒 | error 3 | 播放到 1.5 秒 | 播放到约 1.5 秒 |

- **取舍**：这里用的是 FFmpeg 软件解码，没有用系统的硬件解码器。正式发布前需要确认 AAC 的专利许可；
  如果要避开这个问题，替代方案是在 LibMedia 中接入系统的 `OH_AudioCodec`。

## 3. 图片不显示、快滑不滚动：鸿蒙单条消息最多传 32 个描述符

京东商品区停在灰色占位、虎扑缩略图缺失、政府网快滑不滚动，三者原因相同。

- **定位**：用本地测试页一次放 N 张图（`maccheck/imgprobe.py`）。图片全部解码成功，但 16×16 的图在 33 张以内能画出，
  到 34 张就几乎全部画不出来（`out/img/cap*.json`）。在 TransportSocket 中加入系统日志的诊断包（`fix1201/build_diag2.py`）
  记录到 `send failed errno=22 bytes=2472 fds=72`。
- **原因**：WebContent 用 `register_image_frames` 一次向绘制进程登记最多 100 帧，每帧附带一个共享内存描述符。上游允许单次
  `sendmsg` 携带 128 个描述符（`Core::LocalSocket::MAX_TRANSFER_FDS`），超出部分再拆成多帧发送。鸿蒙内核在单次超过 32 个
  描述符时直接返回 EINVAL；C++ 的 `TransportSocket::transfer_data` 遇到 EPIPE 以外的错误就当作连接已关闭，
  于是到绘制进程的连接卡住：之后的图片和滚动帧都不再更新。
- **修复**：`patches/ladybird/0064-ohos-ipc-descriptor-batch.patch`
  - `LibCore/Socket.h`：鸿蒙上 `MAX_TRANSFER_FDS = 32`，超出的描述符按上游已有的方式拆成多帧发送。
  - `LibIPC/Rust/src/socket.rs`：Rust 端的同名常量在 `target_env = "ohos"` 时同样取 32。
  - `LibCore/Socket.cpp`：接收端遇到 `MSG_CTRUNC` 时关闭已收到的描述符并返回错误，
    不再等待一批永远不会到达的描述符（Rust 端原本就有这项检查）。
- **验证**：
  - imgprobe 的 34 张 16×16、80 张和 250 张 132×88、120 张 630×400 全部画出（`out/img/fixed2.json`）；
  - 虎扑、京东首页完整显示；政府网快滑能滚动；
  - 地址栏连续浏览多个站点，没有崩溃。

## 构建与安装包

增量构建脚本在 `build/manual-1130/fix1201/`：

- 在 l10n 多语言包的基础上，用 release58 冻结的 ninja/cargo 命令重编受影响的库：0064 涉及的 `liblagom-core`、`liblagom-ipc` 和 15 个 Rust 库；
  `build_ffmpeg.py` 重编 FFmpeg；`openssl-src/` 是打了补丁的 OpenSSL 3.6.5。
- 重编单个源文件时，要把冻结命令中的每个 `-I<冻结源码>/X` 映射到新源码树的同一路径（`with_tree_includes`）。只在前面加
  `-I <新源码树>` 时，`<LibCore/Socket.h>` 这类头文件仍会解析到冻结源码，第一次构建就因此没有生效（`fixed.json`）。
- 产物：
  - GPU 包：`fix1201/out/gpu/qixing-fix1201-signed.hap`，SHA-256 `81517e83a1f0b39fa17239c74a3a226da8eb84b16004dc98284bc52e4d20d92e`，已安装在 HAD-W32 上；
  - 普通包：`fix1201/out/normal/qixing-fix1201-signed.hap`，SHA-256 `1da8cca651dc861e5361ac3a7d7b20768b842205c336f703a9022e23c1610dfb`。

## 诊断工具与注意事项

- `maccheck/rdp.py PORT OUT [--url] [--wait] [--eval]`：Ladybird DevTools（Firefox 远程调试协议）的简易客户端，可以收集控制台
  消息和页面错误，并在页面中执行 JS。真机上先执行 `hdc fport tcp:PORT tcp:6000`；Mac 上启动时加 `--devtools=PORT`。
- 子进程的 stderr 默认不保存。打开 `OH_LADYBIRD_SERVICE_HILOG` 会多传一个描述符，导致绘制进程启动失败（16010008）。
  更稳妥的做法是在子进程中直接调用 `OH_LOG_Print`（链接 `-lhilog_ndk.z`）。
- 真机上不能运行自己编译的本地可执行文件（Permission denied），逐核心探测 SVE 的方案因此没有做。
- 截图前先发 Shift（`uitest uiInput keyEvent 2047`），否则拍到的可能是屏保。
