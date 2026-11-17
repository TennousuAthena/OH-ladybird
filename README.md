# OH-Ladybird

编译、调试签名、HAP 打包和真机安装的集中说明见 [编译与打包说明](docs/build-and-package.md)。

2026-11-17 的 [日常流畅度推进记录](docs/daily-use-progress-2026-11-17.md) 包含原生进程退出检查阻塞修正、主机对照与启动验证入口；[PC 续接报告](docs/unattended/2026-11-17-status.md) 记录现有安装 5 次启动欢迎页观察及日常交互。中文失焦重入、真实网站旧画面滞留未通过，匹配源码的完整 HAP／缓存缺失，尚无新候选验收。PC 已恢复并释放；以下 10 月包与开关验收为历史记录，不代表本次实际安装。

性能优化与系统解码的第一阶段进展见 [实施记录](docs/performance-and-media-progress.md)。后续方向、优先级与完成标准见 [性能待优化清单](docs/performance-optimization-backlog.md)。

独立优化开关、局部刷新对照和本轮真机证据见 [后续优化记录](docs/performance-optimization-progress.md)。已接入优化位于浏览器菜单 →“性能优化（实验性）…”，各自默认关闭，修改后完全退出并重启生效。目前支持局部刷新、WebGL 搬运优化和减少窗口提交等待； `ohos-browser-webgl-shared-gpu` 实验包另提供独立的普通网页 GPU 绘制，确认后才可在重启时开启；主要实现位于鸿蒙适配层。

后续新增优化继续使用独立、默认关闭的开关，支持关闭后重启恢复原路径；对照只临时覆盖本次运行，不改用户偏好。优先修改鸿蒙适配层与 Qt 鸿蒙插件，必要的 Ladybird 接口补丁记录原因、文件数和增删行数，具体约束见 [清单](docs/performance-optimization-backlog.md#开关与适配范围)。

GPU 适配已补充受控故障后切回 CPU、保留页面与输入的恢复验证，以及 CPU／GPU 各三分钟持续运行；最新包已恢复全部性能优化关闭并保留 WebGL 原设置。NativeImage 探针及实际绘图进程系统 IPC 启动／恢复已通过；图像共享已提供第五个独立默认关闭开关，需先确认开启普通网页 GPU 绘制。v5 的菜单与受控回退通过；v10 修正可见截图和定时释放，并通过三种模式的截图菜单、十轮窗口／标签释放及固定性能对照。一次普通启动捕获子进程内部错误，独立重试已恢复；启动稳定性、最新包回退／WebGL 组合、物理 DPI、真实 GPU 重置、完整网站和长期压力仍待推进，见 [当前状态](docs/status.md)。后续优化继续分别提供开关，并控制 Ladybird 核心补丁范围。

按 [移植计划](docs/plan.md) 将原生 Ladybird 移植到 HarmonyOS PC／二合一真机。
阶段 0 的 Qt 真机检查已获得条件 GO；阶段 1 的 AK、Core、IPC、JS／GC／Crypto、Gfx／Skia CPU 和完整图片解码已完成真机基础探针。
真实 Native Child Process 的独立 UID、IPC／共享 bitmap、退出／终止／崩溃／重启和父退出清理已通过基础测试。
完整 Web 引擎已在真机上运行固定 HTML／CSS／JS 页面，并通过布局、中文和实际 CPU 像素检查。
原版 Qt 浏览器已在真机实际绘制欢迎页、中文输入测试页与 HTTPS 网络诊断页面；正式 RequestServer、ImageDecoder、Compositor 与 WebContent 已接入 NCP。“关于”页崩溃已修复并通过菜单重开与冷启动检查。完整网页导航／输入与其余平台能力继续实施。
进度、证据和下一步见 [实施状态](docs/status.md)。最新浏览器与资源结果见 [浏览器与服务记录](docs/stage2-browser-services-validation.md)、[资源记录](docs/stage2-resources-validation.md)；引擎页面见 [Web 引擎记录](docs/stage1-web-engine-validation.md)，数据库、XML、HTTPS、Wasm 与媒体基础检查见 [Web 基础记录](docs/stage1-web-foundation-validation.md)。

探针检查主窗口、菜单、最小化／最大化／全屏、CPU 位图、DPI、鼠标／触摸／滚轮、物理键盘、中文 IME 和前后台状态。
同时编译并调用一处 GuiPrivate 平台入口，以检查私有头文件和链接可用性；Ladybird 的具体私有调用仍在集成阶段逐项审计。
`Save report` 将环境、位图参数、事件计数和最近 500 条事件写入应用数据目录的 `gate-a-report.json`。
运行时每 5 秒也会保存一次，方便投屏不可用时采集证据。
报告中的 `gateA` 始终为待人工验收；构建和启动本身不会自动判定 Gate A 通过。
阶段 0 不申请受限的 `READ_PASTEBOARD` 权限；剪贴板读取在后续输入桥接阶段验证。

## 桌面编译与启动检查

需要 CMake 3.22+、Ninja、C++23 编译器和桌面 Qt 6.6+。

```bash
qt-cmake --preset desktop-probe
cmake --build --preset desktop-probe
./build/desktop-probe/qt_widgets_probe
```

无窗口启动检查可使用：

```bash
QT_QPA_PLATFORM=offscreen ./build/desktop-probe/qt_widgets_probe \
  --auto-exit-ms 400 --report-path build/stage0/desktop-smoke.json
```

## HarmonyOS Qt 工具包

需要 Qt 6.12 的 HarmonyOS arm64 工具包及匹配版本的主机工具。
也可以在本项目的 `.local/` 内从固定的 Qt 官方源码构建最小 Widgets 工具包：

```bash
export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
bash scripts/bootstrap-qt.sh
```

依赖包来自 Qt 官方构建指南，脚本校验其 SHA-1；源码版本和许可证来源见 [阶段 0 依赖记录](docs/stage0-dependencies.md)。
日志保存在 `build/stage0/`，原始源码、依赖和工具包均保留在 `.local/`。
该工具包仅用于阶段 0；其裁剪选项不代表 Ladybird 所需依赖范围。

## 环境检查与 HAP

```bash
export OH_LADYBIRD_QT_HOST_PREFIX="$PWD/.local/qt-host-6.12.0"
export OH_LADYBIRD_QT_OHOS_PREFIX="$PWD/.local/qt-ohos-6.12.0"
export QT_HARMONYOS_HVIGOR=/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw
export NODE_HOME=/Applications/DevEco-Studio.app/Contents/tools/node
export JAVA_HOME=/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home
export DEVECO_SDK_HOME=/Applications/DevEco-Studio.app/Contents/sdk
export HVIGOR_USER_HOME="$PWD/.local/hvigor"
export npm_config_cache="$PWD/.local/npm"
python3 scripts/stage0-preflight.py --expected-sdk-api 26
```

当前可用真机和 SDK 为 API 26，故首次验证使用 API 26。
计划中的 API 23 默认值保留在 preset 中，针对当前工具包显式覆盖：

```bash
cmake --preset ohos-qt-probe \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-qt-probe
python3 scripts/check-native-libs.py
python3 scripts/check-native-libs.py \
  --hap build/ohos-qt-probe/harmonyos-build/entry/build/default/outputs/default/entry-default-unsigned.hap \
  --output build/stage0/hap-native-libraries.json
```

Qt 的 `qt_widgets_probe_make_hap` 目标调用 `harmonydeployqt` 生成 HarmonyOS 工程并交由 Hvigor 打包。
生成工程位于 `build/ohos-qt-probe/harmonyos-build/`，HAP 位于其 `entry/build/default/outputs/default/`。
在 DevEco Studio 中打开该工程，配置当前真机的调试签名后安装运行。
签名证书、profile 和口令应保留在本地配置中。
Qt 部署工具会重新生成 `build-profile.json5`。本次 DevEco 调试签名配置已保存在
`.local/signing/build-profile.json5`（权限 `0600`）；CMake 会将其复制到探针模板以保留重复构建的签名配置。
新环境应先通过 DevEco 配置签名，再保存该文件；也可通过 `OH_LADYBIRD_LOCAL_BUILD_PROFILE` 指定本地文件，
传入空值可关闭此行为。原始工程中的配置更新后需同步该本地副本。

本项目复制 Qt 的 HarmonyOS 模板并将 `abiFilters` 限定为 `arm64-v8a`。
API 26 的 Hvigor SDK 字段使用 `26.0.0`，HAP 库统一使用 `libc++_shared.so`，不携带开发主机 RPATH。
最终 HAP 检查包含 Hvigor 生成的 `libentry.so`；静态检查不能替代真机动态加载或签名验证。

## 真机部署与采集

HDC 连接编号来自 `hdc list targets`，多台设备时必须明确选择。
下列操作仅针对本项目的探针：

```bash
export HDC="$OHOS_SDK_ROOT/toolchains/hdc"
export PROBE_DEVICE='<hdc connect key>'
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-qt-probe/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE"
```

探针启动 5 秒后自动报告可用；采集脚本检查报告新鲜度、Qt／平台／ABI、位图、字体和 GuiPrivate。
日志与报告从本探针的 debug bundle 读取。脚本不修改设备设置，不读取其他应用或进程映射。

当前 Qt 6.12.0／API 26／HAD-W32 基线已完成签名、安装、卸载重装、真机运行与基本人工输入验收。
Gate A 记录为条件 GO，设备重启回归与完整操作矩阵见下方清单。

详细操作和逐项验收见 [阶段 0 真机清单](docs/stage0-validation.md)。

## 阶段 1：Ladybird 与原生核心探针

固定 Ladybird 源码并应用独立 OHOS 平台补丁：

```bash
bash scripts/bootstrap-ladybird-source.sh
python3 scripts/bootstrap-ak-dependencies.py
rustup toolchain install 1.98.1 --profile minimal
rustup target add aarch64-unknown-linux-ohos
```

阶段 1 原生工程要求 CMake 3.25+。先构建 C++／Rust 工具链探针：

```bash
cmake -S probes/toolchain -B build/ohos-toolchain-probe -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=Debug -DOH_LADYBIRD_NATIVE_API=26
cmake --build build/ohos-toolchain-probe
```

完整 AK 使用 C++23 的显式对象参数，当前 SDK 的 Clang 15 不足以构建。
本机已使用 Clang 21 前端配合原 SDK 的 sysroot、libc++、compiler-rt 和 LLD 成功编译并真机运行：

```bash
cmake -S probes/ak -B build/ohos-ak-modern -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=Debug -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin
cmake --build build/ohos-ak-modern --parallel 4
cmake --preset ohos-ak-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-ak-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-ak-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/ak-hap-native-libraries.json
```

以上 HAP 命令沿用前面的 Qt／SDK／Hvigor 环境变量和本地签名配置。
`ohos-ak-smoke` 同时加载真实 AK 动态库与 C++／Rust 探针。
它与阶段 0 共用诊断 bundle，安装时会更新该探针；阶段 0 原始签名包已保留在
`build/stage0/artifacts/qt-widgets-gate-a-signed.hap`。

```bash
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-ak-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
# 启动 5 秒后采集。
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE" \
  --expect-toolchain --expect-ak --output-dir build/stage1/ak-runtime
```

源码版本、补丁、依赖、编译器选择和剩余工作见 [阶段 1 记录](docs/stage1-validation.md)。
两个原生工程各自提供独立的 `ohos-arm64` preset，可在 `probes/toolchain/` 或 `probes/ak/` 中
执行 `cmake --preset ohos-arm64` 和 `cmake --build --preset ohos-arm64`。

### ICU、Core 与 IPC

ICU 78.3 统一用于 Qt HAP 与 Ladybird 核心；详细证据见[核心库记录](docs/stage1-core-validation.md)。
继续沿用上面的 `OHOS_SDK_ROOT` 与 Qt／Hvigor 环境变量：

```bash
bash scripts/bootstrap-icu.sh
python3 scripts/bootstrap-libpsl.py
rustup run 1.98.1 cargo fetch --locked --manifest-path .local/src/ladybird/Cargo.toml
export OH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin
cmake -S probes/core -B build/ohos-core-probe -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT="$OH_LADYBIRD_MODERN_CLANG_ROOT" \
  -DOH_LADYBIRD_ENABLE_IPC_PROBE=ON
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --parallel 4
cmake --preset ohos-ipc-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-ipc-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-ipc-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/ipc-hap-native-libraries.json
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-ipc-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
# 启动 5 秒后采集。
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE" \
  --expect-toolchain --expect-core --expect-ipc --output-dir build/stage1/ipc-runtime
```

首次下载需联网；Cargo 的全量 locked fetch 同时补齐 FFI header generator 使用的 metadata。
ICU 和 libpsl bootstrap 固定版本并保存构建日志；libpsl 使用官方 Meson 与完整后缀子模块，静态进入 LibURL。
仅 Core 的 HAP 可使用 `ohos-core-smoke` preset；运行项包括实际 buffer size 校验及虚报尺寸拒绝。
这些探针与阶段 0 共用诊断 bundle，更新安装前的签名产物已保存在 `build/stage1/artifacts/`。
AK preset 从环境变量 `OH_LADYBIRD_MODERN_CLANG_ROOT` 读取上述 Clang 21 的 `bin` 目录；SDK 路径仍由 `OHOS_SDK_ROOT` 提供。

### LibJS、GC 与 Crypto

沿用 Core／IPC 的源码、ICU、SDK 与 Qt 环境，补齐固定依赖和主机生成器的 Cargo workspace：

```bash
bash scripts/bootstrap-openssl.sh
python3 scripts/bootstrap-js-dependencies.py
rustup run 1.98.1 cargo fetch --locked \
  --manifest-path .local/src/ladybird/Libraries/LibJS/Flap/Cargo.toml
cmake -S probes/core -B build/ohos-core-probe -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT="$OH_LADYBIRD_MODERN_CLANG_ROOT" \
  -DOH_LADYBIRD_ENABLE_IPC_PROBE=ON \
  -DOH_LADYBIRD_ENABLE_ENGINE_FOUNDATION=ON -DOH_LADYBIRD_ENABLE_JS_ENGINE=ON
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --parallel 4
cmake --preset ohos-js-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-js-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-js-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/js-hap-native-libraries.json
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-js-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
# 启动 5 秒后采集。
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE" \
  --expect-toolchain --expect-core --expect-ipc --expect-js --output-dir build/stage1/js-runtime
"$HDC" -t "$PROBE_DEVICE" file recv -b org.ohladybird.qtprobe \
  /data/storage/el2/base/files/native-probe-stderr.log build/stage1/js-native-stderr.log
```

JS 探针在自己的私有目录保存原生断言与阶段日志；报告同时核对当前 PID，以拒绝沿用旧进程的报告。
目标布局常量来自 OHOS LLVM IR；Rust 主机生成器保持 macOS target。
真机脚本执行、GC 回收和堆销毁结果、地址区域与页面回收适配见 [JS 记录](docs/stage1-js-validation.md)。
OpenSSL 基础测试目前只覆盖散列、随机数与 TLS context，实际 HTTPS 与证书校验将在网络集成阶段完成。

### LibGfx、LibCompress 与 Skia CPU

沿用前面的 SDK、Clang 21、Qt、Hvigor 与签名环境：

```bash
python3 scripts/bootstrap-gfx-dependencies.py
python3 scripts/bootstrap-skia.py
cmake -S probes/core -B build/ohos-core-probe -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT="$OH_LADYBIRD_MODERN_CLANG_ROOT" \
  -DOH_LADYBIRD_ENABLE_IPC_PROBE=ON -DOH_LADYBIRD_ENABLE_ENGINE_FOUNDATION=ON \
  -DOH_LADYBIRD_ENABLE_JS_ENGINE=ON -DOH_LADYBIRD_ENABLE_GFX=ON
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --parallel 4
cmake --preset ohos-gfx-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-gfx-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-gfx-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/gfx-hap-native-libraries.json
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-gfx-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
# 启动 5 秒后采集。
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE" \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx \
  --output-dir build/stage1/gfx-runtime
```

真机像素、PNG、字体、共享 bitmap 与 Skia 配置范围见 [Gfx 记录](docs/stage1-gfx-validation.md)。
Skia bootstrap 固定 GN／源码版本，只启用当前 CPU／文本及 PNG／JPEG 所需功能；
完整图片解码库的独立探针见下一节；系统字体 family provider、Web 和跨 child 共享图像仍待实施。

### 完整 LibImageDecoders

沿用 Gfx 环境；完整 decoder 使用固定 WebP／AVIF／dav1d、APNG、Wuffs 和 JPEG XL Rust crate：

```bash
python3 scripts/bootstrap-image-dependencies.py
cmake -S probes/core -B build/ohos-core-probe \
  -DOH_LADYBIRD_ENABLE_IMAGE_DECODERS=ON
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --target ohos_image_probe --parallel 4
cmake --preset ohos-image-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-image-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-image-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/image-hap-native-libraries.json
"$HDC" -t "$PROBE_DEVICE" install -r \
  build/ohos-image-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
"$HDC" -t "$PROBE_DEVICE" shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry
# 启动 5 秒后采集。
python3 scripts/collect-stage0-device.py --device "$PROBE_DEVICE" \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images \
  --output-dir build/stage1/image-runtime
```

各格式用例、固定样本与完整库范围见 [图片解码记录](docs/stage1-image-validation.md)。

## Native Child Process 与父退出基础验证

具体测量、SDK 参数获取限制和保存产物见 [子进程记录](docs/stage3-child-validation.md)。
在既有图片解码依赖完成后，启用实际 OHOS manager 和共享库 helper：

```bash
OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony \
OH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin \
cmake -S probes/core -B build/ohos-core-probe \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin \
  -DOH_LADYBIRD_ENABLE_IPC_PROBE=ON -DOH_LADYBIRD_ENABLE_ENGINE_FOUNDATION=ON \
  -DOH_LADYBIRD_ENABLE_JS_ENGINE=ON -DOH_LADYBIRD_ENABLE_GFX=ON \
  -DOH_LADYBIRD_ENABLE_IMAGE_DECODERS=ON -DOH_LADYBIRD_ENABLE_CHILD_PROCESS=ON
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --parallel 4

export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
export OH_LADYBIRD_QT_HOST_PREFIX="$PWD/.local/qt-host-6.12.0"
export OH_LADYBIRD_QT_OHOS_PREFIX="$PWD/.local/qt-ohos-6.12.0"
cmake --preset ohos-child-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
HVIGOR_USER_HOME="$PWD/.local/hvigor" npm_config_cache="$PWD/.local/npm" \
NODE_HOME=/Applications/DevEco-Studio.app/Contents/tools/node \
JAVA_HOME=/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home \
DEVECO_SDK_HOME=/Applications/DevEco-Studio.app/Contents/sdk \
QT_HARMONYOS_HVIGOR=/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw \
cmake --build --preset ohos-child-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-child-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/child-hap-native-libraries.json
# 安装、启动后，指定自己的设备连接标识：
python3 scripts/collect-stage0-device.py --device DEVICE_KEY \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images --expect-children \
  --output-dir build/stage1/child-runtime
```

`ohos-child-parent-exit` 使用相同环境和 API 参数构建专用诊断 HAP。
该模式在 12 秒后明确退出 UI 进程，心跳 helper 不主动检测父退出。
安装该 HAP 后运行 `python3 scripts/validate-parent-exit.py --device DEVICE_KEY`，再恢复常规 `ohos-child-smoke` HAP。

## Web 基础依赖探针

先完成上述 Core／JS／Gfx／图片／NCP 构建，再构建固定网络、数据库、XML、SDL 和媒体依赖：

```bash
OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony \
python3 scripts/bootstrap-web-dependencies.py
cmake -S probes/core -B build/ohos-core-probe \
  -DOH_LADYBIRD_ENABLE_WEB_FOUNDATION=ON -DOH_LADYBIRD_ENABLE_WEB_ENGINE=OFF
CARGO_NET_OFFLINE=true cmake --build build/ohos-core-probe --parallel 4
cmake --preset ohos-web-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
# 与上节相同的 Node／Java／Hvigor／Qt 环境变量：
cmake --build --preset ohos-web-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-web-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/web-hap-native-libraries.json
# 安装并启动自己的诊断 HAP 后：
python3 scripts/collect-stage0-device.py --device DEVICE_KEY \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images --expect-children --expect-web \
  --output-dir build/stage1/web-runtime
```

真机已通过 SQLite、XML、HSTS、Wasm、SDL 虚拟 joystick、PCM 和实际证书校验 HTTPS；范围、哈希和限制见 [Web 基础记录](docs/stage1-web-foundation-validation.md)。

完整 Web 引擎与固定 HTML／CSS／JS 页面已通过真机检查：77 个原生库、27 项自动检查、实际中文与 CPU 像素；签名 HAP 和页面 PNG 已保存。见 [Web 引擎记录](docs/stage1-web-engine-validation.md)。页面运行探针使用独立开关：

```bash
cmake -S probes/core -B build/ohos-core-probe -DOH_LADYBIRD_ENABLE_WEB_ENGINE=ON
CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4 \
cmake --build build/ohos-core-probe --target LibWeb --parallel 4
```

页面探针 HAP：

完成前面的依赖准备后，可运行 `bash scripts/build-page-smoke.sh` 一次构建原生库和签名 HAP。
脚本显式配置所有切片开关，使用已有的本地签名配置。

```bash
CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4 \
cmake --build build/ohos-core-probe --target ohos_page_probe --parallel 4
cmake --preset ohos-page-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-page-smoke
python3 scripts/collect-stage0-device.py --device DEVICE_KEY \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images \
  --expect-children --expect-web --expect-page --output-dir build/stage1/page-runtime
```

## 原版 Qt 浏览器与正式 NCP 服务

原版 Qt 前端、完整 LibWebView 基础库和六个正式服务已编译链接。真实 ImageDecoder
独立 UID、PNG 全像素 IPC、错误拒绝、EOF／强制终止／重启与退出监控已通过真机验证；
91 库签名 HAP 两次各 30 项检查通过。安装资源和密封共享内存映射两次各 36 项检查通过；
原版欢迎页已实际绘制，地址栏固定网页、中文 fallback 和分阶段 Qt 按键／IME 事件两次各 13 项检查通过。
系统键盘／IME、HTTPS、其余服务和完整稳定性继续验证。
范围、系统调用限制和冻结产物见[浏览器与服务记录](docs/stage2-browser-services-validation.md)。

实验性 WebGL 1 / 2 使用实际 ANGLE OHOS EGL/GLES 后端；WebGL 1 的 16 项和 WebGL 2 的 28 项功能检查及各自三分钟持续绘制通过；
已修复 Canvas2D 画布贴图的跨模块类型识别崩溃。普通浏览器默认关闭；从右上角菜单“实验性功能…”开启前，会显示
权限与稳定性说明，用户确认并重启后生效。关闭后重启恢复绘图进程的独立 UID 隔离。
修复后的普通包已安装，欢迎页与关闭状态 13 项检查通过；上下文丢失恢复、上游少数未完成接口和完整一致性尚待完成。
详情和构建入口见 [WebGL 记录](docs/stage5-webgl-validation.md)。

完成上述依赖准备后：

```bash
bash scripts/build-service-smoke.sh
bash scripts/build-resource-smoke.sh
bash scripts/build-browser.sh
bash scripts/build-browser.sh ohos-browser-smoke
python3 scripts/check-native-libs.py \
  --hap build/ohos-service-smoke/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --output build/stage1/service-build-native-libraries.json
# 安装、启动自己的签名诊断 HAP 后：
python3 scripts/collect-stage0-device.py --device DEVICE_KEY \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images \
  --expect-children --expect-web --expect-page --expect-services \
  --output-dir build/stage1/service-runtime
# 安装并启动原版浏览器 smoke HAP，等待固定网页和输入检查完成后：
python3 scripts/collect-browser-device.py --device DEVICE_KEY \
  --expected-title 'OH-Ladybird INPUT PASS - Ladybird' --expect-input \
  --output-dir build/stage1/browser-input-runtime
```
