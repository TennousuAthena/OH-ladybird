# 阶段 1：工具链与 AK 真机记录

## 当前结论（2026-10-04）

**AK 探针 PASS；Gate B 尚未达到。** 本页保留 AK 初始切片的构建与真机证据；该切片未包含 LibCore、LibIPC、LibGfx、LibWeb、LibJS 或 Ladybird 上游 Rust crates。
后续已完成的 ICU／Core 与 IPC 工作见[核心库记录](stage1-core-validation.md)，当前进度见[实施状态](status.md)。
设备和 Qt 基线沿用[阶段 0 记录](stage0-validation.md)：HAD-W32、arm64-v8a、API 26、Qt 6.12.0。
阶段 0 基本人工操作已由用户确认正常，设备重启回归仍待完成。

## 固定输入

| 项目 | 版本／来源 |
|---|---|
| Ladybird | 官方仓库，commit `921bc80b58a0d0e016c4311480280122233f4cb8` |
| CMake／Ninja | 4.4.3／本机 Ninja；原生工程最低 CMake 3.25 |
| SDK／sysroot | DevEco API 26，native `26.0.0.105` |
| 基础 C++／Rust 探针 | SDK OHOS Clang 15.0.4，`aarch64-linux-ohos26.0.0` |
| 完整 AK／四项依赖 | 已安装的 Apple Clang 21.0.0，build `clang-2100.3.34.2`，同一 OHOS target |
| Rust | rustc 1.97.0，官方 `aarch64-unknown-linux-ohos` std |
| 目标运行库／链接器 | SDK 的 `libc++_shared.so`、compiler-rt 和 LLD；无 macOS 库 |
| HAP | debug 签名，bundle `org.ohladybird.qtprobe`，SDK 字段 `26.0.0` |

### C++23 编译器选择

SDK Clang 15 首先拒绝上游的零初始化选项；补上其旧版 opt-in 后，仍无法解析 `AK/Optional.h` 的显式对象参数，且编译前端崩溃。
原始失败日志保存在 `build/stage1/ak-build.log`，没有为绕过该限制重写 Optional。
[Clang 官方语言支持表](https://clang.llvm.org/cxx_status.html)列出了该特性的最低实现版本。
当前 `probes/ak` 在配置时拒绝 Clang 18 以下版本；仅 Clang 21 配置已在本项目验证。

`cmake/ohos-arm64.cmake` 保持 `CMAKE_SYSTEM_NAME=OHOS`，不设置 Linux／Android 平台别名。
可选的 `OH_LADYBIRD_MODERN_CLANG_ROOT` 只替换编译前端：

- 内建／NEON 头文件与前端版本一致；SDK 15 的 `arm_neon.h` 与 Clang 21 不兼容。
- libc++ 的 C 头文件包装层先于编译器内建头文件；保持 SDK libc++ 的类型和 ABI。
- sysroot、libc++、CRT、compiler-rt、LLD、llvm-ar 继续来自固定的 OHOS SDK。
- 禁用自动选择宿主机 C++ 库，显式链接 SDK `libc++_shared`；关闭 RPATH 和 LTO。

这是项目探针的实验构建配置，不能据此推定所有 Ladybird 依赖均与该前端兼容。

## 源码补丁

补丁保存在 `patches/ladybird/`，bootstrap 校验 Ladybird commit 并可重复应用：

| 补丁 | 内容 |
|---|---|
| `0001-recognize-ohos-platform.patch` | 先识别 `__OHOS__`，定义 `AK_OS_OHOS`；即使编译器也定义 `__linux__`，仍不定义 `AK_OS_LINUX` |
| `0002-ak-ohos-runtime.patch` | 明确接入 SDK 的 `getrandom`、`gettid`、`pthread_getattr_np`／`pthread_attr_getstack`；保留 musl 主线程栈修正 |

随机数使用实际系统 CSPRNG；处理 EINTR、短读，零长度返回作为错误处理，没有伪随机 fallback。
线程 ID 不使用上游未知平台的零值 fallback；线程栈不使用未知平台的全地址范围 fallback。

## AK 依赖

版本来自固定 Ladybird 的 `vcpkg.json` overrides。本切片直接构建四个官方 CMake 工程；尚未接入完整 vcpkg triplet／overlay。
完整 commit 和来源记录在 `probes/ak/dependencies.json`，bootstrap 拒绝版本不符或存在本地改动的依赖目录。

| 依赖 | 版本 | 许可证文件 |
|---|---|---|
| fast-float | 8.2.10 | 源码中的 `LICENSE-MIT`／`LICENSE-APACHE`／`LICENSE-BOOST` |
| fmt | 12.2.0 | `LICENSE` |
| simdutf | 9.1.0 | `LICENSE-MIT`／`LICENSE-APACHE` |
| mimalloc | 2.2.7 | `LICENSE` |

四项依赖使用 OHOS 工具链构建为 PIC 静态库并链接进 `liblagom-ak.so`；运行时只有一份 SDK shared STL。
mimalloc 开启 secure 模式、musl 和动态 TLS 配置，关闭全局 malloc override；AK 通过真实 `mi_*` API 分配。
构建关闭依赖的测试／工具目标。AK 采用上游 `AK/CMakeLists.txt` 的完整源文件清单和官方 CMake helpers。
为 HAP 使用未版本化 `.so` 文件名和 SONAME。许可证原文与上游版权说明保留在源码及本次证据目录，后续发行须随对应产物整理。

## 已完成的运行闭环

1. 独立 C++ 库包含真实 `AK/Platform.h`／`Types.h`，校验 OHOS、aarch64、64 位指针。
2. Cargo 显式选择 OHOS target 和 SDK linker／sysroot，构建真实 Rust std 的 cdylib。
   Rust 的该 target 为 `target_os=linux`、`target_env=ohos`，探针据此校验。
3. C++ 调用 Rust 处理中文字符串，返回预期字符数 **13**；Rust DSO 有显式 SONAME，避免路径写入 DT_NEEDED。
4. 完整 AK 动态库由另一个 C ABI 探针调用；Qt 主窗口启动时执行，任何非零结果使启动失败并保存报告。
5. 两类探针与 Qt 一起进入同一签名 HAP，通过静态检查和真机报告交叉核对。

| 完整 AK 运行项 | 结果 |
|---|---|
| UTF-8 → UTF-16 中文转换 | PASS |
| JSON 对象与浮点解析 | PASS |
| 系统随机数生成 UUID | PASS |
| 当前线程 ID 与 SDK gettid 一致 | PASS |
| 当前线程栈包含实际 frame 地址 | PASS |
| 创建／等待工作线程；线程 ID 不同且栈包含 frame | PASS |
| 同一 HAP 中 Rust FFI 返回 13 | PASS |
| Qt 位图绘制、字体、GuiPrivate 平台入口 | PASS |
| 28 个 `.so` 的 arm64 架构、依赖闭包、无 RPATH | PASS |
| SDK 包签名／code signature／permission signature 检查 | PASS |
| HDC 更新安装、启动、应用沙箱报告采集 | PASS |

AK C ABI 返回 **0** 表示上述检查全部通过；错误码 1–8 分别对应中文转换、JSON 解析、字段／浮点、UUID、线程 ID、当前栈、创建线程、等待线程／工作线程结果。
运行报告每 5 秒更新，采集脚本校验新鲜度。探针仅覆盖列出的路径；构建成功不表示所有 AK API 都已运行。

## 证据

- 原生配置／构建：`build/stage1/ak-modern-configure.log`、`ak-modern-build.log`、`ak-modern-final-build.log`。
- HAP 构建：`build/stage1/ak-hap-configure.log`、`ak-hap-build.log`。
- 原生库／签名：`build/stage1/ak-hap-native-libraries.json`、`ak-hap-signature-verify.log`。
- 安装／启动：`build/stage1/ak-device-install.log`、`ak-device-launch.log`。
- 真机结果：`build/stage1/ak-runtime/device-report.json`、`device-runtime-checks.json`、`device-runtime.log`。
- 固定产物与哈希：`build/stage1/artifacts/`、`build/stage1/ak-hap-artifact.json`。
- 初始 C++／Rust 探针单独证据：`build/stage1/runtime/`、`hap-native-libraries.json`、`hap-signature-verify.log`。

构建和部署命令见 [README](../README.md)。当前真机安装的是完整 AK／Rust 诊断 HAP。
已保留的 `ak-rust-smoke-signed.hap` 为 **74,881,040 字节**，SHA-256：
`a21b78ac0011ebc32e1bc461c4c9b573efd5fc759ce1ddcf1d71d4e9b9737182`。
部署阶段剥离调试信息，因此 `.so` 的文件哈希会变化；记录已核对打包前后的 `.text`、`.rodata`、动态符号／依赖和 build ID 一致。

## 剩余依赖与功能影响

| 项目 | 当前发现／下一步 | 功能影响 |
|---|---|---|
| LibCore、LibIPC | 从独立库构建开始，审计 System／Process／AnonymousBuffer／EventLoop 等 OHOS 分支 | 事件循环、应用路径、IPC、共享内存尚未接入 |
| LibUnicode／LibTextCodec | Ladybird 要求 ICU 78.3 EXACT；Qt 依赖包为 ICU 78.2，不能直接复用 | LibCore／网页文本依赖尚未收敛；需统一 ICU 策略 |
| 上游 Rust CMake bridge／crates | 已固定 Rust target；上游 bridge 的 sysroot、C／C++ build-script flags 仍需接入 | 独立 Rust std 探针不等于 Regex／ImageDecoder／JS crates 通过 |
| Skia 148、Harfbuzz、图片／TLS 依赖 | 依赖版本已可从固定 manifest 查明，尚未逐项构建 | 无网页布局／绘制／HTTPS 闭环 |
| vcpkg | 需 OHOS triplet／overlay 与 manifest 平台筛选；四项 AK 依赖当前直接构建 | 尚无完整依赖安装／更新流程 |
| AK 诊断 | 未接入 cpptrace／backtrace，OHOS 进程名日志辅助函数尚未实现 | 断言栈回溯与日志名称能力有限 |
| 编译器／ABI | Clang 21 + SDK runtime 已通过 AK 真机切片；跨库异常、TLS、复杂 crates 等仍待覆盖 | 不作为完整 Gate B 结论 |
| 构建磁盘 | 当前仅约 12 GiB 可用 | 全量 Skia／浏览器构建前需评估磁盘需求 |

下一实施切片为 LibUnicode／LibTextCodec → LibCore／LibIPC 的真实库构建和 HAP 加载。
Native Child Process、FD transport、安全隔离及完整 Browser UI 仍按原计划的后续门槛推进。
