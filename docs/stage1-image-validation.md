# 阶段 1：完整图片解码库

更新：2026-10-05。沿用 [Gfx／Skia CPU 基线](stage1-gfx-validation.md)。

## 结论

**完整 LibImageDecoders 与 `libimagedecoders_rust` 编译、HAP 加载及真机基础测试 PASS；Gate B PENDING。**
PNG、BMP、JPEG、WebP、GIF、APNG、AVIF 和 JPEG XL 用例均调用真实上游 decoder。
Core／IPC／JS／Gfx 回归也通过。当前仍为诊断应用，LibWeb、Browser UI、实际 HTTPS 和正式 helper 服务待完成。
后续 [NCP 基线](stage3-child-validation.md) 已验证独立 UID、跨进程位图和生命周期；本记录的图片用例仍在主进程内运行。

## 输入、构建和适配

Ladybird、SDK、Rust 与既有基础库保持固定基线。新增依赖信息保存在 `probes/core/gfx-dependencies.json`：

| 依赖 | 版本／提交 |
|---|---|
| libwebp | 1.6.0／`4fa21912338357f89e4fd51cf2368325b59e9bd9` |
| libavif | 1.4.2／`c5240fc79fe5c2407e10afd35f5505ef6333ea49` |
| dav1d | 1.5.3／`b546257f770768b2c88258c533da38b91a06f737` |
| Wuffs C release | 0.3.4／`50869df0ea703b4f41b238bfe26aec6ec9c86889` |
| libpng APNG | 1.6.58 官方补丁；压缩文件 SHA-512 与固定 vcpkg 基线一致 |

- dav1d 使用明确 `system = 'ohos'` 的 Meson cross file、SDK Clang 15、PIC 静态库和实际 ARM64 汇编；主机编译器保持 macOS ABI。
- C99 下 OHOS POSIX API 声明需要 feature macro；仅把 OHOS 加入 dav1d 已有 `_GNU_SOURCE` 分支，正常检测 `clock_gettime` 等函数。
- libavif 使用实际 dav1d decoder 和项目自身的 YUV 转换实现；外部 encoder 和 libyuv 未启用。
- Wuffs 单文件 C 实现编译进 GIFLoader；JPEG XL 使用真正的上游 `jxl` Rust crate、OHOS target 和上游 panic bridge。
- TIFF 元数据生成器和探针 fixture 生成器使用明确的主机 Python Interpreter；目标程序不会在主机执行。
- Qt 与 Ladybird 的 codec archive 符号保持私有，动态库统一 SDK STL，无 RPATH。
- `scripts/bootstrap-image-dependencies.py` 已重复运行通过；源码提交、补丁和许可证副本可追溯。

## 真机检查

| 检查 | 结果／范围 |
|---|---|
| PNG／BMP：实际 writer → decoder | PASS，8 × 8 全部像素一致 |
| JPEG：实际 writer → decoder | PASS，尺寸正确；红色像素使用有损容差 |
| WebP：Ladybird lossless writer → libwebp decoder | PASS，全部像素一致 |
| WebP 半透明像素 | PASS，unpremultiplied RGBA = 255／255／255／128 |
| GIF／Wuffs | PASS，固定 1 × 1 样本完成 frame 解码 |
| APNG | PASS，128 × 64、1000 ms 和上游预期 RGB 像素 |
| AVIF／dav1d | PASS，固定 1 × 1 白色样本及 alpha |
| Rust JPEG XL | PASS，固定 10 bit modular 样本完成 128 × 128 frame 解码 |
| 无效图片内容 | PASS，拒绝创建有效 decoder |
| Core／IPC／JS／Gfx／Rust FFI、中文字体和持续 bitmap | PASS |
| 当前 PID、新鲜报告及应用自己的日志 | PASS |
| 57 个 ARM64 库、依赖闭包、无 RPATH、SDK 签名 | PASS |
| 37 个项目／固定依赖库的打包前后 ELF 关键段 | PASS |

五个嵌入样本共 841 字节，来自固定 Ladybird 和 libavif 源码；文件路径、大小和 SHA-256 保存于 `build/stage1/image-probe-fixtures.json`，并纳入产物记录。
本次只覆盖基础样本；未完成所有图片格式／动画状态／损坏文件矩阵、长时压力或 ImageDecoder child 的隔离测试。

## 产物与证据

- HAP：`build/stage1/artifacts/image-rust-smoke-signed.hap`，**121,635,853 字节**。
- SHA-256：`20e8e9fc2d6de3ffeb67d3114806b238a0fa619d44eb97ae53fe8fc0d0d1bf75`。
- 产物／静态／签名：`build/stage1/image-hap-artifact.json`、`image-hap-native-libraries.json`、`image-hap-signature-verify.log`。
- 真机报告：`build/stage1/image-runtime/`；原生阶段：`image-native-stderr.log`。
- 构建和重复构建：`image-*.log`、`dav1d-*.log`、`libwebp-*.log`、`libavif-*.log`、`libpng-*.log`。
- 官方 APNG 压缩补丁：`build/stage1/libpng-1.6.58-apng.patch.gz`；已保存可重复应用的解压补丁。

命令见 [README](../README.md)。下一步为 Web、资源／UI、网络和受平台管理的多进程服务。
