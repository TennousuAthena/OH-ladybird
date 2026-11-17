# Web 基础依赖与真机验证

更新：2026-10-05。固定 Ladybird 提交 `921bc80b58a0d0e016c4311480280122233f4cb8`，设备 HAD-W32、arm64、API 26；Qt 6.12 与此前记录相同。

## 完成范围

完整上游源码列表已编译为 OHOS shared libraries：LibDatabase、LibXML、LibTLS、LibHTTP、LibRequests、LibWasm、LibImageDecoderClient、LibMedia、LibMediaClient。IPC endpoint 使用上游 Python 生成器生成。Media 的 CICP 实现沿用独立 LibMediaColor，共享给 Gfx 和 Media，避免依赖循环。

这次运行在 UI 进程中的基础探针尚不是浏览器；服务客户端的编译不代表正式 RequestServer／ImageDecoder／MediaServer 子进程已经接通。完整 LibWeb、Browser UI、正式服务入口、应用 CA 来源与 OHAudio 后端仍待完成。Gate B／C／D 保持 PENDING。

## 固定依赖

来源提交、子模块、下载哈希和许可证在 [依赖锁定文件](../probes/core/web-dependencies.json)；构建入口为 [bootstrap 脚本](../scripts/bootstrap-web-dependencies.py)。

| 依赖 | 固定版本／构建 |
|---|---|
| SQLite | 3.53.3；官方 amalgamation SHA512 对照精确 vcpkg 版本；static PIC、线程、FTS3／4、RTree |
| libxml2 | 2.15.3；static PIC，真实 ICU 78.3 |
| zstd | 1.5.7；static PIC |
| nghttp2／nghttp3／ngtcp2 | 1.69.0／1.18.0／1.25.0；static PIC；nghttp3 的 sfparse 子模块单独固定；ngtcp2 使用实际 OpenSSL 3.6.3 QUIC 回调后端 |
| curl | 官方 `curl-8_21_0` tag 的固定提交；源码／运行时自报 **8.21.0-DEV**；static PIC，SSL／HTTP2／HTTP3／Brotli／zstd／PSL／WebSocket |
| SDL3 | 3.2.28；独立 OHOS 识别，POSIX 线程与真实虚拟 joystick／gamepad／events；Qt 负责窗口，Media 负责音频 |
| FFmpeg | 7.1.1；真实 ARM64 NEON、dav1d／zlib、pthread；四个 `-ladybird` shared libraries 与上游 symbol version nodes |
| HSTS preload | 固定 Chromium 提交的完整数据，10,534,637 字节；SHA256 和 BSD 许可证均固定；上游生成器处理，构建时不访问浮动 main |
| ANGLE | `chromium_7258` 的官方固定提交头文件已取得，供后续 LibWeb／合成命令编译；实际 GL 后端尚未移植 |

FFmpeg 编码器／解析器／demuxer 选择沿用 Ladybird overlay：VP8、VP9、dav1d AV1、Theora、Vorbis、Opus、FLAC、MP3 与 PCM 等；Ogg／MOV／FLAC／WAV。未声称完整媒体兼容或 H264／AAC 播放通过。

Vendor C 代码使用 SDK Clang 15；Ladybird C++23 使用 Clang 21 前端搭配相同 OHOS SDK 的 headers、linker、CRT 与共享 STL。没有宿主架构库进入 HAP。

## 补丁与复现检查

- curl：显式在 OHOS 启用 GNU/POSIX 扩展声明，解决真实 `mmsghdr`／`recvmmsg` 编译问题；保留 HTTP/3。
- SDL：独立 OHOS 平台；跳过 Linux evdev 探测与仅适用 Linux 的辅助源码；虚拟 joystick 不依赖 HIDAPI；OHOS 线程采用协作退出，避免 SDK libc 未提供的 pthread cancellation API。
- FFmpeg：独立 `target-os=ohos`、无版本 SONAME；应用上游 Ladybird 的 API 和 symbol version 补丁；宿主生成工具使用真正 macOS SDK。
- Ladybird：Wasm trap 文本转换函数移出 fault-recovery 条件，修复未启用 compiled fault recovery 时仍被引用的上游编译错误。
- 所有依赖重复 configure／build／install 通过；固定版本和补丁 reverse-check 通过；原生 ALL 构建最后报告 `ninja: no work to do`。

Wasm 本次使用上游解释器配置，Cranelift JIT 和 compiled fault recovery 未启用；没有用自制 stub 替代引擎。LibMedia 的完整代码已构建，但当前缺少 OHAudio 输出，尚未验收音频播放。

## 真机结果

新探针 [web.cpp](../probes/core/web.cpp) 与此前 Core／JS／Gfx／图片／NCP 回归共同执行，**24 项检查 PASS**，UI PID `25999`。

| 实测 | 结果 |
|---|---|
| SQLite | 按默认 WAL 选项创建应用私有数据库；参数绑定、中文写入、事务回滚、关闭后重开读取 PASS；测试文件清理 |
| XML／HTTP | 中文、实体、CDATA、DOM／listener、错误 XML 拒绝；Cookie Secure／HttpOnly／SameSite；HSTS header／固定 preload 命中与未命中 PASS |
| WebAssembly | 真实解析、验证、实例化及解释执行 `run(41) = 42`；截断模块拒绝 PASS |
| SDL | 实际平台名 HarmonyOS；虚拟 joystick 轴写入／读取 PASS；不代表物理手柄已接入 |
| 媒体 | LibMedia 时间区间合并／移除；FFmpeg 真实 WAV demux／PCM decode，128 帧、48 kHz、双声道，样本值核对 PASS |
| curl HTTPS | localhost TCP 与 OpenSSL TLSv1.3；启用证书链和主机名校验；HTTP 200、gzip 解码与 UTF-8 中文正文 PASS |
| curl 负例 | 错误主机名、不可信 CA 均返回 `CURLE_PEER_FAILED_VERIFICATION`（60），无正文 |
| LibTLS | 显式测试 CA，真实 connect／write／read；合法主机名成功，错误主机名拒绝 PASS |
| 原有回归 | C++／Rust、Core、IPC、JS、Gfx 持续绘制、图片解码、四次真实 NCP 的 UID／权限／共享 bitmap／退出／kill／crash／重启 PASS |

测试 CA 和 localhost leaf 仅用于这个受控探针；未安装为浏览器 trust store。TLS 客户端拒绝证书后，TLS1.3 服务端可能已经结束自己的 handshake：实测五次连接中服务端四次 handshake 成功、一次失败，但只服务了两次合法 HTTP 请求。拒绝验收以客户端实际错误和无正文为准。日志中的一次 LibTLS certificate verify failed 为刻意负例。

HTTP/2／HTTP/3、Brotli／zstd 的编译与运行时 feature bits 已核对；本次受控请求是 HTTP/1.1，尚未声称这些协议的 wire 请求通过。外网 DNS、应用系统 CA 与正式 RequestServer 请求路径待验证。

## 保存的产物和证据

- HAP：`build/stage1/artifacts/web-foundation-signed.hap`，**142,953,852 字节**。
- SHA256：`0135b7312ed9f658165ae240a86c3e8116f8e60b1c3b5beea69fbcb601936f3c`。
- SDK 签名验证 PASS；**73 个 ARM64 ELF 库**，依赖完整，无 RPATH／RUNPATH。
- **53 个库**的 `.text`／`.rodata`／动态符号／依赖／build-id 与打包产物逐节比较 PASS。
- 产物指纹：`build/stage1/web-hap-artifact.json`；静态检查：`web-hap-native-libraries.json`；签名：`web-hap-signature-verify.log`。
- 真机报告：`build/stage1/web-runtime/`；原生日志：`web-native-stderr.log`；测试资源指纹：`web-probe-fixtures.json`。
- 复现：`web-dependencies-repeat.log`、`web-ffmpeg-repeat.log`、`web-complete-build.log`；本地签名材料与口令保持忽略，不作为源码保存。

下一步继续完整 LibWeb／LibWebCommon／LibCompositing、Browser UI、正式 NCP 服务拓扑和真实测试网页。
