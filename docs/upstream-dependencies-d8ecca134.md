# d8ecca134 上游与鸿蒙第三方依赖

按上游 vcpkg.json 的全部 overrides 逐项列出，包括平台条件和间接依赖。上游版本保留 vcpkg 的端口修订号。鸿蒙列采用交叉构建锁、安装前缀与 Qt 配置；未引入的上游端口单列。两种 HAP 均从空的引擎和打包目录构建，第三方工具链和依赖前缀单独复用。构建与真机结果见验收记录。

| 库 | 上游 | 鸿蒙构建版本 | 来源、差异和验证范围 |
| --- | --- | --- | --- |
| angle | chromium_7258#2 | chromium_7258 | 预构建 GLES/EGL 库用于 GPU 包，普通包只需编译头文件。 |
| brotli | 1.2.1#0 | 1.2.1 | 图像和网络依赖已重新交叉构建。 |
| cpptrace | 1.0.4#2 | 未单独引入 | 未启用上游 Linux/macOS/Windows 的崩溃栈后端。 |
| curl | 8.23.0#2 | 8.23.0 | 标签源码将安装版本标为 8.23.0-DEV，已以 OpenSSL 3.6.5 和新版 HTTP/2 库重新构建。 |
| dav1d | 1.5.4#0 | 1.5.4 | 已交叉构建并重建 AVIF 与 FFmpeg。 |
| dbus | 1.16.4#0 | 未单独引入 | 鸿蒙 QPA 使用系统服务，未启用 D-Bus。 |
| dirent | 1.26#0 | 未单独引入 | Windows 专用兼容层。 |
| fast-float | 8.3.3#0 | 8.3.3 | 提交已核对，头文件随新版 AK 编译。 |
| ffmpeg | 9.0.2#1 | 9.0.2 | 重建带 -ladybird 后缀的四个共享库。上游源码已含 libversion.sh 的解释器声明。网页播放和 OH_AVCodec 后端分别验收。 |
| fontconfig | 2.17.1#2 | 2.17.1 | Qt 使用 OHOS additional-packages；Skia 构建关闭 Fontconfig。 |
| freetype | 2.13.3#0 | 2.13.3 | 移植锁定版本与上游源版本一致。 |
| harfbuzz | 10.2.0#0 | 10.2.0 | 移植锁定版本与上游源版本一致。 |
| icu | 78.3#4 | 78.3 | 移植锁定版本与上游源版本一致。 |
| libavif | 1.4.2#1 | 1.4.2 | 移植锁定版本与上游源版本一致。 |
| libdwarf | 2.3.3#0 | 未单独引入 | 上游桌面崩溃符号组件。 |
| libedit | 2024-08-08#1 | 未单独引入 | 未打包交互式命令行编辑器。 |
| libjpeg-turbo | 3.2.1#0 | 3.2.1 | 鸿蒙交叉编译和安装完成，JPEG 显示待最终包实测。 |
| libpng | 1.6.59#0 | 1.6.59 | 已核验新版 APNG 补丁的上游 SHA512 并重新交叉编译。 |
| libpsl | 0.23.3#1 | 0.23.3 | 使用版本标签记录的公共后缀子模块 e1b8015c，与 ICU 重新构建。 |
| libwebp | 1.6.0#3 | 1.6.0 | 移植锁定版本与上游源版本一致。 |
| llvm-libc | e54169423e7ee5d8b41c2f1b6f7a59000c901ee0#0 | e5416942 | 移植锁定版本与上游源版本一致。 |
| md4c | 0.5.3#0 | 0.5.3（Qt 内置源码） | Qt 6.12 源码内置版本。 |
| mimalloc | 2.2.7#1 | 2.2.7 | 移植锁定版本与上游源版本一致。 |
| mman | git-f5ff813#5 | 未单独引入 | Windows 专用映射兼容层。 |
| nghttp2 | 1.71.0#0 | 1.71.0 | 已交叉构建并重建 curl。 |
| openssl | 3.6.5#1 | 3.6.5 | 本轮从官方标签重新交叉构建；ngtcp2 与 curl 使用新 OpenSSL 构建目录。 |
| pdfjs | 6.5.438#0 | 6.5.438 | 按冻结端口的散列校验发行包并应用查看器适配补丁。真机 PDF 渲染待测。 |
| pthread | 3.0.0#2 | 未单独引入 | Windows 兼容包；OHOS 使用系统 pthread。 |
| qtbase | 6.11.3#1 | 6.12.0 | 鸿蒙 QPA 插件和主机生成工具成对使用 Qt 6.12.0。 |
| qtpositioning | 6.11.3#0 | 未单独引入 | 只编译 QtBase；鸿蒙定位权限须独立验收。 |
| qtserialport | 6.11.3#0 | 未单独引入 | 本移植未启用 QtSerialPort。 |
| qtsvg | 6.11.3#0 | 未单独引入 | QtSvg 模块未构建。 |
| sdl3 | 3.4.20#0 | 3.4.20 | 重新移植独立 OHOS 平台识别、虚拟手柄与 POSIX 线程适配，交叉编译通过。 |
| simdjson | 5.1.1#0 | 5.1.1 | 重新交叉构建，CMake 要求精确匹配 5.1.1。 |
| simdutf | 9.3.3#0 | 9.3.3 | 提交已核对，随 AK 编译。 |
| skia | 148#0 | 148 | CPU 与 GLES 使用两个编译前缀。 |
| sparkle | 2.10.1#0 | 未单独引入 | macOS 更新框架。 |
| sqlite3 | 3.54.1#0 | 3.54.1 | 校验发行包 SHA512 与三个 amalgamation 文件 SHA256，已重新构建。 |
| tiff | 4.7.2#0 | 未单独引入 | 未在目标图像依赖清单中声明 libtiff。 |
| vcpkg-tool-meson | 1.9.0#10 | 1.12.1（主机） | 本机交叉依赖构建工具，版本由 bootstrap-image-dependencies.py 校验。 |
| vulkan | 2023-12-17#0 | 未单独引入 | 鸿蒙 GPU 后端使用 GLES。 |
| vulkan-headers | 1.4.363.0#0 | 未单独引入 | GLES 后端未使用此 vcpkg 头文件包。 |
| vulkan-memory-allocator | 3.5.0#0 | 未单独引入 | 未构建 Vulkan 后端。 |
| woff2 | 1.0.2#5 | 1.0.2 | 移植锁定版本与上游源版本一致。 |
| wuffs | 0.3.5#0 | 0.3.5 | 更新 amalgamation 至目标图像前缀，随 LibImageDecoders 编译。 |
| zlib | 1.4#0 | 1.4 | 已重新交叉编译静态和动态库，HAP 使用无版本号的 SONAME。 |
| zmij | 1.2#1 | 1.2 | 移植锁定版本与上游源版本一致。 |

## 构建来源

Qt 主机工具和 OHOS Qt 库使用 qtbase 025bdad181de。两个包复用同一套 Qt 和 ICU 78.3。Skia 148 的 CPU 与 GLES 两个前缀使用新版图像依赖重新构建，GPU 包使用锁定的 ANGLE chromium_7258。OpenSSL 3.6.5 使用 c8bd5a571085，构建日志在 build/openssl-3.6.5-fresh.log。

另有未列在上游 overrides 中的网络与基础构建依赖：ngtcp2 1.25.0、nghttp3 1.18.0、zstd 1.5.7、libxml2 2.15.3、fmt 12.2.0、libtommath 1.3.0。

版本依据为 probes/core 和 probes/ak 下的依赖锁、scripts/bootstrap-*.{sh,py}、Qt 的 CMakeCache.txt、安装后的 pkg-config 文件和目标构建 CMakeCache.txt。静态库版本无法仅从 HAP 文件名判断。

升级日志见 build/d8ecca134-updated-{gfx,image,psl,network,curl-final,ffmpeg,js,sdl}.log。两种最终浏览器的独立构建记录在 build/accept-final-d8ecca134-{normal,gpu}/build.log。表中交叉构建和包内资源检查均不能证明真机播放或渲染。
