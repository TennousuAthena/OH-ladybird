# 阶段 1：LibJS、GC 与 Crypto

更新：2026-10-04。沿用[核心库与 IPC 基线](stage1-core-validation.md)。

## 结论

**LibJS／GC／Crypto 真机基础测试 PASS；Gate B PENDING。**
完整上游 LibJS、LibGC、LibCrypto、LibFileSystem、LibSyntax 源文件已用 OHOS 工具链编译并从签名 HAP 加载。
本记录为 JS 切片的独立基线；后续 Gfx 与完整图片解码进展见[当前实施状态](status.md)。
当前仍为诊断应用；Web、Browser UI、正式 helper 服务和实际 HTTPS 握手待完成。
后续 [NCP 基线](stage3-child-validation.md) 已通过子进程、独立 UID、跨进程位图和生命周期测试；JS 用例仍在主进程执行。

## 固定输入与构建

| 项目 | 固定版本／提交 |
|---|---|
| Ladybird | `921bc80b58a0d0e016c4311480280122233f4cb8` |
| Rust／目标 | 1.98.1／`aarch64-unknown-linux-ohos` |
| OpenSSL | 3.6.3／`aae016bfd52fcad2bc9657c2c782cfdf73b1ed5f` |
| libtommath | 1.3.0／`95d80fd8229d05dd6cb4ec88bc8d4f5377ff00ef` |
| simdjson | 4.6.4／`1bcf71bd85059ab6574ea1159de9298dcc1212c5` |
| ICU／SDK | 78.3／API 26 native 26.0.0.105 |

版本、官方仓库、两个 Cargo.lock 哈希和许可证列表保存在 `probes/core/dependencies.json`。
OpenSSL 使用 SDK Clang 15，完整 ARM64 汇编和内建 provider；未版本化 `libcrypto.so`／`libssl.so`，无 RPATH。
外部 engine／provider module 未启用。运行时测试未验证 CA、证书校验、网络连接或 TLS 握手。
TomMath 和 simdjson 使用 SDK Clang 15 构建 PIC 静态库，进入 Ladybird 运行库。
许可证副本保存在 `build/stage1/licenses/`。

### 交叉编译生成器

- `flapc` 与 `generate-libjs-bytecode` 为真正的 macOS arm64 主机可执行程序；`libjs_rust` 使用 OHOS target。
- Rust bridge 新增 HOST 选项，清除主机生成器继承的目标 linker/sysroot flags；目标库仍使用 SDK linker 和 Rust OHOS std。
- 解释器布局生成器用目标 headers、ABI 和编译选项输出 LLVM IR。主机 Python 只提取已折叠的常量；遇到运行时分支或非整数参数即失败。
- 本次提取 416 项，正确保留 `INDEXED_ELEMENTS_CAPACITY = -8`。生成的解释器汇编由 OHOS target assembler 编译。
- 没有运行目标可执行文件，也没有使用 macOS 的对象布局。

### 真机发现与补丁

| 发现 | 修复与验证 |
|---|---|
| 4 TiB primitive cage 的 `mmap` 返回 ENOMEM | OHOS ARM64 的 primitive cage 与 GC heap region 各为 64 GiB；保留保护页、对齐和偏移掩码 |
| primitive cage 为 128 GiB 时，GC 对齐临时预留 256 GiB 仍返回 ENOMEM | 缩小两块区域；目标生成的两处掩码均为 `0xFFFFFFFFF`，脚本与 GC 真机通过 |
| SDK 声明 MADV_FREE，真机调用返回 EINVAL | 无存活对象的 GC block 使用 MADV_DONTNEED；保留错误检查，完整堆销毁通过 |
| TomMath 缺少 `mp_set_double` 定义 | 仅 OHOS ARM64 且 double 为 binary64 时编译原实现；JS 大整数转换和运算通过 |

真机 `RLIMIT_AS` 报告为 unlimited。ENOMEM 记录支持地址预留受限的判断，但未测量内核地址空间配置或最大可用连续区域。
64 GiB 是虚拟地址区域容量，实际页面按需提交；长时内存压力和大量 GC 回收仍需后续测试。
补丁保存在 `patches/ladybird/0003`、`0005`–`0007`、`patches/openssl/` 和 `patches/libtommath/`。

## 真机检查

| 检查 | 结果 |
|---|---|
| 实际 OpenSSL 3.6.3、SHA-256 已知向量、随机数 API、TLS context 创建／销毁 | PASS |
| VM、Realm、实际 Rust JS parser 和 ARM64 汇编解释器 | PASS |
| 循环／闭包、class／私有字段、异常／finally | PASS |
| BigInt 从 binary64 转换、乘法／取余／移位 | PASS |
| 中文标识符、JSON 往返、Unicode RegExp、中文 Intl、typed array | PASS |
| Promise job queue | PASS |
| GC 后保留全局中文对象与 1000 项数据 | PASS |
| 无效语法拒绝 | PASS |
| VM 与 GC 堆完整销毁；通过状态在销毁后记录 | PASS |
| Core／IPC／Rust FFI、Qt 持续绘制和字体回归 | PASS |
| 报告新鲜度及 PID 与当前进程一致 | PASS |
| 45 个 ARM64 共享库、依赖闭包、无 RPATH、SDK 签名 | PASS |
| 25 个本项目／ICU／OpenSSL 库的打包前后 ELF 关键段一致 | PASS |

这些基础用例不等于完整 ECMAScript 一致性或浏览器兼容性测试。

## 产物和证据

- 签名 HAP：`build/stage1/artifacts/js-rust-smoke-signed.hap`，**101,397,770 字节**。
- SHA-256：`4bc2c885fe026c8644f1ac4f0ac8cdcbfeaca65ae3cec947e9b3386c3cde4260`。
- 产物／静态／签名记录：`build/stage1/js-hap-artifact.json`、`js-hap-native-libraries.json`、`js-hap-signature-verify.log`。
- 真机报告和进程日志：`build/stage1/js-runtime/`；原生断言与执行阶段：`js-native-stderr.log`。
- 布局常量与哈希：`build/stage1/js-target-layout.json`。
- 初始失败：`js-initial-mmap-failure.log`、`js-heap-mmap-failure.log`、`js-initial-madvise-failure.log`。
- 构建记录：`js-build.log`、`js-probe-build.log`、`js-hap-*.log`、`openssl-*.log`、`libtommath-*.log`、`simdjson-*.log`。

重复构建命令见 [README](../README.md)。下一步为 Gfx／Skia／图片与字体依赖、Web、Browser UI 和受平台管理的 helper。
