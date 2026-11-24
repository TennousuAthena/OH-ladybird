# d8ecca134 上游与鸿蒙第三方依赖

按上游 vcpkg.json 的全部 overrides 逐项列出，包括平台条件和间接依赖。上游版本保留 vcpkg 的端口修订号。鸿蒙列采用交叉构建锁、安装前缀与 Qt 配置；未引入的上游端口单列。两种 HAP 均从空的引擎和打包目录构建，第三方工具链和依赖前缀单独复用。构建与真机结果见验收记录。

| 库 | 上游 | 鸿蒙构建版本 | 来源、差异和验证范围 |
| --- | --- | --- | --- |
| angle | chromium_7258#2 | chromium_7258 | 预构建 GLES/EGL 库用于 GPU 包，普通包只需编译头文件。 |
| brotli | 1.2.1#0 | 1.2.0 | 图像与网络前缀共用已编译库，升级需重建 FreeType 和 curl。 |
| cpptrace | 1.0.4#2 | 未单独引入 | 未启用上游 Linux/macOS/Windows 的崩溃栈后端。 |
| curl | 8.23.0#2 | 8.21.0 | 静态 curl 启用 HTTP/2、HTTP/3、WebSocket 和系统证书桥；现有选项及补丁尚未在 8.23 上验收。安装元数据为 8.21.0-DEV。 |
| dav1d | 1.5.4#0 | 1.5.3 | 同时链接进 AVIF 和媒体组件；需在同一前缀重建并验证两条解码路径。 |
| dbus | 1.16.4#0 | 未单独引入 | 鸿蒙 QPA 使用系统服务，未启用 D-Bus。 |
| dirent | 1.26#0 | 未单独引入 | Windows 专用兼容层。 |
| fast-float | 8.3.3#0 | 8.2.10 | 沿用固定头文件；新版本需验证 JS/DOM 数值边界。 |
| ffmpeg | 9.0.2#1 | 7.1.1 | 实际播放栈复用带 -ladybird 后缀的 7.1.1 共享库；9.x 需重做裁剪编解码器、封装格式和音频采样接口回归。当前保留软件播放基线。 |
| fontconfig | 2.17.1#2 | 2.17.1 | Qt 使用 OHOS additional-packages；Skia 构建关闭 Fontconfig。 |
| freetype | 2.13.3#0 | 2.13.3 | 移植锁定版本与上游源版本一致。 |
| harfbuzz | 10.2.0#0 | 10.2.0 | 移植锁定版本与上游源版本一致。 |
| icu | 78.3#4 | 78.3 | 移植锁定版本与上游源版本一致。 |
| libavif | 1.4.2#1 | 1.4.2 | 移植锁定版本与上游源版本一致。 |
| libdwarf | 2.3.3#0 | 未单独引入 | 上游桌面崩溃符号组件。 |
| libedit | 2024-08-08#1 | 未单独引入 | 未打包交互式命令行编辑器。 |
| libjpeg-turbo | 3.2.1#0 | 3.2.0 | 复用图像前缀；升级需重新链接并验证 JPEG 像素输出。 |
| libpng | 1.6.59#0 | 1.6.58 | 沿用图像前缀中已编译的库；升级需核验 APNG 特性与像素读回。 |
| libpsl | 0.23.3#1 | 0.21.5 | 随移植脚本固定 PSL 数据快照；升级须同时复验 cookie 域和公共后缀数据。 |
| libwebp | 1.6.0#3 | 1.6.0 | 移植锁定版本与上游源版本一致。 |
| llvm-libc | e54169423e7ee5d8b41c2f1b6f7a59000c901ee0#0 | e5416942 | 移植锁定版本与上游源版本一致。 |
| md4c | 0.5.3#0 | 0.5.3（Qt 内置源码） | Qt 6.12 源码内置版本。 |
| mimalloc | 2.2.7#1 | 2.2.7 | 移植锁定版本与上游源版本一致。 |
| mman | git-f5ff813#5 | 未单独引入 | Windows 专用映射兼容层。 |
| nghttp2 | 1.71.0#0 | 1.69.0 | 复用与当前 curl 一同构建的静态 HTTP/2 库；升级需和 curl 组合验证。 |
| openssl | 3.6.5#1 | 3.6.5 | 本轮从官方标签重新交叉构建；ngtcp2 与 curl 使用新 OpenSSL 构建目录。 |
| pdfjs | 6.5.438#0 | 未单独引入 | 尚无 PDF.js 资源打包证据，PDF 查看能力待补测。 |
| pthread | 3.0.0#2 | 未单独引入 | Windows 兼容包；OHOS 使用系统 pthread。 |
| qtbase | 6.11.3#1 | 6.12.0 | 鸿蒙 QPA 插件和主机生成工具成对使用 Qt 6.12.0。 |
| qtpositioning | 6.11.3#0 | 未单独引入 | 只编译 QtBase；鸿蒙定位权限须独立验收。 |
| qtserialport | 6.11.3#0 | 未单独引入 | 本移植未启用 QtSerialPort。 |
| qtsvg | 6.11.3#0 | 未单独引入 | QtSvg 模块未构建。 |
| sdl3 | 3.4.20#0 | 3.2.28 | 现有裁剪构建用于手柄和事件，禁用了图形、音频和 HIDAPI；新版本的设备驱动尚待验证。 |
| simdjson | 5.1.1#0 | 4.6.4 | CMake 要求本地 4.6.4 的精确版本；跨主版本升级需核验解析调用点。 |
| simdutf | 9.3.3#0 | 9.1.0 | 与 AK 同步构建；新版本待核验 UTF 转换接口和 Unicode 回归。 |
| skia | 148#0 | 148 | CPU 与 GLES 使用两个编译前缀。 |
| sparkle | 2.10.1#0 | 未单独引入 | macOS 更新框架。 |
| sqlite3 | 3.54.1#0 | 3.53.3 | HTTP 缓存、配置数据库依赖自有 amalgamation 交叉构建；升级须验证旧档案与缓存。 |
| tiff | 4.7.2#0 | 未单独引入 | 未在目标图像依赖清单中声明 libtiff。 |
| vcpkg-tool-meson | 1.9.0#10 | 1.12.1（主机） | 本机交叉依赖构建工具，版本由 bootstrap-image-dependencies.py 校验。 |
| vulkan | 2023-12-17#0 | 未单独引入 | 鸿蒙 GPU 后端使用 GLES。 |
| vulkan-headers | 1.4.363.0#0 | 未单独引入 | GLES 后端未使用此 vcpkg 头文件包。 |
| vulkan-memory-allocator | 3.5.0#0 | 未单独引入 | 未构建 Vulkan 后端。 |
| woff2 | 1.0.2#5 | 1.0.2 | 移植锁定版本与上游源版本一致。 |
| wuffs | 0.3.5#0 | 0.3.4 | 以源码编入图像解码器；新 amalgamation 待像素和错误输入回归。 |
| zlib | 1.4#0 | 1.3.1 | 图像、Qt 与 FFmpeg 的共享依赖，静态和动态版本须一起替换、复验。 |
| zmij | 1.2#1 | 1.2 | 移植锁定版本与上游源版本一致。 |

## 构建来源

Qt 主机工具和 OHOS Qt 库使用 qtbase 025bdad181de。同一套移植插件用于普通和 GPU 窗口。ICU 78.3、Skia 148、ANGLE chromium_7258、gfx-ohos、web-ohos 的媒体和数据库库均使用现有第三方前缀；引擎与 Qt 前端目标重新编译。OpenSSL 3.6.5 使用 c8bd5a571085，构建日志在 build/openssl-3.6.5-fresh.log。

另有未列在上游 overrides 中的网络与基础构建依赖：ngtcp2 1.25.0、nghttp3 1.18.0、zstd 1.5.7、libxml2 2.15.3、fmt 12.2.0、libtommath 1.3.0。

版本依据为 probes/core 和 probes/ak 下的依赖锁、scripts/bootstrap-*.{sh,py}、Qt 的 CMakeCache.txt、安装后的 pkg-config 文件和目标构建 CMakeCache.txt。静态库版本无法仅从 HAP 文件名判断。
