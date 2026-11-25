# 正式双包构建

在已准备 Qt 6.12.0、DevEco API 26、固定 Rust 工具链和本机签名配置的项目根目录执行。使用相同的 Git 修订、已提交的补丁、工具链和依赖前缀复现构建配置。签名时间与本机路径会影响产物字节。

```bash
bash scripts/build-browser-release-pair.sh "$PWD/build/final-release-01"
```

输出目录须为新目录。入口依次执行普通版 `ohos-browser` 和 GPU 版 `ohos-browser-webgl-shared-gpu`。根目录记录 Git 修订、工作树状态与补丁 SHA-256。每种配置单存 `native/`、`hap/` 和 `build.log`。底层仍使用常规依赖引导、调试签名以及默认 FFmpeg 前缀 `.local/web-ohos`。

双包入口会在 .local/src 下创建独立的空源码目录，从远端取冻结提交，再重放补丁。bootstrap.log 记录实际源码目录与提交。upstream-tracked.diff 保存已跟踪文件的差异，upstream-additions.txt 列出未跟踪的新文件，conflict-markers.txt 记录冲突标记检查。两种配置分别在开始时复核补丁 SHA-256。

双包入口为两版引擎选择 Release，对直接构建的 C/C++ 共享库启用 ThinLTO。链接器取自固定 Rust 工具链，复制到本轮 llvm 目录并记录版本。每版 engine.json 记录带 ThinLTO 的编译单元数、LibWeb、LibWebView 和 LibMedia 的实际链接命令、编译数据库摘要及目标 Cargo release 规则数。启动器和入口使用 SDK Release 优化并保留包外 DWARF。GPU 版编入可选实现；用户可见优化的默认值由本轮已提交的设置代码决定。

已提前构建独立 Qt 时，将其目录作为第二个参数，例如 `bash scripts/build-browser-release-pair.sh "$PWD/build/final-24-pair" "$QT_KIT"`。入口比对两次提交的 Qt 构建输入并复核该 kit 的证明，普通和 GPU 两版各自在打包后验证同一插件来源。第一个参数仍须为新目录。

正式包中的 C++ 和 Rust 工具链探针也随各版单独重建。C++ 使用本轮引擎源码的 AK 头文件；Rust 使用 Cargo release 并生成可单独归档的符号。实际 profile 和源码目录见各版 hap/toolchain-probe/CMakeCache.txt 与构建日志。

11 月 25 日的主机打包复核使用已有普通版引擎，单独重建 Release 启动器与两个探针。HAP 的 SHA-256 为 b1740eea1a0bd174cdd55f43306bde3d42351f5938de89108e1255b954afcb16，98 个原生库通过检查，签名有效。C++ 和 Rust 探针的包内 Build ID 均与各自主机符号匹配。证据在 build/accept-closeout-11/probe-package-check 的 package/ 与 symbols.json。该包仅用于主机复核。

每种配置的签名包位于 `hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`。只在对应构建成功退出后使用。每次验收在 `hap/release-evidence.*/` 单存以下产物，实际目录见日志末尾。

- `package/` 包含签名验证、整包 SHA-256、资源和动态依赖检查。
- `platform.json` 记录 Qt 平台插件、四个 FFmpeg 库的来源和加载内容校验。
- `symbols.json` 记录包内库哈希，并关联引擎、服务、入口及启动器的 ELF Build ID 和旁路符号哈希。第三方预编译库只记录包内哈希。
- `symbols/*.debug` 用于主机符号化。取崩溃记录中的模块相对 PC，用 SDK 的 `llvm-addr2line -Cfi -e symbols/libqt_widgets_probe.so.debug 0x模块内偏移` 解析。先核对模块 Build ID。

## 入口库与独立符号复核

Hvigor 单独编译 Qt 模板的 N-API 入口 `libentry.so`。此前即使外层启动器为 Release，入口最终生效的选项仍为 `-O0`。普通版和 GPU 版的正式预设现在为该目标设置 `-O2 -g` 和 `NDEBUG`，维持现有 HAP 调试签名。Rust 工具链探针继续复用已有 Cargo release 路径，保留用于导出的 DWARF。

正式入口自动以 `--final-release` 校验入口目标实际编译命令、Rust 探针的 Cargo release 构建规则及其 release 目录产物。逐个包内 ELF 检查调试节与静态符号表；动态符号仍用于运行时加载。对本项目重建的库，逐一比较包内和符号来源的 Build ID、加载内容 SHA-256，再导出带行号的独立符号。报告额外用包内导出函数地址验证入口及 Rust 的源码行。未提供符号来源的预编译依赖记录包内 SHA-256；不承诺这些依赖能还原源码行。

Mac 离线复核复用了上述 `b1740eea` 候选的已编译引擎、启动器、Rust release 探针和签名配置，在独立目录用新生成的入口模板重编并打包。新候选 SHA-256 为 `f0bf548d4106508a74d3a606a0e895382f5ac3b46b6b62bb7f020db0e74bb8ea`，通过 SDK 验签、98 个 ARM64 库与 152 项资源检查。63 份独立符号匹配，另 35 个库记录包内哈希。入口函数 `RegisterEntryModule` 的模块地址 `0x1af4` 解析到 `hello.cpp:56`，Rust 函数 `ohos_rust_probe` 的 `0x16060` 解析到 `lib.rs:5`。旧入口的 `-O0` 和只去掉 DWARF、仍含静态符号表的入口样本均被拒绝。普通和 GPU 预设分别配置并比对入口模板，本次仅重打普通候选。证据在 `build/final-symbols.YApYIX/verified-symbols.json`、`package/`、`negative.log` 和 `symtab-negative.log`（后三项位于同一复核目录）。
