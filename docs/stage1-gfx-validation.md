# 阶段 1：LibGfx、压缩与 Skia

更新：2026-10-04。沿用[JS／GC 基线](stage1-js-validation.md)。

## 结论

**LibGfx／LibCompress／Skia CPU 真机基础测试 PASS；Gate B PENDING。**
完整上游 LibGfx 和 LibCompress 源文件列表及 `libgfx_rust` 已使用 OHOS ARM64 工具链编译，并从签名 HAP 加载。
Qt 窗口中的色带和动画 bitmap 由真正的 `Gfx::PainterSkia` 绘制，再由 Qt 显示。
本记录为 Gfx 切片的独立基线；后续[完整图片解码探针](stage1-image-validation.md)已通过。
当前应用仍为诊断探针；LibWeb、浏览器 UI、HTTPS 和正式 helper 服务待完成。
后续 [NCP 基线](stage3-child-validation.md) 已验证真实跨进程／跨 UID ShareableBitmap；本记录保留当时的同进程测量范围。

## 固定输入

Ladybird 提交仍为 `921bc80b58a0d0e016c4311480280122233f4cb8`，SDK API 26，Rust 1.98.1。
版本、官方仓库、提交和许可证在 `probes/core/gfx-dependencies.json` 中固定：

| 依赖 | 版本 |
|---|---|
| zlib／Brotli | 1.3.1／1.2.0 |
| libpng／libjpeg-turbo | 1.6.58／3.2.0 |
| FreeType／HarfBuzz／WOFF2 | 2.13.3／10.2.0／1.0.2 |
| Skia | 148，`e7c90ecca9444fe09598f1630ab7cee2c0ee027a` |
| GN | `b2afae122eeb6ce09c52d63f67dc53fc517dbdc8`；固定 macOS ARM64 二进制 SHA-256 |

压缩、字体与图片依赖使用 SDK Clang 15 构建 PIC；Skia 和 Ladybird 使用 Clang 21 前端及 SDK headers／linker／runtime。
Skia 的 OHOS GN 配置仅向目标 toolchain 注入 OHOS flags，保留宿主 toolchain 的原生 ABI。
所有动态库采用 OHOS `libc++_shared.so`，未版本化 SONAME，无 RPATH。
Qt 与 Ladybird 各自使用的静态 codec／FreeType／HarfBuzz 符号保持私有；Skia 的 skcms 等公开 API 仍导出。
许可证副本保存于 `build/stage1/licenses/`。

## 适配和范围

- OHOS 使用明确的 Skia 平台识别及通用 POSIX／stdio 后端；图形输出采用 CPU surface。
- PNG 的交叉预处理生成器补齐目标 triple；WOFF2 静态链接补齐 Brotli common。
- 采用固定 vcpkg 基线的 SkParagraph、pathops、SkString 和 skcms 导出补丁。
- OHOS typeface 数据加载使用真实 FreeType font manager。此 manager 从指定字体数据解码；系统 family 枚举和 fallback provider 仍待浏览器集成。
- 本次直接映射真机 `/system/fonts/HarmonyOS_Sans_SC.ttf`，未复制或重新分发设备字体。
- 构建真实 `LibMediaColor` CICP 序列化单元，供 Gfx 使用；完整 LibMedia 尚未构建。
- Skia CPU／文本、PNG／JPEG 已编译；WebP／AVIF／GIF 的完整 Ladybird 解码库、APNG 和媒体后端待后续接入。GPU 后端未启用。

## 真机检查

| 检查 | 结果 |
|---|---|
| 实际 LibCompress zlib／Brotli 中文 UTF-8 往返 | PASS |
| Skia CPU surface，红／绿／蓝 BGRA 像素 | PASS |
| 半透明红色覆盖白色后的实际像素 | PASS |
| LibGfx PNG 编码 → Skia PNG 解码 → 所有像素一致 | PASS |
| ShareableBitmap 的实际 FD 编码／解码、共享像素修改 | PASS，同主进程；跨 child 待验证 |
| 系统字体文件映射、FreeType 中文 glyph、HarfBuzz 排版 | PASS |
| 中文字形实际栅格像素 | PASS，检测到 245 个深色 ink pixels |
| 空指针、不足 backing size、错误 stride 拒绝 | PASS |
| Qt 持续显示 LibGfx bitmap；nativeRenderErrors | PASS，0 |
| Core／IPC／JS／Rust FFI 回归、报告 PID 和新鲜度 | PASS |
| 55 个 ARM64 共享库、依赖闭包、无 RPATH、SDK 签名 | PASS |
| 35 个项目／ICU／OpenSSL／Skia／zlib 库打包前后 ELF 关键段 | PASS |

窗口报告包含当前帧数、native frames、stride、DPR、尺寸和绘制错误计数。
本次初次采集为 1870 × 633 pixels、stride 7480、DPR 1.9，780 个 native frames，0 个错误。
这些用例不等于完整字体／图片格式一致性或长时稳定性验证。

## 产物与证据

- HAP：`build/stage1/artifacts/gfx-rust-smoke-signed.hap`，**118,052,283 字节**。
- SHA-256：`f4d7f4ae90987cb25379f9e269b91eb615277f27828cfa0a4b462a205936efc2`。
- 产物／静态／签名：`build/stage1/gfx-hap-artifact.json`、`gfx-hap-native-libraries.json`、`gfx-hap-signature-verify.log`。
- 真机报告：`build/stage1/gfx-runtime/`；原生阶段／断言：`gfx-native-stderr.log`。
- 构建：`gfx-*.log`、`skia-*.log` 及每个 vendor 的 configure／build／install 日志。
- 重复构建：`scripts/bootstrap-gfx-dependencies.py`、`scripts/bootstrap-skia.py`、`ohos-gfx-smoke` preset；命令见 [README](../README.md)。

下一步继续完整图片解码、LibWeb、浏览器资源／UI 和受平台管理的 helper。
