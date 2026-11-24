# 手机与平板模拟器适配复测 · 2026-11-25

平板恢复到真正的 Ladybird 欢迎页，横竖屏切换保持同一浏览器进程。手机安装成功，同一进程能显示并旋转能力提示页；该镜像不提供原生子进程，网页浏览仍不可用。此前的安装拒绝和标题栏 SIGABRT 见 [修复前实测](emulator-validation-2026-11-25.md)。

## 设备声明与回退

- 检查生成的 `hap/harmonyos-build/entry/src/main/module.json5` 和签名包内的 `module.json`，浏览器设备列表均为 `["2in1","phone","tablet"]`，QAbility 方向为 `auto_rotation_restricted`，遵循系统旋转锁。独立探针仍仅声明 2in1。
- 两台模拟器均回报 `const.SystemCapability.Window.SessionManager=true` 和 `const.SystemCapability.Ability.AbilityRuntime.Core=true`。包内没有额外的 required SysCap 清单。具体功能还须查询运行时：手机上 `OH_Ability_IsNativeChildProcessSupported()` 为假，初次诊断记录 `nativeChildProcessSupport / 801`，RequestServer 无法启动。适配包在加载引擎前显示原因，保留进程隔离。平板能创建服务和网页视图。
- Qt 从系统 deviceInfo 读取类型。2in1 主窗口继续执行原有标题按钮设置；平板还需处于桌面模式，且窗口状态为 FLOATING 或 MAXIMIZE。手机与普通平板跳过调用。窗口关闭时跳过，查询状态或设置按钮抛出 JS 异常时记录警告并继续。相邻的窗口装饰、标题拖动、阴影同步调用同样局部降级，置顶和圆角的 Promise 拒绝通过日志回调收尾。保留原有主/子窗口及设备模式限制。2in1 本轮做了代码路径核查，未执行设备回归。

## 两台模拟器、四个方向

DevEco Emulator 26.0.0.402，HarmonyOS 7.0.0.107、API 26、arm64。通过宿主监听进程和启动参数确认本机端口 15281、15283，随后在对应端口读回 phone/emulator、tablet/emulator。系统开启自动旋转后采集。截图为完整显示屏，未裁剪。下表的顶部、底部是系统栏占据的物理像素；Qt 客户区与额外安全边距是逻辑单位，边距顺序为左、上、右、下。

| 实例与截图 | 显示屏 px | 顶部 / 底部 px | Qt 客户区，DPR | Qt 安全边距 |
| --- | --- | --- | --- | --- |
| [手机竖屏](evidence/mobile-0045/phone-portrait.jpeg) | 1320×2856 | 136 / 98 | 377×749，3.5 | 0, 3, 0, 0 |
| [手机横屏](evidence/mobile-0045/phone-landscape.jpeg) | 2856×1320 | 0 / 98 | 816×349，3.5 | 42, 0, 0, 0 |
| [平板横屏](evidence/mobile-0045/tablet-landscape.jpeg) | 2880×1920 | 78 / 56 | 1440×893，2 | 0, 0, 0, 0 |
| [平板竖屏](evidence/mobile-0045/tablet-portrait.jpeg) | 1920×2880 | 78 / 56 | 960×1373，2 | 18, 0, 0, 0 |

手机 PID 5688、焦点窗口 30，两个方向都显示完整能力提示。手机横屏时状态栏位于隐藏窗口列表，Z 序为 −1，全屏截图也没有状态栏；底部手势区从 y=1222 开始。手机竖屏可用高度为 2622 px，横屏为 1222 px，均与 Qt 高度乘 3.5 在逻辑尺寸取整范围内一致。手机浏览器工具栏和网页区域仍待支持原生子进程的手机环境验证。

平板 PID 5817、焦点窗口 37，两次 loader 记录均包含 Ladybird::BrowserWindow、Welcome 标题和两个网页视图。横屏可用高度 1786 px，竖屏 2746 px，分别等于 Qt 高度乘 2。截图中标签、地址栏及欢迎页按钮均在状态栏与底部手势区之间。采集后两台实例均已停止。未操作真机、卸载或清数据。

## 独立产物与复现

从仓库根目录运行。实测的完整 Qt 前缀为 `build/mobile-adaptation-0045/qt`，平台插件 SHA-256 为 `b67662a202630ec4a3fc4ea577931c6a89d2954a18721e32033f39d9655eb354`。前缀插件与 HAP 内剥离符号后的插件均有 ELF Build ID `f58c0d5bea6ce07825883de728c6730610d0c7f7`。

以下命令在新目录复建普通适配包，复用已验收的 0045 普通引擎。对硬解批量构建，可直接导出实测前缀；完整构建入口 scripts/build-browser.sh 会把同一前缀传给原生前端和 HAP 工程。每种配置使用各自的 OH_LADYBIRD_CORE_BUILD 和 OH_LADYBIRD_PACKAGE_BUILD。

```bash
set -eu
out=$(mktemp -d "$PWD/build/mobile-repro.XXXXXX")
export OH_LADYBIRD_QT_OHOS_PREFIX="$out/qt"
export OH_LADYBIRD_QT_HOST_PREFIX="$PWD/.local/qt-host-6.12.0"
cp -a "$PWD/.local/qt-ohos-6.12.0" "$OH_LADYBIRD_QT_OHOS_PREFIX"
bash scripts/build-qt-ohos-platform.sh
studio=/Applications/DevEco-Studio.app/Contents
export DEVECO_SDK_HOME="$studio/sdk" OHOS_SDK_ROOT="$studio/sdk/default/openharmony"
export NODE_HOME="$studio/tools/node" JAVA_HOME="$studio/jbr/Contents/Home"
export QT_HARMONYOS_HVIGOR="$studio/tools/hvigor/bin/hvigorw"
export HVIGOR_USER_HOME="$PWD/.local/hvigor" npm_config_cache="$PWD/.local/npm"
native="$PWD/build/accept-0045-normal/native"
cmake --preset ohos-browser -B "$out/hap" -DOH_LADYBIRD_CORE_BUILD="$native" \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build "$out/hap" --target qt_widgets_probe_make_hap --parallel 4
hap="$out/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap"
bash scripts/verify-browser-release.sh "$hap" "$native" "$out/verification"
```

本次普通适配包 SHA-256 为 `09cad81080c21dc3e3850632e9b2ca298e16b6a9602da5344ec024e1ccae70bc`，通过 SDK 验签、98 个 arm64 库和 152 个资源核对。产物在 `build/mobile-adaptation-0045/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`，原始窗口表、loader JSON、SysCap 回读和验签报告在同一构建根目录。原正式 HAP 和原 Qt 平台插件的构建前后 SHA-256 均相同。
