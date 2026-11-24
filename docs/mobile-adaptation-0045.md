# 手机与平板模拟器适配复测 · 2026-11-25

平板恢复到真正的 Ladybird 欢迎页，横竖屏切换保持同一浏览器进程。手机安装成功，同一进程能显示并旋转能力提示页；该镜像不提供原生子进程，网页浏览仍不可用。此前的安装拒绝和标题栏 SIGABRT 见 [修复前实测](emulator-validation-2026-11-25.md)。

## 设备声明与回退

- 检查生成的 `hap/harmonyos-build/entry/src/main/module.json5` 和签名包内的 `module.json`，浏览器设备列表均为 `["2in1","phone","tablet"]`，QAbility 方向为 `auto_rotation_restricted`，遵循系统旋转锁。独立探针仍仅声明 2in1。
- 两台模拟器均回报 `const.SystemCapability.Window.SessionManager=true` 和 `const.SystemCapability.Ability.AbilityRuntime.Core=true`。包内没有额外的 required SysCap 清单。具体功能还须查询运行时：手机上 `OH_Ability_IsNativeChildProcessSupported()` 为假，初次诊断记录 `nativeChildProcessSupport / 801`，RequestServer 无法启动。适配包在加载引擎前显示原因，保留进程隔离。平板能创建服务和网页视图。
- Qt 使用实际设备类型、平板桌面模式及主窗口状态。2in1 与桌面模式平板统一查询 getWindowStatus，仅在 FLOATING 或 MAXIMIZE 时设置按钮；手机、全屏、分屏、最小化及未知状态跳过。查询或设置的 JS 异常记录警告后返回。同步窗口装饰、标题拖动和阴影调用局部降级，置顶与圆角的 Promise 拒绝通过日志回调收尾。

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

从仓库根目录运行。实测 Qt 前缀为 `build/mobile-adaptation-0045/qt`。追加 2in1 守卫后的插件 SHA-256 为 `e99d813649fc7f393ff59970333567e1b6be966d953bfe9ce07f063a2455246b`。前缀与当前签名 HAP 内插件的 ELF Build ID 均为 `ae2db5690551fd6ac5eebe553ccd6de1c12505aa`。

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

上述四张手机和平板截图对应首轮普通适配包 `09cad81080c21dc3e3850632e9b2ca298e16b6a9602da5344ec024e1ccae70bc`。追加 2in1 守卫后，当前普通适配包 SHA-256 为 `d3426d48101176b1185694d5ee88697bce883a71a8ecde741c62220b041f51c7`，通过 SDK 验签、98 个 arm64 库和 152 个资源检查。路径为 `build/mobile-adaptation-0045/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`。两台模拟器均已回装当前包，手机能力提示页含零个网页视图，平板 Welcome 浏览器窗口含两个网页视图。原正式 HAP 与原 Qt 平台插件的校验值均与构建前相同。

## 子进程入口直测

在 API 26 手机、平板的前台 QAbility 内读取 ArkTS 能力，在应用主进程直接调用 C API。两台使用同一签名探针（SHA-256 `f161d3277a4651732052d46cf91e054109fcc4707f2a70069829c0fa0ef52370`），保留原应用包名、签名配置与权限。 [探针代码](evidence/mobile-0045/process-check/probe.c)

| 调用 | 手机 | 平板 |
| --- | --- | --- |
| ArkTS isArkChildProcessSupported / isNativeChildProcessSupported | false / false | true / true |
| C OH_Ability_IsNativeChildProcessSupported | false | true |
| 设置隔离模式 / 设置独立 UID | 0 / 0 | 0 / 0 |
| OH_Ability_StartNativeChildProcessWithConfigs | 16010004，子 PID −1 | 0，子 PID 3695 |
| OH_Ability_CreateNativeChildProcessWithConfigs（Binder 入口） | 16010004 | 首选入口成功，未调用 |

手机 ProcessMgr 日志中 StartChildProcess 与 CreateNativeChildProcess 的内部错误均为 2097264。此前的 801 来自项目 ChildProcessManager::initialize() 将布尔查询 false 映射为 NCP_ERR_NOT_SUPPORTED。直接创建的原始回执见[手机](evidence/mobile-0045/process-check/phone.txt)和[平板](evidence/mobile-0045/process-check/tablet.txt)。

- 本机 DevEco SDK 26.0.0.105 的 `native/sysroot/usr/include/AbilityKit/native_child_process.h` 第 52–105 行区分 801（不支持）、16010003（服务故障）、16010004（多进程模式关闭）、16010005（从子进程再创建）和 16010006（达到子进程上限）。第 448、528 行分别声明带配置的启动接口及布尔能力查询。前台手机两次均被多进程模式策略拒绝，未取得子 PID，也未返回权限、服务或配额错误。公开接口没有给出商业镜像采用该策略的内部开关。
- 同一 SDK 的 `ets/api/@ohos.app.ability.childProcessManager.d.ts` 第 59–64、125–130、160–165 行列出 PC/2in1 与平板作为支持设备。对其他设备，旧 ArkTS 创建入口声明 16000061，带参数的 ArkTS 和 Native 入口声明 801。上述为 ArkTS 接口约定；本次两个 C 入口的实际返回值见表。两机的 AbilityRuntime.Core 均为 true，具体能力查询结果不同。
- 鸿蒙模块配置文档 `module-configuration-file` 的 isolationProcess 条目规定，独立 UIAbility 仅支持 2in1、tablet；ExtensionAbility 的此配置限系统应用的 sys/commonUI 类型。结合 ArkTS 两项能力查询及独立 UID Native/Binder 两条实测路径，当前手机镜像未发现可承载第三方浏览器网络和网页服务的受支持隔离入口。手机截图只验收本地能力说明界面。

## 2in1 分屏验证

在本机 MateBook Pro 模拟器（127.0.0.1:15285，设备回报 emulator / 2in1 / API 26）安装当前适配包。自由窗模式 102、2280×1710 px；通过系统 Meta+左方向键切入左分屏后，窗口模式 100、1549×1955 px。前后 PID 3485、窗口 ID 73，分屏回焦后 Qt 客户区 815×1029，标题为 Welcome - Ladybird。源码对分屏执行跳过按钮设置的分支。运行时验证覆盖自由窗与分屏，全屏和最小化仅核对代码路径。 [2in1 分屏截图](evidence/mobile-0045/2in1-split.jpeg)

## 手机进程方案（设计与估算）

**建议按运行时能力选择后端。** 支持 Native Child Process 的设备沿用现有 Ladybird 多进程架构。对本次 API 26 手机镜像，保留可离线打开的本地只读欢迎／帮助，明确标注网页引擎不可用。横竖屏和系统栏仍可验收本地界面；网页验收须另有 WebContent 子进程和实际页面加载记录。

### 普通 HAP 可用哪些入口

本次普通适配包的签名 profile（构建验证目录中的 `profile.p7b`）记录了包名 `moe.kiwi.ladybird`、APL `normal`、应用特征 `hos_normal_app`、profile 类型 `debug`。调试签名没有授予系统应用身份。以下判断以本机 DevEco SDK 26.0.0.105 为准，声明路径均相对 `sdk/default/openharmony/ets/api/`。

| 入口 | 准入、调度和对本项目的结论 |
| --- | --- |
| ArkTS 子进程 | `@ohos.app.ability.childProcessManager.d.ts` 的 `startChildProcess` 和 `startArkChildProcess` 均限定 PC/2in1、tablet。应先查 `isArkChildProcessSupported()`。前台同签名探针在手机上查询 ArkTS、Native 均为 false，平板均为 true。手机实际调用的是两个 Native 创建入口，均返回 16010004（多进程模式关闭）；没有 ArkTS 创建调用的实测回码。切换入口语言或增加配额均缺少依据。见[子进程入口直测](#子进程入口直测)。 |
| 系统按需调度 | 普通应用可为延时任务声明 `workScheduler` 扩展，在支持 `SystemCapability.ResourceSchedule.WorkScheduler` 的设备上用 `startWork(WorkInfo)` 登记条件。由调度器决定何时调用 `onWorkStart`，超时或取消可触发 `onWorkStop`。接口没有给前台标签页按需立即创建、持续持有渲染器或取得隔离 UID 的约定。依据为 `@ohos.resourceschedule.workScheduler.d.ts`、`@ohos.WorkSchedulerExtensionAbility.d.ts`。 |
| 独立 UIAbility／隔离扩展 | 华为《module.json5 配置文件》中，`abilities[].isolationProcess` 仅适用于 2in1、tablet；`extensionAbilities[].isolationProcess` 仅对系统应用的 `sys/commonUI` 生效。当前签名无此身份。即便组件获独立 PID，还须单独证明 UID、文件访问和网络权限符合服务策略。见该文档两个同名字段及 `extensionAbilities.type` 表。 |
| 可连接的后台服务 | `@ohos.app.ability.AppServiceExtensionAbility.d.ts` 的 Constraints 明列仅支持 2in1，且企业应用须申请 ACL 权限 `ohos.permission.SUPPORT_APP_SERVICE_EXTENSION`。普通手机 HAP 添加声明无法取得这两项准入条件。 |

### 线程化改变的安全边界

ArkTS Worker 提供独立的 JS 执行环境，TaskPool 调度并发任务（SDK 的 `@ohos.worker.d.ts`、`@ohos.taskpool.d.ts`）。把原生 WebContent 或 ImageDecoder 放入这些执行环境所调用的 C++ 线程，仍与 UI 共用地址空间、进程凭据和文件描述符表。网页或图片触发的原生内存破坏可波及其他标签、浏览记录及持网络权限的宿主。原生崩溃会终止整个应用，现有按子 PID 终止、回收和重启单个服务的路径也会失效。各服务要求见[平台识别与沙箱模型](security-model.md)。

线程化还须逐项重构原先每进程一份的全局变量、单例、分配器状态、事件循环和关闭顺序。消息队列、锁与线程局部状态可以管理所有权和数据竞争，但无法阻止同进程任意内存访问。建议只把可信的本地帮助索引等任务交给线程；处理不可信网页和媒体继续要求操作系统执行隔离。

### 推荐路线、改动范围与人日

以下为一名熟悉现有移植的工程师、复用现有构建和模拟器的增量估算。各路线独立估算，平台新增能力、准入审批及等待镜像的时间另计。

| 路线 | 改动和验收门槛 | 估算 |
| --- | --- | --- |
| 近期交付 | 保持手机 UI 按能力进入本地帮助；复核能力文案、零网页视图及横竖屏避让。支持设备沿用当前启动链，回归真实网页。 | 1–2 人日复核 |
| 新官方入口的可行性探针 | 出现明确面向普通手机 HAP 的官方入口后，用相同签名在前台按需启动，验证可传已连接 IPC 文件描述符、子 PID／UID、文件和网络访问、系统回收与重新连接。WebContent／ImageDecoder 必须满足独立 UID，RequestServer／MediaServer 保持其既有权限。任一关键条件失败即停在探针阶段。 | 2–4 人日；当前没有可排期的入口 |
| 探针通过后接入 Ladybird | 在 `platform/ohos/` 的 `ChildProcessManager` 和 `BrowserProcessBridge` 接入后端，在 `NativeServiceBootstrap`、`NativeServiceEntry` 适配参数和 IPC，在 `ServiceSandbox` 保留逐角色校验；按接口调整 HAP 声明及手机 UI 路由。回归多标签、解码、网络、Compositor、子进程崩溃恢复，以及手机／平板／2in1。 | 接入 5–8 人日，回归 3–5 人日 |
| 产品另选系统网页引擎 | 若接受手机使用 ArkWeb，可单独评估系统 Web 组件的可用性，接入手机页面、导航和生命周期。验收明确标注 ArkWeb，独立记录加载结果；该路线不交付手机版 Ladybird 引擎。 | 基本页面原型 3–5 人日，未含完整浏览器功能对齐 |
