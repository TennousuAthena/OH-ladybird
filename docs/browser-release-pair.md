# 正式双包构建

在已准备 Qt 6.12.0、DevEco API 26、固定 Rust 工具链和本机签名配置的项目根目录执行。使用相同的 Git 修订、已提交的补丁、工具链和依赖前缀复现构建配置。签名时间与本机路径会影响产物字节。

```bash
bash scripts/build-browser-release-pair.sh "$PWD/build/final-release-01"
```

输出目录须为新目录。入口依次执行普通版 `ohos-browser` 和 GPU 版 `ohos-browser-webgl-shared-gpu`。根目录记录 Git 修订、工作树状态与补丁 SHA-256。每种配置单存 `native/`、`hap/` 和 `build.log`。底层仍使用常规依赖引导、调试签名以及默认 FFmpeg 前缀 `.local/web-ohos`。

双包入口会在 .local/src 下创建独立的空源码目录，从远端取冻结提交，再重放补丁。bootstrap.log 记录实际源码目录与提交。upstream-tracked.diff 保存已跟踪文件的差异，upstream-additions.txt 列出未跟踪的新文件，conflict-markers.txt 记录冲突标记检查。两种配置分别在开始时复核补丁 SHA-256。

两种正式启动器均使用 SDK Release 并生成 DWARF。默认引擎继续使用 RelWithDebInfo 动态库，可用作独立 ThinLTO 实验的回退。Smoke 预设沿用 Debug。

正式包中的 C++ 和 Rust 工具链探针也随各版单独重建。C++ 使用本轮引擎源码的 AK 头文件；Rust 使用 Cargo release 并生成可单独归档的符号。实际 profile 和源码目录见各版 hap/toolchain-probe/CMakeCache.txt 与构建日志。

11 月 25 日的主机打包复核使用已有普通版引擎，单独重建 Release 启动器与两个探针。HAP 的 SHA-256 为 b1740eea1a0bd174cdd55f43306bde3d42351f5938de89108e1255b954afcb16，98 个原生库通过检查，签名有效。C++ 和 Rust 探针的包内 Build ID 均与各自主机符号匹配。证据在 build/accept-closeout-11/probe-package-check 的 package/ 与 symbols.json。该包仅用于主机复核。

每种配置的签名包位于 `hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`。只在对应构建成功退出后使用。每次验收在 `hap/release-evidence.*/` 单存以下产物，实际目录见日志末尾。

- `package/` 包含签名验证、整包 SHA-256、资源和动态依赖检查。
- `platform.json` 记录 Qt 平台插件、四个 FFmpeg 库的来源和加载内容校验。
- `symbols.json` 记录包内库哈希，并关联引擎、服务、入口及启动器的 ELF Build ID 和旁路符号哈希。第三方预编译库只记录包内哈希。
- `symbols/*.debug` 用于主机符号化。取崩溃记录中的模块相对 PC，用 SDK 的 `llvm-addr2line -Cfi -e symbols/libqt_widgets_probe.so.debug 0x模块内偏移` 解析。先核对模块 Build ID。
