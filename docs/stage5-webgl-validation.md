# WebGL 接入与真机诊断

更新：2026-10-05。**实验性 WebGL 1 / 2 已接入；WebGL 2 真机 28 项功能检查及三分钟持续绘制通过，普通浏览器默认关闭。**

## 使用方法与先前基础验收

右上角浏览器菜单 → **实验性功能…** → **启用 WebGL 1 / 2（实验性）** → 确认开启 → 完全退出并重新打开浏览器。
取消不会开启；关闭后也需重启，恢复绘图进程的独立 UID 隔离。

- 默认关闭：真实网页 `getContext('webgl')` 返回 null，未进入 Compositor EGL 创建路径；14 项检查通过。
- 确认流程：实际 Qt 菜单、勾选框与“取消／确认开启”按钮均已执行；取消保持关闭，确认只保存设置，重启前策略不变。
- 开启后：真实 ANGLE / HUAWEI Maleoon 916 GPU 上下文、着色器编译／链接、三角形绘制、清屏与中心像素回读、resize、无效 shader／enum 拒绝全部通过，14 项检查 PASS。实际中心像素为 `[0,128,255,255]`。
- 先前关闭基线：普通包冷启动 13 项检查 PASS；UI PID 36587，WebGL 保存值与生效值均为 false，Compositor 恢复独立 UID，欢迎页正常。
- 普通包和开发诊断包均为 96 个 arm64 库、46 个资源，SDK 签名与全部 96 个原始 ELF 关键段比对通过。两包的 Compositor、ANGLE、进程策略、LibWeb／LibCompositing／LibWebView 和原版 Qt 前端共 8 个后端库字节完全相同。

已实际查看 GPU 绘制窗口和两个原生设置／确认对话框截图。真机全局屏幕仍在屏保，确认操作由仅编入开发诊断包的 Qt 控件驱动完成；普通包不包含该自动操作，也不自动导航诊断页面。

冻结记录：

| 产物 | 大小／SHA-256 | 运行范围 |
|---|---|---|
| `browser-webgl-experimental-v3-signed.hap` | 244,013,710 字节；`59d5fbfd2ff59c84cee2bacc6d62c354b4d5a8c6a4baffe53c12f42a54aba99b` | 开发诊断：实际确认／取消／关闭，以及 WebGL 1 基础绘图 |
| `browser-webgl-experimental-normal-signed.hap` | 243,941,056 字节；`2471cd971d1c2de42a5b59635b3cca1f86832657c1c80de5e87bb1a022173560` | 先前普通浏览器基线，运行时 WebGL 关闭，无诊断自动操作 |

聚合证据：`build/stage1/browser-webgl-experimental-acceptance.json`；对应 `*-artifact.json`、`*-build-evidence.json`、`*-elf-comparisons.json` 与 `*-runtime/` 保留实际检查、配置、输入指纹和截图。
这份早期验收仅涵盖上述基础功能；下节记录本次扩展验证。尚未宣称 WebGL 完整一致性或整个移植完成。

## 本次 WebGL 2 实现与真机验证

用户要求优先实施 WebGL 2，并明确要求真机验证；WebRTC 暂不实施。新版本沿用默认关闭的实验性入口，确认记录版本升级为 2，旧版仅 WebGL 1 的开启记录不会自动启用新功能。

实现修改：

- 移除 OHOS 仅允许 WebGL 1 的限制；WebGL 2 选择 ES3 EGL 配置并请求真正的 GLES 3 上下文。创建后查询实际 `GL_MAJOR_VERSION`，不满足 GLES 3 就返回失败，不回退成 WebGL 1。
- 沿用真实 ANGLE → 原生 HUAWEI GPU → CPU 像素回读／网页合成路径及 WebGL 2 的 framebuffer、read-buffer、PBO 与像素打包状态恢复。没有新增平台别名或伪造渲染能力。
- 版本查询使用 WebGL API／GLSL API 版本前缀，并保留实际驱动版本；实际 WebGL 2 报告 GLES 3.0.0／GLSL ES 3.00，renderer 为 `ANGLE (HUAWEI, Maleoon 916, OpenGL ES 3.2)`。
- 普通包不包含自动导航或自动确认。`--validate-webgl2` 仅在专用诊断包中运行真实网页和实际 Qt 设置控件。

本次实际结果：

- **28 项真实网页检查全部 PASS，开启状态收集器 17 项 PASS。** 其中包含原有 16 类功能，以及 GLSL 3.00／整数 uniform、VAO／instancing、3D／数组贴图、MRT、多重采样 resolve、UBO、transform feedback、缓冲区复制、PBO 像素读取、sampler、GPU fence／occlusion query 等 12 类新增功能。判断依据是实际像素或 GPU 缓冲区结果。
- 连续绘制 **180,012 ms**，**7,634 次变色绘制与实际像素读取**，期间 **76 次缩放**。这是定时器驱动的功能检查，不是性能或 FPS 测试；未观察到服务失败。
- 真实能力查询得到：8 个 draw buffers、3D 最大边长 2048、2048 个数组层、65536 字节 uniform block；实际多重采样为 4 samples。
- **关闭／确认流程 16 项检查 PASS**：关闭时 `getContext('webgl')` 和 `getContext('webgl2')` 均为 null；实际取消保持关闭，确认保存开启但须重启。开启检查中的关闭操作保存 false，运行中策略仍为 true。
- **普通包已安装，13 项检查 PASS**：UI PID **12812**，欢迎页 `Welcome - Ladybird`，保存值与运行值均为 false，Compositor 恢复独立 UID，全部诊断开关 OFF。已查看实际普通浏览器 QWidget 截图。
- 两包均通过 SDK 签名、96 个 arm64 原始 ELF 关键段比对、46 个资源检查；9 个真实后端库完全相同。冻结代码输入与该次验收时的实现一致。

第一轮有 27／28 项通过，唯一失败是验证代码错误地要求 occlusion query 返回 boolean。依据 [Khronos WebGL 2 查询对象定义](https://registry.khronos.org/webgl/specs/2.0.0/#3.7.12)，`QUERY_RESULT` 返回 GLuint；第二轮改为严格检查数字 1，实际报告 `queryResultType: number`，通过。未为此修改产品实现。第一轮 HAP、失败检查和 `browser-webgl2-validation-v1-outcome.json` 保留。第一轮关闭状态收集器执行时确认流程已经保存 true，因此其“保存值应为 false”预期失败；第二轮显式核对“已确认保存、当前仍关闭”的真实状态。

| 冻结产物 | 大小／SHA-256 |
|---|---|
| `browser-webgl2-validation-v2-signed.hap` | 244,033,504 字节；`718323c6e567ed45b687cd8a62f9655897afded189493fba8fe186c01b4b8050` |
| `browser-webgl2-normal-v1-signed.hap` | 243,939,064 字节；`bbc9bab8a69c0ce1350d931a0a47e6877421438a960f2d09ae0840a82cedb133` |

聚合证据：`build/stage1/browser-webgl2-validation-acceptance.json`；两包 `*-artifact.json`、输入指纹、签名与原始 ELF 记录，以及诊断包 `*-consent-runtime/`、`*-enabled-runtime/`、普通包 `*-runtime/` 均保留。

**实验性支持范围：** 本次接受上述真实 WebGL 2 功能和启停策略，未接受完整 Khronos 一致性或所有网站兼容性。固定上游仍有标记为 FIXME 的接口，包括 PBO 贴图上传的偏移重载、`copyTexSubImage3D`、`getFragDataLocation`、部分对象有效性判断、sampler／transform-feedback／indexed 参数查询；涉及这些接口的网站仍可能失败。上下文丢失／驱动重置恢复、性能基准与 GPU 零拷贝合成尚未验收。

## 实际网站验证：zhuoyuan.li

用户要求打开 `https://zhuoyuan.li/`。原普通包默认关闭 WebGL，网站实际显示“Your browser couldn’t open the 3D workbench”。通过真实 Qt 菜单的取消／确认流程开启后，普通浏览器冷启动获得真正的 WebGL 2／GLES 3.0.0 ANGLE 上下文，随后实际截图显示 3D 书桌、书架、地球仪、显示器、台灯、书本与日历。

实际普通包 PID **25408**，启动／窗口／服务检查 **12 项 PASS**，未观察到服务失败；当前 WebGL 保存值与运行值均为 true。此记录仅接受首页 3D 场景显示，未接受完整交互或性能测试。新用户缺失或无效的确认记录仍默认关闭。

为打开指定网址，普通启动入口接收 Qt 官方 `io.qt.appArgsJson` 中的一项 HTTP(S) URL，并拒绝含凭据或其他协议的输入；未指定网址时保持原默认启动。补丁 `0029-ohos-open-website-before-welcome.patch` 让 OHOS 的明确 HTTP(S) 请求优先显示，欢迎页保留在后面，解决原来欢迎页挡住目标标签的问题。

普通冻结包 `browser-open-url-v2-signed.hap`：243,947,310 字节，SHA-256 `bba5502b8dc40eff6735c2d3bb9bfbf17fd34b5a1a99a9627c47769271e1a37b`；SDK 签名、96 库、46 资源和原始 ELF 关键段检查通过。与先前 WebGL 2 验收包相比，8 个 GPU／引擎后端库完全相同，仅 LibWebView 的启动标签顺序改变。

证据：`build/stage1/zhuoyuan-li-runtime/acceptance.json`、`enabled-observed/` 和 `browser-open-url-v2-artifact.json`。普通包全部诊断编译开关关闭。启动调用示例：

```sh
hdc -t 3BT0226106000273 shell aa start -a QAbility -b org.ohladybird.qtprobe -m entry --ps io.qt.appArgsJson '["https://zhuoyuan.li/"]'
```

## 先前 WebGL 1 扩展验证与修复

用户要求先验证 WebGL 1，WebGL 2 保持未开放。本次在同一 HAD-W32 真机的真实网页、正式 Compositor 与原生 ANGLE/GLES 路径中执行检查。

第一轮扩展验证在 Canvas2D 画布作为贴图源时发生 WebContent 崩溃：`LibGfx/CanvasCommandList.cpp:56`。此前四项检查通过，整体明确记为 FAIL；网页最后的 RUNNING 标题不能视为成功。失败包、私有日志和检查记录保留在 `browser-webgl1-validation-v1-*`。

已查明 `PaintStyle` / `SolidColorPaintStyle` 的 RTTI 在 LibWeb 中为 LOCAL HIDDEN，在 LibGfx 中为 WEAK DEFAULT；跨模块类型识别失败，触发绘图样式断言。补丁 `0027-ohos-paint-style-shared-rtti.patch` 在 OHOS 下为整组共享绘图样式恢复默认可见性。修复后 ELF 类型符号为 WEAK DEFAULT，原来失败的真实 Canvas2D → WebGL 贴图及翻转方向检查通过。

修复版的结果：

- **16 项网页功能检查全部 PASS，收集器 17 项全部 PASS。** 实际检查零初始化、着色器编译／链接、索引三角形、数组贴图、Canvas2D 贴图和 flipY、离屏 framebuffer 回读、深度遮挡、stencil 遮罩、透明混合、resize、无效 shader／enum、buffer 越界拒绝、100 次资源创建／删除，以及 4 个额外画布上下文。
- 连续绘图 **180,007 ms**，执行 **7,561 次改变颜色后的绘制／像素回读**，期间 **75 次改变画布尺寸**；像素与 GL 错误检查通过，未观察到页面或服务失败。这是定时器驱动的功能稳定性检查，不是 FPS 基准。
- 开启前真实网页返回 null；实际 Qt 取消保持关闭，确认仅保存开启值、重启后生效。开启测试中的实际关闭操作保存 false，当前运行策略仍为 true，验证了须重启生效。
- 已查看完整的实际浏览器 QWidget 截图：16 项结果全部显示通过，蓝色三角形与红色背景正确。
- 修复诊断包与普通包的 **9 个实际后端库完全相同**，包含 LibGfx、LibWeb、Compositor 和两份 ANGLE。两包的 SDK 签名、96 库、46 资源、全部原始 ELF 关键段比对均通过。

已安装修复后的普通包：UI PID **57028**，欢迎页 `Welcome - Ladybird`，13 项检查全部 PASS；保存值与本次运行值均为 false，Compositor 恢复独立 UID，所有诊断编译开关均为 OFF。已查看实际普通浏览器窗口截图。

冻结包：

| 产物 | 大小／SHA-256 |
|---|---|
| `browser-webgl1-validation-v2-signed.hap` | 244,014,598 字节；`18bde975ce1db619f224571845ff09486cf2906dc3933f50f1a405cab25172f5` |
| `browser-webgl1-validated-normal-signed.hap` | 243,939,600 字节；`1d66803bdd5fee0c116aad3e3eb46a4f678b0426c81675a1840f7912912e346d` |

诊断证据：`build/stage1/browser-webgl1-validation-v2-artifact.json`、`browser-webgl1-validation-v2-enabled-runtime/`、`browser-webgl1-validation-v2-consent-runtime/` 和 `browser-webgl1-validation-v2-backend-comparison.json`。

最终聚合证据：`build/stage1/browser-webgl1-validation-acceptance.json`；普通包记录为 `browser-webgl1-validated-normal-artifact.json` 和 `browser-webgl1-validated-normal-runtime/`。冻结代码输入均与最终源码指纹相符。

**范围限制：** 尚未运行完整 Khronos WebGL 一致性套件。该版本未提供 `WEBGL_lose_context`，上下文丢失／驱动重置恢复没有验证；本次也不接受性能基准、WebGL 2 或整个移植完成。

## 已实现

- 固定 ANGLE `chromium_7258` / `79ac1a8cd767a32cce6401203e20c4bd4ca4d539`，使用实际着色器翻译器、GL 前端与原生 EGL/GLES 后端。
- 新增独立 OHOS 平台识别、POSIX 工具接口和真实 SDK EGL/GLES 库句柄加载，不使用 Linux／Android 平台别名。
- 两个实际 arm64 库为 `libohangle-egl.so`、`libohangle-gles.so`，保留系统 EGL/GLES 驱动的原名称；SDK STL 策略不变。
- 固定 WebKit 的 GN 转 CMake 工具与 PLY 3.11 的下载校验值；构建脚本使用 4 个任务，并记录实际依赖和库 SHA-256。
- Compositor 的 WebGL 1 / 2 使用真实 ANGLE 上下文、GPU 离屏 framebuffer 和上游像素回读路径；网页合成继续使用 CPU。
- 原生上下文必须请求稳健缓冲区访问，不接受取消此属性的回退。依据 [EGL EXT 规范](https://registry.khronos.org/EGL/extensions/EXT/EGL_EXT_create_context_robustness.txt)及 EGL 1.5 的对应属性。
- 增加经过启动身份校验的 Compositor 诊断帧：最多 32 条，每条不超过 2048 字节。父进程拒绝其他角色的诊断及无效帧；原有错误／断言上报保留。
- 专用诊断页面仅在 smoke 包中运行真实 `canvas.getContext('webgl')`、着色器编译／链接、三角形绘制、清屏／中心像素回读、resize 和错误参数拒绝。失败明确显示 FAIL。

## 早期隔离进程诊断（保留失败结果）

设备：HAD-W32 / MateBook Pro 二合一，arm64，API 26。

独立 UID 诊断包的 96 个库依赖／RPATH 检查通过；第一轮签名及 46 个资源文件（2,258,924 字节）检查通过。
此前应用主进程与隔离 Compositor 的实际对照如下：

| 调用位置 | 实际结果 |
|---|---|
| 应用主进程 PID 60263 / UID 20020265 | `/system/lib64/libEGL.so` 的真实入口可用；默认 display 存在；`eglInitialize` 成功，EGL 1.4，`eglGetError` 为 12288（EGL_SUCCESS） |
| 同次隔离 Compositor PID 60619 | ANGLE 可加载；真实系统 `eglGetDisplay` 返回 EGL_NO_DISPLAY，原生错误查询返回 0；ANGLE 因此返回 EGL_NOT_INITIALIZED |
| 真实网页 | `getContext('webgl')` 返回 null，标题为 `OH-Ladybird WEBGL1 FAIL`，没有执行着色器绘制验收 |

此前修复了新后端漏报 `EGL_ANGLE_platform_angle_device_type_egl_angle` 引起的 EGL_BAD_ATTRIBUTE。
原生函数解析改为优先从 SDK 库的实际句柄查询，避免同名 ANGLE 导出干扰核心入口解析。

14 项浏览器检查中 11 项通过，预期页面标题、真实 ANGLE 上下文与 WebGL 绘制三项失败。
窗口、事件循环、服务拓扑、启动身份、独立 UID 与资源检查通过，未观察到服务崩溃。
这些结果证明两个进程中的 EGL 可用性不同；厂商驱动加载失败的更细原因尚未由系统日志确认。

最新默认关闭策略的重跑（主进程 PID 65286、隔离 Compositor PID 511）得到相同结果。
主进程的真实 EGL 扩展查询包含 `EGL_EXT_create_context_robustness` 和 `EGL_KHR_surfaceless_context`；这只证明扩展声明，尚未证明子进程的稳健上下文创建或绘制。
冻结包 `browser-webgl-isolated-signed.hap` 的 96 库、46 资源及 SDK 签名检查通过，运行状态仍明确为 FAIL。

证据：

- `build/stage1/browser-webgl-uid-diagnostic-runtime/`：自己的应用私有报告、日志、截图和检查结果。
- `build/stage1/browser-webgl-candidates.json`：失败候选包的大小／SHA-256，全部标为未验收。
- `build/stage1/angle-native-build.json`：真实 ANGLE 构建记录；编译成功不代表运行通过。
- `build/stage1/browser-webgl-policy-off-runtime/`：最新默认隔离策略的重跑与 EGL 扩展报告。
- 首次签名包与静态／资源检查：`browser-webgl-first-*`。

## 实验性开关与 Compositor 策略

`OH_LADYBIRD_WEBGL_COMPOSITOR_SHARED_SANDBOX` 仅打包可选择的实验性能力，运行时仍默认关闭。
用户确认并重启开启后，仅 Compositor 使用 NCP NORMAL / 应用 UID，仍是单独的受平台管理进程，但共享应用私有文件与网络权限。
WebContent、WebWorker、ImageDecoder 继续使用 NCP ISOLATED / 独立 UID，启动令牌、角色／FD 校验与退出监控保持生效。

用户于 2026-10-05 确认：作为实验性功能实现，默认关闭，由使用者确认后自行开启。编译此能力不会自动改变隔离策略。

运行时设置位于浏览器菜单的“实验性功能…”：首次及再次开启均显示中文确认，说明绘图进程获得应用数据与网络权限，以及可能的异常；取消不会保存开启状态。设置保存在应用私有 JSON，须同时具备布尔开启值和当前版本的确认记录。缺失、无效或旧版本记录均关闭。

启停均在完全退出并重新打开浏览器后生效。UI 在启动前固定本次策略，经过身份／令牌校验的 NCP 参数将设置传给 Compositor；其他角色保持原策略。关闭时 `getContext('webgl')` 和 `getContext('webgl2')` 均返回 null，并在任何 EGL 调用前拒绝上下文。网页没有修改此开关的接口。

已实测 NORMAL Compositor PID 35470 / UID 20020265，与 UI PID 35313 的 UID 相同，真实 SO_PEERCRED 查询通过；ImageDecoder 与三份 WebContent 仍为各自独立 UID。此场景未启动 WebWorker，其固定策略保持 ISOLATED。
ANGLE 接口报告 EGL 1.5 / GLES 2.0.0，真实 renderer 为 `ANGLE (HUAWEI, Maleoon 916, OpenGL ES 3.2)`；此前系统 EGL 1.4 对照记录仍保留。

首次开启候选 v2 已取得真实 GPU 上下文，但遗漏 OHOS 的 CPU painting surface 分派，触发实际 `m_painting_surface` 断言并使页面崩溃。已补齐创建和呈现同步路径，v3 绘制通过，无同类失败。v2 HAP、失败日志和原始 ELF 对比保留为失败记录。

## 先前的 CPU 浏览器恢复记录

此前曾恢复关闭两个编译开关的普通 CPU 浏览器，UI PID 7420，欢迎页 12 项检查全部通过。
Compositor、WebContent 和 ImageDecoder 继续使用独立 UID。
截图改用 QSaveFile 原子保存；收集器检查每个 PNG chunk 的 CRC 与最终 IEND，避免读取到定时写入中的半幅文件。
已实际查看恢复包的完整 QWidget 欢迎页截图。

`browser-webgl-disabled-final-signed.hap` 的 SDK 签名、94 个 arm64 库、46 个资源和全部 94 个原始 ELF 关键段比对通过；
记录为 `build/stage1/browser-webgl-disabled-final-artifact.json`，运行证据为 `browser-webgl-disabled-final-runtime/`。
这份记录只接受普通 CPU 浏览器恢复，不接受 WebGL。

## 构建入口

```bash
# 默认仍为独立 UID；当前设备在此模式中无法创建 WebGL 上下文。
bash scripts/build-browser.sh ohos-browser-webgl-smoke

# 以下打包用户可选择的实验性能力；运行时仍默认关闭。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke

# 仅开发诊断：自动操作实际 Qt 确认控件，不用于普通浏览器。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --exercise-webgl-consent

# 扩展真机验证：16 项功能与三分钟持续绘制，仅用于开发诊断。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --validate-webgl1

# WebGL 2：28 项实际网页检查与三分钟绘制，仅用于开发诊断。
bash scripts/build-browser.sh ohos-browser-webgl-shared-smoke --validate-webgl2

# 对应的普通浏览器包不自动导航诊断页面。
bash scripts/build-browser.sh ohos-browser-webgl
bash scripts/build-browser.sh ohos-browser-webgl-shared
```

构建脚本对原生库和 HAP 显式设置同一能力，并校验配置一致性；只有用户确认保存的运行时开关决定是否采用实验性策略。
WebGL 1 / 2 的上述功能及三分钟持续绘制已通过；完整一致性、上游未完成接口、上下文丢失恢复、性能基准和 GPU 零拷贝合成仍待完成。
