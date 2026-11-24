# 普通包 Release + ThinLTO 实验

对照为 `build/device-batch-release/ohos-browser`。顶层 `ohos-browser` 继承 `ohos-qt-probe` 的 Debug；实际启动器为 SDK Clang 15 的 `-O0 -g -fno-limit-debug-info`。引擎构建脚本显式选择 RelWithDebInfo，使用 Apple Clang 21、OHOS sysroot 和共享 libc++，实际为 `-O2 -g -DNDEBUG`。OHOS SDK 的 Release 是 `-O2 -DNDEBUG`。因而设备测得的是启动器优化、引擎 DSO ThinLTO 和链接器共同作用，单凭两包差值无法分摊各项收益。

## 构建范围与回退

使用独立的 native 和 HAP 目录。给**两次** CMake 配置追加以下三个参数。模块作用于本工程直接构建 SHARED/MODULE 目标的 C、C++ 编译与链接；生成 DWARF 供主机保留。Rust、静态归档、外部 Qt、FFmpeg 和 SDK 运行库继续使用各自原有构建方式。ThinLTO 的优化边界是各个 DSO，服务内部静态归档中的代码不参与跨翻译单元导入。

~~~sh
-DCMAKE_BUILD_TYPE=Release
-DCMAKE_PROJECT_INCLUDE="$PWD/cmake/ohos-release-thinlto.cmake"
-DOH_LADYBIRD_RELEASE_THINLTO=ON
~~~

native 另传 `-DOH_LADYBIRD_LTO_LINKER=/absolute/path/to/ld.lld`。Clang 21 产生的 IR 无法由该 SDK 的 LLVM 15 工具读取。本机选用项目固定 Rust 1.98.1 自带的 ELF LLD 22.1.8。在隔离目录为该可执行文件提供其运行时查找的 libLLVM 路径，避免 macOS 在嵌套构建过程中清除 DYLD 环境变量。

~~~sh
rust_root=$(rustc --print sysroot)
mkdir -p "$EXPERIMENT/llvm/bin" "$EXPERIMENT/llvm/lib"
cp "$rust_root/lib/rustlib/aarch64-apple-darwin/bin/rust-lld" "$EXPERIMENT/llvm/bin/ld.lld"
ln -s "$rust_root/lib/libLLVM.dylib" "$EXPERIMENT/llvm/lib/libLLVM.dylib"
"$EXPERIMENT/llvm/bin/ld.lld" --version
~~~

启动器使用 SDK Clang 15 与配套的 SDK LLD。切回时可在实验缓存设置 `-DOH_LADYBIRD_RELEASE_THINLTO=OFF`；要得到原始对照，还需恢复 native 的 RelWithDebInfo 和顶层的 Debug。现有正式入口和 presets 无需设置此模块。

LibWeb 的版本脚本把 Rust 内部符号设为 local，其中唯一的非通配名称是 `rust_eh_personality`。该符号在基线 Web DSO 中为外部导入。新 LLD 会拒绝把未在当前 DSO 定义的名字标为 local，因此仅该实验目标传入 `--undefined-version`。原版本脚本、`-z defs` 和共享库未定义引用检查继续生效。

## 核对产物

1. 在实验引擎的 `compile_commands.json` 查看实际优化与 ThinLTO flags；选定一个 SHARED 目标用 `ninja -t commands` 取得真实 link。独立重放该 link 并加入 `-Wl,--save-temps`，可以核对输入 bitcode、汇总索引、导入、优化、后端 ELF 对象与最终 DSO。
2. 在 native 的 `build.ninja` 核对 `cargo rustc --target=aarch64-unknown-linux-ohos ... --release`，再核对 `cargo/build/aarch64-unknown-linux-ohos/release/cargo-*.log` 的成功状态。上游 `[profile.distribution]` 才显式打开 Rust LTO，实验继续使用 release。另一个随包的 `libohos_rust_probe.so` 是冻结的 debug 路径工具链探针。
3. 用 `scripts/verify-browser-release.sh` 验签、查 ELF 依赖闭包和资源；用 `scripts/check-browser-platform-package.py` 检查 Qt 平台插件及四个 FFmpeg 库与固定前缀的加载内容。再运行以下命令逐个比较两份 HAP 的预编译库，并为本轮重建的动态库导出独立符号。symbols 应为新的目录。

~~~sh
python3 scripts/verify-release-thinlto.py "$BASELINE_HAP" "$CANDIDATE_HAP" \
  "$EXPERIMENT/native" "$EXPERIMENT/hap/libqt_widgets_probe.so" "$EXPERIMENT/symbols" \
  --llvm-bin "$OHOS_SDK_ROOT/native/llvm/bin" > "$EXPERIMENT/symbols.json"
~~~

## 主机验收

本轮设备对照候选存于 `build/release-lto-43/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`，SHA-256 为 `19f4bdfee009649d7887eff6efa1dc471ab4ea287b2be70c145ba8d7e6b972d7`。基线与候选分别为 267,994,313 和 257,082,016 字节。共 98 个 ARM64 库，逐库 DT_NEEDED 集合相同，37 个预编译库包内 SHA-256 全部相同。152 项资源、签名链与 profile 均匹配。61 个本轮重建库（含 Hvigor entry）的主机符号见 `build/release-lto-43/symbols`，索引在 `verification/symbols.json`。WebContent 的包外符号已实测还原到 NativeServiceEntry.cpp:353。所有路径均相对于实验目录，除非已经写出 build 前缀。

native 的 2,734 个翻译单元中有 2,483 个使用 ThinLTO，对照为零。两侧各 16 条 OHOS Cargo 编译命令均带 --release。独立链接重放位于 `evidence/thin-link`，重放的 libohos_native_process.so 与构建产物逐字节相同。开关 ON/OFF 小工程的实际命令及对象类型在 `evidence/switch-{ON,OFF}.log`。补丁、全量构建、打包和验签分别见 `patches.log`、`native-final.log`、`hap.log`、`verify.log`。这里的包体变化尚未经过设备启动或性能测量。

## 静态化的边界与工作量

冻结普通包含 98 个 ELF 库。按基线 DT_NEEDED 直接计数，56 个库依赖 AK、42 个依赖 LibCore、28 个依赖 LibIPC。NativeChildProcess 通过共享库入口启动，bootstrap 在各子进程以 RTLD_LOCAL 打开角色 DSO，并用 dlsym 查找 LadybirdServiceMain。不同进程本就各有自己的状态，值得审计的是**同一进程内**多个 DSO 静态吸收同一运行时。比如 JS VM 使用线程局部 s_the；分成多份后，创建 VM 和查询 VM 的代码可能读取不同的槽。分配器、回调注册表、Qt 元对象和跨模块对象的创建与释放也需要检查。

把只由一个角色消费、无共享状态的叶子库收进现有 DSO 是局部工作，可从链接图、导出差异和一次角色启动验证入手。把共用引擎静态链接进每个服务则涉及 UI 与七个服务的所有权划分、显式导出、IPC 注册、分配与释放边界、插件装载、包清单和符号归档。还要测每个角色启动、退出、重启及多进程 PSS，量出多份机器码的代价。保留单一共享运行时及可加载的服务入口、逐批合并私有叶子，是范围较小的实验；全静态迁移属于独立的架构项目。
