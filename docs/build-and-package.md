# OH Ladybird 编译与打包说明

更新日期：2026 年 10 月 6 日。

这份说明用于在 macOS 上编译 OH Ladybird，并生成可安装到 HarmonyOS 真机的调试 HAP。当前使用 Qt 6.12.0、SDK API 26 和 arm64 架构。命令均在项目根目录执行；换电脑时请替换路径。

简单理解：**编译**把浏览器源码变成设备能运行的程序和库；**打包**把这些库、界面资源和应用配置装进 HAP，再加上签名。签名完成后，设备才能按相应的调试授权安装它。

## 在当前电脑上重新打包

这台电脑已经准备过依赖和 `org.ohladybird.qtprobe` 探针的调试签名。浏览器现使用独立包名 `moe.kiwi.ladybird`，首次打包前还需按下文在 DevEco 为它生成专用调试签名。完成后，日常修改使用下面的入口重新编译和打包：

```bash
cd /Users/takuenn/Workspace/DevEco/OH-Ladybird
umask 077
mkdir -p build/logs
BROWSER_PRESET=ohos-browser-webgl-shared
BUILD_LOG="$PWD/build/logs/browser-$(date +%Y%m%d-%H%M%S)-$$.log"

if bash scripts/build-browser.sh "$BROWSER_PRESET" > "$BUILD_LOG" 2>&1; then
  printf '构建完成，日志：%s\n' "$BUILD_LOG"
else
  printf '构建失败，请在本机查看日志：%s\n' "$BUILD_LOG"
fi
```

推荐的 `ohos-browser-webgl-shared` 是包含实验性 WebGL 1 和 WebGL 2 的普通浏览器包，不会自动运行网页测试。新安装时 WebGL 默认关闭，用户从右上角菜单的“实验性功能…”进入，确认说明、开启并完全重启应用后生效。

最终签名包位于：

```text
build/ohos-browser-webgl-shared/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
```

后续构建会覆盖这个工作目录中的产物。需要保留、交付或回退的版本，应按后文的方法单独保存。

只有脚本成功结束、显示“构建完成”后，才继续保存或安装。失败时目录里可能仍有上一次的 HAP，不能仅凭文件存在判断本次成功。

**更新安装会保留应用设置。** 如果设备之前已经开启 WebGL，安装新包后仍可能保持开启；“默认关闭”指没有有效开启记录时的初始状态。

### 性能优化开关与对照

普通包的浏览器菜单 →“性能优化（实验性）…”提供已接入优化的独立开关。目前为“局部刷新”“WebGL 画面搬运优化”和“减少窗口提交等待”，默认关闭；修改后完全退出并重新打开应用生效。显示“尚未接入”的项目不可开启。搬运优化还需要 WebGL 本身已通过原来的确认界面开启。

若需要包含普通网页 GPU 绘制，使用 `bash scripts/build-browser.sh ohos-browser-webgl-shared-gpu`。脚本会先构建独立的 Skia GLES 变体，并确保 native core 与打包前缀一致；产物目录中的配置名称相应替换为 `ohos-browser-webgl-shared-gpu`。这不会自动开启 GPU 绘制，用户仍需在“性能优化（实验性）…”中勾选、确认并冷启动。

GPU 开关与 WebGL 独立。开启任意一项需要的绘图进程权限会在确认界面说明；只有这两项都关闭并重启时，绘图进程才恢复独立 UID。网页和图片解码进程的隔离保持原策略。

性能设置使用单独的应用私有文件，更新安装会保留，原来的 WebGL 确认记录也会保留。关闭对应优化并重启，可以回到完整窗口刷新、原来的 WebGL 逐行读取或 Qt 窗口等待系统刷新通知的路径。

开发对照可以使用 `scripts/collect-browser-performance.py`，只覆盖本次启动，保持用户保存设置不变。例如，先安装要测量的冻结包，然后执行：

```bash
python3 scripts/collect-browser-performance.py \
  --device DEVICE_KEY --mode quiet --workload smallregion \
  --partial-repaint on --webgl-readback off --expect-backing-store \
  --hap build/stage1/artifacts/browser-performance-switches-v5-signed.hap \
  --output-dir build/stage1/performance-runtime/manual-smallregion-on-01
```

关闭对照使用 `--partial-repaint off`，并给出另一个从未使用过的输出目录。搬运对照使用 `--workload webgl2`，分别传入 `--webgl-readback off` 和 `on`，其他开关保持一致。`--expect-backing-store` 要求候选支持实际窗口缓冲保存；上面的 v5 版本已包含这项诊断。冻结包路径仅记录来源，采集脚本不会自动安装它。

GPU 变体的同包对照额外使用 `--page-gpu off|on`，保持其他开关一致；`--workload gpu2d` 含中文、PNG、裁剪、透明混合及旋转。`--disable-webgl` 只在本次诊断中关闭 WebGL，用于验证普通网页 GPU 的独立性，不改写保存的确认记录。采集 GPU 成本时同时查看报告中的网页绘制准备、提交和读回，不能只拿 GPU 的准备时间与 CPU 全部时间相比。

包含新窗口适配的候选使用 `--frame-scheduling off|on` 对照窗口提交方式；加 `--frame-timeline` 会保存有界帧采样，并生成 `frame-timeline-analysis.json`。计时止于 `NativeWindowFlushBuffer` 成功，排除网页计算、输入因果关联和屏幕实际显示。`--preserve-webgl-setting` 要求已有 WebGL 确认文件并逐字节核对未改变。`--window-submit-fault` 必须配合 `--frame-scheduling on`，仅在显式诊断中模拟首次窗口提交失败，核对本次运行自动恢复原 VSync 路径。

Qt 鸿蒙窗口补丁位于 `patches/qt/`。`build-browser.sh` 会校验固定 Qt 版本、重放记录的补丁、只重建 OHOS 平台插件并安装到所用 kit，输出 `ohos-platform-provenance.json`；发现未记录的源码修改时停止并保留文件。Ladybird 补丁也按整个补丁顺序重建校验，支持后续补丁改变前面补丁的上下文。

`--performance-options-check` 和 `--performance-window-check` 是显式诊断入口；日常启动不会自动操作窗口、输入或开关。真机检查和仍待完成的范围见 [后续优化记录](performance-optimization-progress.md)。

### GPU 回退、持续运行和开关验证

包含恢复适配的 GLES 候选可用 `scripts/collect-page-gpu-recovery.py` 检查 GPU 创建失败和运行中失效。先安装对应的冻结 HAP，再执行，例如：

```bash
python3 scripts/collect-page-gpu-recovery.py \
  --device DEVICE_KEY --fault loss \
  --hap build/stage1/artifacts/browser-gpu-recovery-v11-signed.hap \
  --output-dir build/stage1/performance-runtime/manual-gpu-loss-01
```

`--fault init` 检查创建失败后使用 CPU；`loss` 在绘图上下文建立约 20 秒后主动弃用 Ganesh 上下文，检查已有连接恢复。`--fault none --sustained` 在 15 秒预热后测量 180 秒，分别配合 `--page-gpu off` 和 `on` 核对 CPU／GPU 路径。每轮输出目录必须是新的。采集器需要 Python 的 Pillow，且当前版本要求设备已保存有效的 WebGL 开启记录；`--disable-webgl` 只在本次运行关闭 WebGL。脚本不安装 HAP，不改写保存的性能设置或 WebGL 确认文件。

故障参数只在显式性能诊断、`gpurecovery` 场景和 GPU 临时开启三项条件同时满足时接入。普通启动不会注入故障、自动输入或连续保存截图。运行中回退只影响当次启动，替代绘图进程使用 CPU；用户保存值保持不变。受控测试不能代替真实驱动重置或全部网站的恢复验证。

实际设置控件可用 `scripts/collect-performance-options-ui.py` 验证，传入同样的 `--device`、`--hap`、`--output-dir`。GPU 实验包检查四个真实控件、GPU 取消／确认、保存、重启提示和恢复原设置。冷启动与异常设置用 `scripts/collect-performance-options.py`；它会临时写入该应用的性能设置文件，最后恢复原文件内容或原来的缺失状态。两者都保留 WebGL 确认记录。结束后完全退出并普通启动应用，核对实际状态已恢复。

## 选择要生成的包

`preset` 是预先保存的一组构建配置，作为 `build-browser.sh` 的第一个参数传入。

| 配置名称 | 用途 |
| --- | --- |
| `ohos-browser-webgl-shared` | 普通包，包含可开启的 WebGL 1／2、局部刷新与 WebGL 搬运优化 |
| `ohos-browser-webgl-shared-gpu` | 本轮新增的实验 GPU 普通包，另包含独立的普通网页 GPU 绘制开关；默认仍使用 CPU |
| `ohos-browser` | 普通浏览器包，不编入 WebGL 能力；脚本不带参数时使用此配置 |
| `ohos-browser-smoke` | 自动运行固定网页和输入检查的诊断包 |
| `ohos-browser-webgl-shared-smoke` | 自动运行 WebGL 诊断的包，供开发验证使用 |
| `ohos-browser-webgl` | 包含 WebGL，但绘图进程保持独立 UID；当前真机在此模式下无法创建 WebGL 上下文 |
| `ohos-browser-webgl-smoke` | 上述独立 UID 模式的诊断包，用于继续研究隔离限制 |

`shared` 允许开启 WebGL 后的绘图进程使用应用 UID，以访问当前设备的 GPU；网页和图片解码进程仍保持独立 UID。关闭 WebGL（GPU 变体还需关闭普通网页 GPU 绘制）并完全重启后，绘图进程恢复独立 UID。界面中的确认说明会告知这项变化。

WebGL 1 和 2 使用同一个普通包，没有单独的 WebGL 2 打包配置。以下附加参数只接受 `ohos-browser-webgl-shared-smoke`，用于生成开发诊断包：

```bash
# 自动操作实际的取消和确认控件。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --exercise-webgl-consent

# WebGL 1 功能及三分钟持续绘制诊断。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --validate-webgl1

# WebGL 2 功能及三分钟持续绘制诊断。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --validate-webgl2
```

这些包包含自动诊断行为，日常使用和交付应选普通包。诊断结果与尚未完成的验证范围见 [WebGL 验证记录](stage5-webgl-validation.md)。

执行上述诊断构建时，也应像前面的普通包命令一样，将完整输出重定向到本机私有日志。

## 新电脑需要准备什么

现有可用环境是 macOS arm64。以下是本项目使用的版本和路径；迁移到其他主机、SDK 或设备后，需要重新确认兼容性。

| 工具或依赖 | 当前要求和用途 |
| --- | --- |
| DevEco Studio | 已使用 26.0.0；提供 SDK、Hvigor、Node、Java 和设备工具 HDC |
| OpenHarmony SDK | API 26，已验证版本 `26.0.0.105` |
| CMake 和 Ninja | 原生工程要求 CMake 3.25 或更高；使用 Ninja 构建 |
| Python 3 | 运行依赖下载、构建和产物检查脚本；需要支持 `venv` 和 `pip` |
| Git、curl、make、Perl、pkg-config | 下载和构建第三方依赖所需的主机工具 |
| Xcode 编译工具 | 当前使用 Clang 21 前端，处理 Ladybird 的 C++23 语法 |
| Rust | 固定 `1.98.1`，目标为 `aarch64-unknown-linux-ohos` |
| Qt | 固定 `6.12.0`，同时准备主机工具包与 OHOS arm64 工具包 |
| 调试签名 | 探针使用 `org.ohladybird.qtprobe`；浏览器使用 `moe.kiwi.ladybird`，各自需要匹配的本地签名配置和目标设备调试授权 |

SDK 自带的 Clang 15 不足以编译当前 Ladybird 的全部 C++23 代码。项目通过 `cmake/ohos-arm64.cmake` 使用较新的编译器前端，同时保留 OHOS SDK 的头文件、链接器和运行库。请使用项目工具链配置，避免混入 macOS 的目标运行库。

`.local/` 存放下载的源码、工具和已编译依赖，`build/` 存放构建产物。首次准备需要联网；日常构建的 Cargo 部分使用离线模式，但其他下载脚本在缓存缺失时仍可能联网。

### 设置环境变量

```bash
cd /Users/takuenn/Workspace/DevEco/OH-Ladybird
umask 077

export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
export OH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin
export OH_LADYBIRD_QT_HOST_PREFIX="$PWD/.local/qt-host-6.12.0"
export OH_LADYBIRD_QT_OHOS_PREFIX="$PWD/.local/qt-ohos-6.12.0"
export OH_LADYBIRD_JOBS=4
export CARGO_BUILD_JOBS=4

export NODE_HOME=/Applications/DevEco-Studio.app/Contents/tools/node
export JAVA_HOME=/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home
export DEVECO_SDK_HOME=/Applications/DevEco-Studio.app/Contents/sdk
export QT_HARMONYOS_HVIGOR=/Applications/DevEco-Studio.app/Contents/tools/hvigor/bin/hvigorw
export HVIGOR_USER_HOME="$PWD/.local/hvigor"
export npm_config_cache="$PWD/.local/npm"
export HDC="$OHOS_SDK_ROOT/toolchains/hdc"
```

如果 DevEco、Xcode 或项目路径不同，先修改这些路径。FFmpeg 的 bootstrap 脚本还使用了默认 Xcode 主机编译器路径，迁移到非默认安装位置时也要核对该脚本。

浏览器构建脚本将原生和 Cargo 并发设为 4。Qt bootstrap 默认并发为 8，所以上面的 `OH_LADYBIRD_JOBS=4` 用于把首次 Qt 构建也限制为 4。

### 首次构建 Qt 工具包

```bash
bash scripts/bootstrap-qt.sh
```

脚本下载固定版本的 Qt 源码和依赖，生成主机工具包、OHOS 工具包，以及 Qt JPEG 插件需要的 `.local/clean-libs/libjpeg.so`。日志位于 `build/stage0/`。如果已经有本项目使用的完整工具包，可跳过此步。

准备好工具包并连接设备后，可以运行环境检查：

```bash
python3 scripts/stage0-preflight.py --expected-sdk-api 26
```

默认报告是 `build/stage0/environment.json`。该脚本也检查设备连接，未连接设备时会报告相关项未就绪；它不安装应用，也不证明整个浏览器已具备全部构建依赖。

### 首次准备浏览器依赖

先完成环境变量和 Qt 工具包准备，再执行以下步骤。括号内启用遇错停止，某一步失败时先处理该错误，再继续后面的步骤。

```bash
(
  set -e
  bash scripts/bootstrap-ladybird-source.sh
  python3 scripts/bootstrap-ak-dependencies.py

  rustup toolchain install 1.98.1 --profile minimal
  rustup target add --toolchain 1.98.1 aarch64-unknown-linux-ohos
  CARGO_NET_OFFLINE=false rustup run 1.98.1 cargo fetch --locked \
    --manifest-path .local/src/ladybird/Cargo.toml
  CARGO_NET_OFFLINE=false rustup run 1.98.1 cargo fetch --locked \
    --manifest-path .local/src/ladybird/Libraries/LibJS/Flap/Cargo.toml

  bash scripts/bootstrap-icu.sh
  python3 scripts/bootstrap-libpsl.py
  bash scripts/bootstrap-openssl.sh
  python3 scripts/bootstrap-js-dependencies.py
  python3 scripts/bootstrap-gfx-dependencies.py
  python3 scripts/bootstrap-skia.py
  python3 scripts/bootstrap-image-dependencies.py
  python3 scripts/bootstrap-web-dependencies.py
)
```

这套顺序先准备文本、加密和基础库，再准备图形、图片解码、网络和媒体库。libpsl 脚本会在 `.local/build-tools/` 安装固定版本的 Meson，图片依赖脚本会复用它。

Ladybird 固定源码版本为 `921bc80b58a0d0e016c4311480280122233f4cb8`。bootstrap 会按顺序应用 `patches/ladybird/` 中的补丁；检测到补丁已应用时会跳过。依赖版本由 `probes/ak/dependencies.json` 和 `probes/core/` 下的各依赖清单固定。遇到版本或校验和不一致，应检查对应源码或下载文件。

这里列出的是现有脚本的准备顺序，本次文档整理没有在另一台全新电脑上重新执行完整流程。首次构建还需要完成下一节的签名配置。选择 WebGL 包后，浏览器脚本会额外构建固定版本的 ANGLE GPU 后端，无须手工执行它。

## 准备并保存调试签名

当前产物使用调试签名。新电脑需要在 DevEco 中登录并为目标设备配置签名；已有签名配置且设备授权仍有效时可以复用。

1. 完成 Qt 工具包和环境变量准备后，生成最小 Qt 工程：

   ```bash
   cmake --preset ohos-qt-probe \
     -DOH_LADYBIRD_COMPILE_API=26 \
     -DOH_LADYBIRD_TARGET_API=26 \
     -DOH_LADYBIRD_COMPATIBLE_API=26
   mkdir -p build/logs
   QT_BUILD_LOG="$PWD/build/logs/qt-signing-$(date +%Y%m%d-%H%M%S)-$$.log"
   cmake --build --preset ohos-qt-probe > "$QT_BUILD_LOG" 2>&1
   ```

2. 在 DevEco 打开 `build/ohos-qt-probe/harmonyos-build/`，为 `org.ohladybird.qtprobe` 配置探针调试签名，并选择已连接的目标设备。首次命令行构建可能停在签名阶段；如果工程已生成，就在该工程中完成配置。
3. 在 DevEco 中成功生成签名 HAP 后，将工程根目录的签名配置保存到项目本地副本：

   ```bash
   umask 077
   mkdir -p .local/signing
   cp build/ohos-qt-probe/harmonyos-build/build-profile.json5 \
     .local/signing/build-profile.json5
   chmod 600 .local/signing/build-profile.json5
   ```

4. 浏览器使用独立包名 `moe.kiwi.ladybird`。在浏览器构建生成 `build/ohos-browser-webgl-shared/harmonyos-build/` 后，用 DevEco 打开该工程，为新包名配置调试签名和目标设备，并成功生成签名 HAP。将该工程根目录的 `build-profile.json5` 另存为 `.local/signing/browser-build-profile.json5`，并限制文件权限：

   ```bash
   chmod 600 .local/signing/browser-build-profile.json5
   ```

   已有的 `.local/signing/build-profile.json5` 仍供 `org.ohladybird.qtprobe` 探针使用，不能直接签名新的浏览器包。

5. 再运行前面的普通浏览器打包命令。

Qt 部署工具会重新生成 HarmonyOS 工程。项目 CMake 会按包类型复制本地签名配置：探针使用 `.local/signing/build-profile.json5`，原版浏览器使用 `.local/signing/browser-build-profile.json5`。如果在 DevEco 更新了签名，需要同步对应副本；其中引用的证书、profile 和密钥文件也必须在当前电脑上存在。

也可以通过 CMake 缓存选项 `OH_LADYBIRD_LOCAL_BUILD_PROFILE` 指定其他本地配置文件；该文件的签名包名必须与当前应用一致。这是 CMake 选项，单独设置同名环境变量不会替代它。

签名配置、口令和签名日志只保存在本机。`umask 077` 用于让新生成的文件只对当前用户可读写；已有配置仍应检查权限。不要把签名配置放进公开文档或提交到代码仓库。

## 构建脚本实际执行的步骤

`scripts/build-browser.sh` 会完成以下工作：

1. 缺少原生资源目录时，先运行服务构建脚本，建立初始原生库和资源。
2. 检查 Ladybird 固定版本并应用平台补丁；准备 ANGLE 头文件，选择 WebGL 配置时再构建实际 GPU 后端。
3. 刷新原版 Qt 前端使用的资源，再配置和编译 `probes/core` 中的原生库与浏览器服务。
4. 根据所选配置构建 Qt 浏览器入口，通过 `harmonydeployqt` 生成 HarmonyOS 工程。
5. 调用 Hvigor，完成 arm64 库和资源打包以及本地调试签名。

原版浏览器的图标位于 `assets/harmonyos/launcher/`，CMake 配置时会将 `foreground.png` 和 `background.png` 复制为桌面图标的前景与背景，启动窗口复用透明前景，应用级图标使用合成图 `app_icon.png`。

原生输出位于 `build/ohos-core-probe/`；各包使用独立的 `build/配置名称/` 目录。CMake 会复用已有构建结果，通常只重编译受改动影响的文件。

日常修改使用完整的浏览器脚本，确保原生库与 HAP 使用相同的 WebGL 配置。只运行根目录的 `cmake --build` 可能打入上一次的原生库；只运行原生编译也不会生成新 HAP。

现有 preset 中保留了早期 API 23 默认值。浏览器脚本会显式将原生、编译、目标和最低兼容 API 设置为 26；手工运行 CMake 时也必须明确覆盖这些参数。当前 API 26 构建不能据此宣称兼容 API 23 设备。

### 只重新编译原生代码

如果已经通过浏览器脚本完成配置，只想确认当前原生代码能编译，可以复用该配置：

```bash
CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4 \
  cmake --build build/ohos-core-probe --parallel 4
```

这一步只更新本机原生库，设备上的应用不会随之更新。要生成可安装的新包，继续使用前面的完整浏览器打包命令。切换 WebGL 配置或修改资源时，也应使用完整脚本。

## 保存产物并检查打包结果

构建成功后，可以将本次 HAP、资源清单和检查结果保存到新的目录。下面是可选的交付前检查流程，应在构建成功后执行；它不会安装或启动应用。

```bash
(
  set -e
  umask 077
  export OHOS_SDK_ROOT="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}"
  JAVA_HOME="${JAVA_HOME:-/Applications/DevEco-Studio.app/Contents/jbr/Contents/Home}"
  BROWSER_HAP="$PWD/build/ohos-browser-webgl-shared/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap"
  PACKAGE_DIR="$PWD/build/packages/browser-$(date +%Y%m%d-%H%M%S)-$$"
  mkdir -p build/packages
  mkdir "$PACKAGE_DIR"

  # 使用独占创建，避免覆盖已经保存的 HAP。
  python3 - "$BROWSER_HAP" "$PACKAGE_DIR/browser-signed.hap" <<'PY'
from pathlib import Path
import shutil
import sys
with Path(sys.argv[1]).open('rb') as source:
    with Path(sys.argv[2]).open('xb') as destination:
        shutil.copyfileobj(source, destination)
PY

  cp build/stage1/resource-catalog.json "$PACKAGE_DIR/resource-catalog.json"
  shasum -a 256 "$PACKAGE_DIR/browser-signed.hap" > "$PACKAGE_DIR/sha256.txt"

  python3 scripts/check-native-libs.py \
    --hap "$PACKAGE_DIR/browser-signed.hap" \
    --output "$PACKAGE_DIR/native-libraries.json"
  python3 scripts/check-packaged-resources.py \
    --hap "$PACKAGE_DIR/browser-signed.hap" \
    --catalog "$PACKAGE_DIR/resource-catalog.json" \
    --output "$PACKAGE_DIR/packaged-resources.json"

  "$JAVA_HOME/bin/java" -jar "$OHOS_SDK_ROOT/toolchains/lib/hap-sign-tool.jar" \
    verify-app -inFile "$PACKAGE_DIR/browser-signed.hap" \
    -outCertChain "$PACKAGE_DIR/cert.cer" \
    -outProfile "$PACKAGE_DIR/profile.p7b" \
    > "$PACKAGE_DIR/signature-verify.log" 2>&1

  printf '产物与检查报告目录：%s\n' "$PACKAGE_DIR"
)
```

原生库检查应为 `PASS`，资源检查应为 `PASS`，本机签名日志应包含 `verify-app success`。原生库脚本检查 arm64 架构、依赖是否齐全及是否存在不应携带的运行库搜索路径；它本身不检查签名，签名由最后的 SDK 命令独立验证。

资源清单必须来自这次构建，应在下一次构建前一起保存。重新构建时固定名称的工作日志和清单可能更新，已保存的版本目录应保留原样。SHA-256 用于识别同一个 HAP；重复构建和重新签名不保证得到相同哈希。

这些检查证明包的部分静态属性。设备上的实际加载、页面显示、输入和 GPU 行为，需要另行安装验证。历史版本的验证结果不能直接作为新包的验证结果。

## 安装到真机并打开网页

设备需开启开发者调试，并允许当前电脑连接。先列出设备，再把示例的 `DEVICE_KEY` 替换为列表中的连接标识：

```bash
export HDC="${OHOS_SDK_ROOT:-/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony}/toolchains/hdc"
"$HDC" list targets
PROBE_DEVICE=DEVICE_KEY
BROWSER_HAP="$PWD/build/ohos-browser-webgl-shared/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap"

"$HDC" -t "$PROBE_DEVICE" install -r "$BROWSER_HAP"
"$HDC" -t "$PROBE_DEVICE" shell aa force-stop moe.kiwi.ladybird
"$HDC" -t "$PROBE_DEVICE" shell aa start \
  -a QAbility -b moe.kiwi.ladybird -m entry
```

安装后完全停止再启动，确保使用新代码。未运行时 `force-stop` 可能提示没有运行的应用。

浏览器使用独立的 `moe.kiwi.ladybird` 包名，不再替换 `org.ohladybird.qtprobe` 探针。包名变更后它会作为单独应用安装，也不会继承旧包的数据。后续同包名更新时，`install -r` 会保留浏览器数据和实验性设置；一般无需卸载，卸载会清除应用数据。

要在冷启动时直接打开指定网页，可以传入 Qt 的启动参数：

```bash
"$HDC" -t "$PROBE_DEVICE" shell aa force-stop moe.kiwi.ladybird
"$HDC" -t "$PROBE_DEVICE" shell aa start \
  -a QAbility -b moe.kiwi.ladybird -m entry \
  --ps io.qt.appArgsJson "'[\"https://zhuoyuan.li/\"]'"
```

外层双引号供本机 shell 使用，保留的单引号供设备 shell 使用，确保 JSON 内的双引号不会被移除。`aa start` 返回成功只表示启动请求已受理，仍需检查浏览器进程及当前 PID 的报告。此入口接受一个有效的 HTTP 或 HTTPS 地址。要切换启动地址，请先停止应用；当前入口在进程启动时读取参数。打开 3D 网页前，需要用户在应用中确认开启 WebGL 并完全重启。

普通启动仍保存运行报告，周期窗口 PNG 截图改为显式诊断选项，避免截图和编码阻塞界面。需要截图时，先按以下方式冷启动：

```bash
"$HDC" -t "$PROBE_DEVICE" shell aa force-stop moe.kiwi.ladybird
"$HDC" -t "$PROBE_DEVICE" shell aa start \
  -a QAbility -b moe.kiwi.ladybird -m entry \
  --ps io.qt.appArgsJson "'[\"--diagnostic-snapshots\",\"https://zhuoyuan.li/\"]'"
```

应用会在自己的数据目录保存诊断窗口截图。需要收集时可以执行：

```bash
umask 077
BROWSER_CAPTURE="$PWD/build/browser-capture-$(date +%Y%m%d-%H%M%S)-$$"
mkdir "$BROWSER_CAPTURE"
"$HDC" -t "$PROBE_DEVICE" file recv -b moe.kiwi.ladybird \
  /data/storage/el2/base/files/browser-loader-report.json \
  "$BROWSER_CAPTURE/browser-loader-report.json"
"$HDC" -t "$PROBE_DEVICE" file recv -b moe.kiwi.ladybird \
  /data/storage/el2/base/files/browser-window.png \
  "$BROWSER_CAPTURE/browser-window.png"
```

等页面和报告更新后再采集。`browser-window.png` 是应用窗口截图，显示当前可见区域，不是整个长网页的拼接截图。

## 权限与系统能力

浏览器向系统声明或申请的权限分两类处理：

| 权限 | 级别 | 处理方式 |
| --- | --- | --- |
| `ohos.permission.READ_WRITE_DOWNLOAD_DIRECTORY` | normal 级 user_grant。调试安装不要求 ACL；但官方文档注明级别变更期间仍按受限权限方式申请，DevEco 也把它列为 ACL 权限，上架前需在 AGC 确认 | 构建时声明。首次启动时弹窗申请一次；允许后自动下载写入用户公共「下载」目录，拒绝时回退到应用私有沙箱，不影响浏览 |
| `ohos.permission.READ_PASTEBOARD` | system_basic 受限 ACL 权限 | **跨应用粘贴必需。** 默认 `AUTO`：本地签名配置的 profile 在 `allowed-acls` 中包含它时才声明，见下一节 |

剪贴板的实际行为：

- 应用内复制粘贴不需要任何权限。
- 未声明权限的包**粘贴不出其他应用复制的内容**，系统也不会弹出任何申请。
- 已声明且 profile 授权时，Qt 平台插件在应用处于前台、首次读取时申请。按官方说明，PC/2in1 上系统默认允许、不弹窗（用户可在「设置 > 隐私与安全」中改）；其他设备弹窗，由用户选择。
- 申请期间不能一直阻塞主线程（补丁 0018）：最多等 1 秒。2in1 的无弹窗授权在这段时间内返回，第一次粘贴就有内容；弹窗的设备上本次粘贴为空，用户允许后再粘贴一次。此前的实现一直等到用户作答，平板上弹窗停留几秒就会记录 `BUSSINESS_THREAD_BLOCK` 卡死日志（`/data/log/faultlog/faultlogger/`）。验证弹窗类改动要同时检查这个目录。
- 内容变更监听和缓存核对只使用无需权限的 `HasData`/`GetChangeCount`，不在后台读取剪贴板内容。
- 网页脚本直接调用 `navigator.clipboard.readText()` 只能读回本站自己写入的内容，读其他应用的内容会得到 `NotAllowedError`。这是引擎规则，与系统权限无关；验证跨应用粘贴要用 Ctrl+V 或“粘贴”操作。

### 开通跨应用粘贴

依据官方[受限开放权限](https://developer.huawei.com/consumer/cn/doc/harmonyos-guides/restricted-permissions)中的 `READ_PASTEBOARD` 条目：PC/2in1 上的应用均可申请；其他设备上“应用中使用了开源框架，由于不能使用粘贴控件”属于可申请场景。本移植使用 Qt，符合该场景。

调试签名（每台开发机做一次）：

1. 用 `OH_LADYBIRD_PASTEBOARD_PERMISSION=ON bash scripts/build-browser.sh <preset>` 构建，让工程的 `module.json5` 声明该权限。此时用旧 profile 签出的 HAP **装不上**，不要拿去安装。
2. 用 DevEco 打开 `build/<preset>/harmonyos-build/`，在 File > Project Structure > Signing Configs 中带上目标设备重新自动签名。
3. 在下一次构建覆盖它之前，把该工程的 `build-profile.json5` 复制到 `.local/signing/browser-build-profile.json5`（权限 600）。
4. 照常构建。配置输出 `Cross-application paste: ohos.permission.READ_PASTEBOARD is declared` 即生效；出现 `Pasting content copied in other apps will NOT work` 警告说明 profile 仍未授权。

签名时注意：

- DevEco 会另开一个标题为「注意」的确认窗口列出受限 ACL 权限，它可能被挡住，表现为签名一直转圈。
- 不勾选“关联已注册应用”时，生成的 profile 带 ACL，但**应用标识与发布版及此前的调试签名不同**。覆盖安装旧包会报 `9568332 install sign info inconsistent`，只能卸载重装，书签、历史等应用数据随之丢失。
- 勾选“关联已注册应用”可沿用原应用标识，但须先在 AGC 为该应用申请这两项 ACL 权限，否则 DevEco 提示“存在未申请的 ACL 权限”，不生成签名。`moe.kiwi.ladybird` 的两项申请已于 2026-12-03 审核通过（见下文）；通过后已实际生成关联签名（沿用原应用标识，含两项 ACL）。如果 DevEco 提示签名已存在、直接复用旧文件，先把 `~/.ohos/config/` 里本工程的旧签名文件移到备份目录再重新勾选（不要删 `material`，其他工程共用）。DevEco 生成的配置可能缺少 product 里的 `"signingConfig": "default"`，缺了会打出未签名的 HAP。
- 2026-12-03 换签名前的本地配置保存在 `.local/signing/browser-build-profile-before-20261203-acl.json5`。复制回 `browser-build-profile.json5` 即恢复原应用标识，同时失去跨应用粘贴。

AGC 申请记录：入口是“应用管理 > 七星浏览器 > 基础信息 > ACL权限”，结果看“我的申请”。`READ_PASTEBOARD` 和 `READ_WRITE_DOWNLOAD_DIRECTORY` 均于 2026-12-03 提交，当晚显示“审核通过”；表单没有填写使用理由或上传材料的位置。`READ_PASTEBOARD` 表单的“应用信息检测结果”里支持设备只列了 PC/2in1，平板是否同样覆盖未确认。

上架发布：权限通过后须重新生成 release profile（此前生成的 profile 不含 ACL），隐私政策与权限说明中同步补充剪贴板读取和下载目录访问。不补的话，点“提交审核”会被拦下（“user_grant 类型的权限与隐私政策中声明的权限不一致”）：到“更多服务 > 协议服务”编辑隐私政策，在“2. 设备权限调用”里添加这两项并写使用说明，点“生成协议”发布后再提交（2026-12-04 提交 0.1.1 时如此处理）。`AUTO` 依据的是**构建时**的签名配置；如果之后用另一个 profile 重签，两者授权必须一致，否则显式设置 `ON`/`OFF`。

下载保存要在真机上验证：真机的公共“下载”目录拒绝 `chmod`（补丁 0073 处理了下载保存这一处），模拟器不拒绝，模拟器通过不代表真机能保存。

文件管理相关的系统行为约束：系统文件管理器只接受 `file://docs/storage/Users/currentUser/<顶层目录>` 形式的规范化 URI，且只能定位到白名单顶层目录（如 Download），无法进入更深的子目录。Qt 平台层会把公共用户文件根（`/storage/media/100/local/files/Docs` 等）下的物理路径映射为规范化 URI：「打开下载目录」折叠到顶层目录，「打开下载文件」保留完整文件路径交给系统选择打开方式。物理路径直接用 `OH_FileUri_GetUriFromPath` 转换的 URI 会被文件管理器拒绝，表现为什么都不发生。

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 找不到 Qt、JPEG 或某个第三方库 | 核对环境变量和 `.local/` 目录；首次准备应完成 Qt 和浏览器依赖两部分 |
| C++23 语法报错 | 核对 `OH_LADYBIRD_MODERN_CLANG_ROOT` 是否指向可处理这些语法的 Clang；不要只使用 SDK 的 Clang 15 |
| Cargo 提示离线缓存缺失 | 联网后重新执行两个带 `--locked` 的 `cargo fetch` 命令，再运行构建脚本 |
| SDK API 不一致或 Hvigor SDK 字段报错 | 当前基线使用 API 26；优先通过浏览器脚本构建，手动配置需显式指定三个 API 参数 |
| 提示原生库与 HAP 的 WebGL 配置不一致 | 重新执行所需配置的 `scripts/build-browser.sh`，让两部分一起更新 |
| 无法获取用户团队信息 | 在 DevEco 的签名配置中检查账号登录和网络；恢复后更新本地签名副本，再构建 |
| DevEco 已能签名，脚本仍报密钥库口令不正确 | 将成功构建工程根目录的 `build-profile.json5` 同步到 `.local/signing/browser-build-profile.json5`；CMake 会复制本地副本，旧副本会覆盖工程中的更新；保留旧副本并限制配置权限为 600 |
| 只有 unsigned HAP 或签名阶段失败 | 核对本地签名配置、所引用文件及设备授权；文件名包含 signed 也不能替代 SDK 签名验证 |
| 安装失败 | 核对设备连接、调试签名是否授权该设备、bundle 是否匹配，以及旧包与新包的签名是否兼容 |
| 安装报 `9568332 install sign info inconsistent` | 新旧包应用标识不同，见“开通跨应用粘贴”。卸载会清除应用数据，先确认是否需要保留 |
| 更新后 WebGL 仍然开启 | 更新安装保留设置；在“实验性功能…”关闭并完全重启 |
| 页面报告或画面看起来仍是旧版本 | 确认安装的是本次 HAP，完全停止后再启动，等待报告更新后重新采集 |
| 磁盘不足或链接进程被终止 | 检查磁盘和内存，保持 4 并发；清理前先保存需要保留的 HAP、记录和源码改动 |

## 范围与参考资料

本文描述当前开发调试包的编译、签名和安装流程。应用商店发布所需的正式签名、发布配置和审核流程尚未在这里建立。

现有真机已完成 WebGL 1 的 16 项、WebGL 2 的 28 项功能检查，以及各自三分钟持续绘制；完整一致性、部分上游未完成接口、上下文丢失恢复和性能基准仍待完成。具体结果以对应 HAP 的验收记录为准。

- [构建入口脚本](../scripts/build-browser.sh)
- [项目 README](../README.md)
- [实施状态](status.md)
- [Qt 和真机基线](stage0-validation.md)
- [浏览器与服务记录](stage2-browser-services-validation.md)
- [WebGL 验证记录](stage5-webgl-validation.md)

## 界面语言

界面支持英文、简体中文和繁体中文，跟随系统语言，做法与跟进上游的流程见 [localization.md](localization.md)。翻译表在 `l10n/`，构建时装到 `share/Lagom/ladybird/l10n/`。改动翻译后运行：

```bash
python3 scripts/l10n/make-zh-hant.py       # 由简体生成繁体，需要 pip install opencc
python3 scripts/l10n/catalog_checks.py     # 占位符检查
python3 scripts/l10n/test-localization.py  # 主机测试：选语言和查表
```

## 主机回归测试

不需要设备，覆盖子进程管理、合成器 IPC 超时恢复和 HTTPS 证书链绑定：

```bash
cmake -S probes/process-host -B build/host-tests -G Ninja \
  -DOPENSSL_ROOT_DIR="$(brew --prefix openssl@3)"
cmake --build build/host-tests
ctest --test-dir build/host-tests --output-on-failure
```

找不到主机 OpenSSL 3 时只跳过 `certificate-binding`。

## 设备诊断开关

`OH_LADYBIRD_ENABLE_DIAGNOSTICS`（默认关闭）控制 NativeImage 共享探针和共享显示生命周期检查是否进入安装包。`scripts/build-browser.sh` 对 `*-smoke` 和 `ohos-browser-webgl-shared-gpu` 默认开启，其余默认关闭；可用环境变量 `OH_LADYBIRD_DIAGNOSTICS=ON|OFF` 覆盖。`collect-native-image-sharing.py`、`collect-shared-display-lifecycle.py` 需要开启诊断的包。
