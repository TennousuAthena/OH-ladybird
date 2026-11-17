# 阶段 1：ICU、Unicode、Core 与 IPC

更新：2026-10-04。设备与 Qt 基线沿用[阶段 0](stage0-validation.md)，AK 初始证据保存在[AK 记录](stage1-validation.md)。

## 结论

**Core 与 IPC 真机基础探针 PASS；Gate B PENDING。**
当前产物是诊断 HAP，尚不能浏览网页。编译全部源文件不等于库中的全部平台行为已完成移植。

## 固定构建输入

| 项目 | 版本／来源 |
|---|---|
| Ladybird | `921bc80b58a0d0e016c4311480280122233f4cb8`，与 AK 切片相同 |
| ICU | 官方 `release-78.3`，`21d1eb0f306e1141c10931e914dfc038c06121da` |
| libpsl | 官方 0.21.5，`ba4c49a205408845834b1648ad23c15ee09f722b` |
| 公共后缀数据 | libpsl 锁定子模块 `5db9b65997e3c9230ac4353b01994c2ae9667cb9` |
| C++ 前端 | Clang 21，OHOS target；SDK sysroot／libc++／compiler-rt／LLD |
| ICU／libpsl 前端 | SDK Clang 15，C++17／C，OHOS target |
| Rust | 1.98.1，`aarch64-unknown-linux-ohos`，SDK Clang linker |
| SDK | API 26，native `26.0.0.105`，arm64-v8a |
| Meson | 项目本地 venv 中的 1.12.1，仅用于 libpsl 官方构建脚本 |

Ladybird 上游锁定 Rust 1.98.0；项目使用修复该版本 vtable 误编译问题的 1.98.1，未改 Cargo.lock。
修复说明见 [Rust 官方发布记录](https://blog.rust-lang.org/2026/09/03/Rust-1.98.1/)。
独立 Rust std 探针也已重新构建为 1.98.1。

## 已构建的真实代码

`probes/core` 使用上游完整源文件清单与 CMake helpers，依次构建：

- AK、LibUnicode、LibTextCodec、LibCore。
- LibRegex、LibURL、LibThreading、LibIPC；包含实际 TransportSocket。
- 上游 `libunicode_rust`、`libtextcodec_rust`、`libregex_rust`、`liburl_rust`。
- ICU 完整 data 共享库与 uc／i18n／io；libpsl 的完整内建后缀数据和 ICU 转换后端。

libpsl 构建为 PIC 静态库并进入 LibURL；其他运行库使用同一 SDK `libc++_shared`。
fmt 禁用额外的 C++ module 目标；依赖编译目录与 Ladybird 的 Werror 选项保持各自作用域。

### 补丁与适配

| 补丁 | 内容 |
|---|---|
| Ladybird `0003-rust-ohos-cross-build.patch` | 显式 OHOS triple、SDK linker/sysroot、C/C++ build-script flags、`--locked` 和 Rust 版本；源码根工具链文件依赖；主机生成器支持 |
| Ladybird `0004-core-ohos-memory-and-paths.patch` | memfd／封印、futex、应用 Context 目录、安全环境变量；HAP 的 executable path 返回 ENOTSUP |
| ICU `0001-ohos-platform-and-hap-sonames.patch` | 独立 OHOS 平台识别和构建配置；未版本化 HAP SONAME、无 RPATH |

OHOS HAP 主入口为库，不能以 appspawn 的 executable path 启动 helper。
Core 的 Process 路径尚未接入 Native Child Process，不在本次通过范围。

## 真机 Core 检查

签名 HAP 中的 Core C ABI 返回 **0**；报告明确记录全部以下检查通过：

| 检查 | 结果 |
|---|---|
| 实际装载 ICU 78.3；NFC 规范化 | PASS |
| Rust GB18030 解码中文 | PASS |
| SDK Context files／cache／temp 与应用私有 runtime 目录 | PASS |
| memfd 创建、MAP_SHARED、backing size 校验 | PASS |
| snapshot；F_SEAL_SHRINK／GROW 拒绝缩小 | PASS |
| 声明 8192 字节、实际 4096 字节的 buffer 被拒绝 | PASS |
| Core deferred event dispatch 与 quit | PASS |
| 应用临时目录中文文件写入／读取／删除 | PASS |
| futex 不匹配、超时、真实线程唤醒 | PASS |
| 安全环境变量读取 | PASS |
| Qt 持续绘制、字体与 standalone Rust FFI | PASS |
| 32 个 arm64 `.so`、依赖闭包、无 RPATH、SDK 签名验证 | PASS |

### memfd 的真机差异

第一次运行在 `validate_backing_size` 返回错误：本 HAP 域的 `fstat(memfd)` 为 `EACCES`。
创建、封印和映射已成功。OHOS 分支保留实际 backing size 检查：仅在该错误下查询 FD 的真实 extent，恢复原 offset，其他错误原样传播。
AnonymousBuffer 使用映射和 positional IO；该检查没有以消息声明的尺寸代替真实尺寸。
超大声明尺寸拒绝用例与 resize seal 均已在真机通过；跨进程、隔离 UID 下的行为仍需后续验证。

## IPC 当前范围

完整库和四个 Rust crates 已构建。以下真机检查全部 PASS：URL、公共后缀、Ladybird framed protocol、SCM_RIGHTS、共享 buffer、双向回复、EOF 和 OHIPCParcel FD。
端点目前位于主进程；不据此认定 Native Child Process、跨 UID 句柄传递或 renderer 隔离通过。
第一次运行已完成编码、FD、共享内容和回复；末尾 EOF 检查误用了 `is_open`，已改为读取上游 `ShouldShutdown` 后显式关闭，最终运行返回 0。
IPC HAP 的 37 个共享库通过 arm64、依赖闭包、无 RPATH 和 SDK 签名检查。

## 保存的证据

- 构建：`build/stage1/icu-*-*.log`、`core-build.log`、`ipc-build.log`、`libpsl-*.log`。
- Core HAP：`build/stage1/artifacts/core-rust-smoke-signed.hap`，**78,791,185 字节**。
- Core SHA-256：`bb28e068197b83ba86f2824a8e14acb69f4e28fc8e6749cb9e6d7e017709a83e`。
- Core 真机：`build/stage1/core-runtime/device-report.json`、`device-runtime-checks.json`、`device-runtime.log`。
- Core 产物记录：`build/stage1/core-hap-artifact.json`；静态和签名检查文件同前缀。
- ICU 与五个核心库的打包前后 `.text`／`.rodata`／动态符号、依赖和 build ID 已比对一致；打包后的 debug 信息剥离导致整个文件哈希不同。
- IPC：`build/stage1/ipc-runtime/` 与 `ipc-hap-*.log/json`，最终运行 PASS。
- IPC HAP：`build/stage1/artifacts/ipc-rust-smoke-signed.hap`，**84,848,826 字节**；SHA-256 `62dac17a5d6017fe208a6c17edcd6afb382ea8b4da71563d8c0110ffddf18c8d`。
- IPC 产物记录：`build/stage1/ipc-hap-artifact.json`，13 个核心／ICU 库的打包前后 ELF 关键段一致。

## 剩余工作

- Gfx／Skia、图片、实际 TLS 握手、Web 及其必要依赖和 code generators；JS／GC／Crypto 已完成[后续基础测试](stage1-js-validation.md)。
- 完整 OHOS triplet／overlay；当前切片直接使用固定依赖官方构建工程。
- Native Child Process 管理、跨进程 IPC／共享 buffer、独立 UID 和权限边界。
- Core Process、统计、时区变化订阅等未实现平台路径；公开文件目录与 picker 映射。
- 实际 Browser UI、资源、CA、HTTPS 网页、输入桥与崩溃恢复。
- 设备重启回归、完整生命周期矩阵和原计划 Gate B–D 验收。

重复构建和采集命令见 [README](../README.md)。
