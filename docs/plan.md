# Ladybird → HarmonyOS PC／二合一真机移植计划

## 目标与范围

### 首要目标

在 HarmonyOS PC／二合一 arm64-v8a 真机上运行原生 Ladybird 浏览器：Qt Widgets 浏览器 UI（若 Qt 6.12 HarmonyOS 真实机验证失败，则评估 ArkUI/XComponent 替代）、Ladybird C++/Rust 核心、受平台管理的 Native Child Process、进程间通信、网页绘制和基本桌面输入。

### 首个目标基线

- 设备：HarmonyOS PC／二合一真机。
- 系统/SDK：优先以 HarmonyOS 6.1、API 23+、DevEco/OpenHarmony SDK 6.1 为验证基线；开始前记录具体真机型号、系统版本、target SDK、签名与应用分发要求。
- ABI：arm64-v8a。
- UI 候选：Qt 6.12 for HarmonyOS（technology preview），复用 Ladybird 现有 Qt Widgets 前端。
- 若 Qt 真机验证失败：由项目负责人评估切换 ArkUI + XComponent，不与 Qt 路线并行铺开。

### 首期交付范围

- 可签名、安装和启动的 HAP。
- Ladybird UI 启动一个 WebContent Native Child Process，并通过 IPC 加载指定 HTTPS 测试页。
- 页面 bitmap 在应用窗口中显示，鼠标/触摸、物理键盘和 IME 输入能够驱动网页。
- 子进程崩溃可检测和清理；父进程退出时不遗留 helper。
- 验证单 renderer 和基础 sandbox/UID 行为。

### 明确不纳入首期承诺

手机发行、多设备统一布局、Vulkan 零拷贝优化、完整媒体兼容、所有 Ladybird features 达到桌面成熟度、对 Ladybird pre-alpha 引擎的网页兼容性承诺。它们应在首期门槛通过后单独排期。

## 设计约束与技术决策

1. **不把鸿蒙当 Linux 桌面，也不把 Android 当移植前提。** 单独实现 OHOS CMake/NDK、应用生命周期、helper 进程和图形适配。
2. **Helper 由 UI 主进程统一启动。** HarmonyOS Native Child Process 在子进程中装载指定 `.so` 并调用入口；子进程不能继续创建 Native Child Process。移除/重构 Ladybird WebContent→RequestServer/ImageDecoder 等子进程派生链，改由 Browser/UI 主进程启动服务并分发 IPC 端点。
3. **验证 API 20+ 配置化 child API；API 21+ 评估独立 UID。** API 22+ 可用 `OH_Ability_KillChildProcess`。如目标 API 低于以上版本，必须重新核对可用 API 和清理/隔离方案，不得默认兼容。
4. **先复用 Qt，再考虑 ArkUI。** Qt for HarmonyOS 6.12 官方支持 API 23+、arm64-v8a 和 Computers，但为 technology preview；Ladybird 所需 Widgets、GuiPrivate、窗口和 GPU 路径必须真机验证。
5. **先软件 bitmap，再 GPU 优化。** 复用 Ladybird `Gfx::ShareableBitmap` 与 Qt 软件 `paintEvent` 路径。Linux dma-buf/Vulkan 方案不是 OHNativeWindow 方案；后续单独移植。
6. **安全验收独立于功能验收。** API 名称含 `ISOLATED` 不足以证明满足浏览器 renderer sandbox。实际测试文件、网络、UID、进程间权限及父进程生命周期。
7. **明确 SDK 和 C++ runtime。** 所有应用 native 库需采用同一 OHOS STL 链接策略，锁定 Qt 与 HarmonyOS SDK 版本，测试 HAP 中完整依赖、RPATH 和动态库加载。

## 阶段计划

### 阶段 0：目标设备、SDK 与构建基线

**工作项**

- 确认并记录 PC／二合一真机型号、系统版本/API、芯片 ABI、DevEco Studio、NDK、SDK、Qt 版本、签名/安装渠道。
- 安装 Qt for HarmonyOS 6.12 和 OpenHarmony SDK；建立可重复的签名、HAP 安装、日志和真机调试流程。
- 构建最小 Qt Widgets HAP，在目标真机启动；验证标题栏、主窗口、DPI、鼠标、键盘、最小化/最大化、前后台生命周期。
- 确认 manifest/deviceTypes 与 PC／二合一发行规则。记录 Qt technology preview 的限制和外部依赖。

**验收**

- 真机安装并启动最小 Qt Widgets HAP；重启、卸载重装和签名验证通过。
- 记录窗口、鼠标/键盘、IME 和设备生命周期实际行为。
- 若 Qt Widgets 在目标 Qt/API/真机上不可用，暂停进入 Ladybird 集成；提交 ArkUI/XComponent 替代路线工作量评估后再决策。

### 阶段 1：Ladybird arm64 OHOS 工具链与依赖探针

**工作项**

- 新增独立 OHOS CMake toolchain/preset，不继承桌面 Linux 平台条件。
- 在 `AK/Platform.h` 与 CMake platform detection 增加明确 OHOS 识别，避免把 HarmonyOS 错分为通用 Linux 桌面。
- 显式配置 Rust `aarch64-unknown-linux-ohos` target、OHOS Clang linker、`llvm-ar` 和 Rust CMake bridge 的 `RUST_TARGET_TRIPLE`。
- 从小到大构建 AK、LibCore、LibIPC、LibGfx、关键 Rust crates、LibWeb/LibJS；每个失败依赖登记上游来源、补丁、ABI 和许可证信息。
- 对 vcpkg 不识别 OHOS 的 port 建立 OHOS triplet/overlay；明确系统库与 bundled third-party library 边界。
- 先收敛核心依赖：C++23、ICU、Skia、Harfbuzz、OpenSSL/TLS、curl、zlib、字体/图片解码、Rust crates。媒体/视频按首期范围明确纳入或排除。
- 验证 C++ runtime（`libc++_shared` 或静态链接策略）一致、动态库依赖、符号、RPATH、ICU/字体/证书资源加载。

**验收**

- OHOS arm64 下核心 C++ 库和 Rust crates 均使用 OHOS target 构建，无宿主机架构混入。
- 一个只依赖 Ladybird 核心库的原生 smoke HAP 成功加载所有打包 `.so`。
- 对仍未移植的依赖有明确清单和功能影响；不以 stub/假 fallback 伪装通过。

### 阶段 2：Qt HAP 集成 Ladybird Browser 主进程

**工作项**

- 将 Qt for HarmonyOS 6.12 的 CMake/HAP 流程与 Ladybird build graph 接合；解决 `qt_add_executable`、Ladybird UI target、资源目录和 `harmonydeployqt` 的集成。
- 移植 `UI/Qt/main.cpp` 初始化入口、主窗口、标签栏、地址栏、基础菜单、会话/配置路径、资源目录和 CA 证书来源。
- 清理或隔离 HarmonyOS 不适用的桌面 Qt 路径：`Qt::GuiPrivate`、Linux GIO/Wayland、DirectX、Linux dma-buf/Vulkan、AppKit/macOS API、POSIX 桌面快捷键/窗口假设。
- 验证 Settings、resource files、字体、ICU 数据、TLS CA、用户数据目录均使用应用沙箱可访问路径。
- 通过 Qt for HarmonyOS CMake API 配置 HAP 元数据、device types、compile/compatible/target SDK 与必须权限；只声明实际使用的权限。

**验收**

- Ladybird 主进程 HAP 真机启动，显示自身 UI（网页区域可暂为空白）。
- 用户数据、资源、证书和字体从 HAP/应用沙箱正确读取；退出后配置按预期持久化。
- CMake 产物中的所有目标库均为 HarmonyOS arm64 ELF，且真机启动无缺失符号/依赖。

### 阶段 3：Native Child Process adapter 与服务拓扑

**工作项**

- 实现 `Core::Process` 的 OHOS 后端或独立 `OhosChildProcessManager`，把 helper 类型映射为已打包 `.so` 和导出入口，不调用任意 `fork/exec/QProcess`。
- 首先选 API 20+ `OH_Ability_StartNativeChildProcessWithConfigs`，设置进程名、sandbox/network 分享模式；API 21+ 在 WebContent 进程上评估独立 UID。
- 导出至少 `WebContent`、`RequestServer`、`ImageDecoder` 的 Native Child Process entry；按 API 功能与内存要求评估 `Compositor`、`WebWorker`、`MediaServer`。
- **Browser/UI 主进程统一创建所有 child。** 将 `launch_server_process`、`get_paths_for_helper_process`、进程环境筛选、profile/test-only 启动参数以及 `WebContent::main` 服务创建流程改造成由主进程传参/传 IPC endpoint 的服务管理器。
- 把 helper 退出监控改为 PID 状态表、API 20+ exit callback；API 22+ 使用 `OH_Ability_KillChildProcess` 做强制清理。避免用未经验证的 `waitpid`/`kill` 桌面假设作为唯一实现。
- 处理 child 主入口返回即退出、父进程退出时系统清理、回调线程同步、child 不能 spawn child、API 15+ 每进程最多 50 child 的约束。
- API 20 子进程参数说明：entry string/FD列表能力需依头文件和真机验证；文档指南指出 entryParams 最大约 150 KB、FD 最多 16 个、FD 名称最多 20 字符。不要把大块图像像素放到参数 parcel 中。

**建议拓扑**

首个可运行闭环：UI 主进程 → 一个 WebContent child → IPC → UI 主进程显示。随后由 UI 主进程分别启动 RequestServer 和 ImageDecoder，并把其 IPC 端点送入 WebContent。不要由 WebContent 自己启动这两个服务。

**验收**

- 真机 child 可持续运行事件循环，正常 IPC 往返；入口返回、child 异常、parent 退出的结果可观察、可清理。
- 单 tab 下 helper 数量符合设备预算；无僵尸进程、PID 状态误报和不可重启状态。
- 至少 WebContent 使用真实配置化 sandbox；权限测量及日志记录通过安全评审。

### 阶段 4：Ladybird IPC transport、句柄和 buffer

**工作项**

- 审核 Ladybird `IPC::TransportSocket` 的 `socketpair(AF_UNIX)`、`sendmsg/recvmsg`、SCM_RIGHTS、pipe、FD 标志、非阻塞 poll 和 `TransportHandle` 迁移行为在 OHOS NDK/应用权限域中的支持情况。
- 实做两个独立探针：a) AF_UNIX socketpair + sendmsg/recvmsg FD 传递；b) 鸿蒙 IPC C API `OH_IPCParcel_WriteFileDescriptor/ReadFileDescriptor` 传递 FD。
- 若 AF_UNIX SCM_RIGHTS 在目标运行域通过，可保留 transport socket 并接入 Native Child Process 提供的 fd 启动参数；若不通过，设计 Ladybird `IPC::Transport` OHOS adapter，匹配 Ladybird framed protocol 与 fd attachment 语义。OHIPCParcel 传输协议不能直接取代 Ladybird IPC wire protocol。
- 验证 `Core::AnonymousBuffer::anon_create`：当前 Linux 路径假设 `memfd_create`，而 `AK/Platform.h` 未识别 OHOS；验证 memfd、`ftruncate`、`mmap(MAP_SHARED)`、`F_SEAL_*`、FD 传递。若缺失，采用符合鸿蒙权限模型的共享内存实现并保留 `AnonymousBuffer` 的 size/backing-size 校验。
- 为 control messages 与大块共享图像选择不同传输：小消息经 IPC；共享帧通过带校验的共享内存 FD 或 NativeWindow buffer，避免复制像素到 parcel。

**验收**

- IPC transport 测试覆盖双向数据、端点关闭、进程退出、并发读写、部分 FD 传递及错误恢复。
- 不超过 IPC 限制地传递小型元数据；图像 buffer 可在两个进程映射相同共享内容。
- 所有接收端对 FD 所有权、关闭责任、长度/格式/stride 和 backing size 有明确验证。

### 阶段 5：绘制、窗口输入与页面行为

**工作项**

- 优先连接 Ladybird 的 `ShareableBitmap` CPU backing 至 Qt Widget/Qt surface 绘制；验证 stride、BGRA/RGBA、alpha、DPI、damage rectangle、resize、surface recreate。
- 建立通用桥接层，把 Qt mouse/touch/keyboard/wheel/IME events 转为 `Web::MouseEvent`、`Web::KeyEvent`、文本组合事件；支持实体键盘快捷键、鼠标按钮、触摸板滚轮、中文输入法候选/光标定位。
- 调通焦点、剪贴板、文件选择/下载入口、右键上下文菜单、全屏、应用最小化/恢复等 PC 必要功能。
- 与 Ladybird `WebContentView::set_viewport_rect` 同步 DPI、设备像素比例和窗口尺寸；增加窗口移动/显示器变化处理。
- 基本页面支持后再调查 Vulkan `VK_OHOS_surface` / NativeWindow / XComponent 零拷贝；不得把 Linux DRM dma-buf modifier 与鸿蒙 OHNativeBuffer 当成同一 ABI。

**验收**

- 真机上加载自托管测试页面：文字/CSS/JS/图片与滚动可见。
- 键盘、鼠标、触控、IME 输入正确，resize/全屏/最小化/恢复无黑屏和 stale viewport。
- 长时间滚动和动画测试无明显帧冻结、错位、buffer 过早释放或 fence 同步问题。

### 阶段 6：安全、稳定性和首个 Alpha

**工作项**

- 验证 WebContent child 与 UI 主进程在 isolated sandbox、network、独立 UID（如 API 21+）下分别可访问/不可访问的资源。
- 加入崩溃状态、重启策略、超时关闭、日志、内存和 FD 统计。
- 运行多个 tab、worker、decoder 的稳定性与资源预算测试；量化 API 版本进程限额、实际峰值内存、HAP 体积和冷启动时间。
- 检查下载、证书、文件权限、用户数据清理、应用前后台切换、系统终止及父进程退出时 child 清理。
- 固定工具链版本、依赖哈希、HAP signing 配置和真机回归用例。

**验收**

- 可持续手工浏览测试站点；反复新建/关闭 tab 无子进程残留。
- 刻意 crash renderer 不 crash UI；按设计恢复网页。
- 经安全评审认可的进程隔离和网络访问边界；没有以 sandbox 未实现或关闭来换取验收通过。
- 明确首个 Alpha 的功能限制，不对 Ladybird 上游 pre-alpha 状态作超范围兼容承诺。

## Go／No-Go 门槛

### Gate A：Qt 与 HAP

**Go：** Qt 6.12 Widgets HAP 在目标 PC／二合一 arm64 真机安装、启动，窗口、IME、键鼠行为能支撑浏览器前端。  
**No-Go：** Qt preview 缺少关键 Widgets/窗口能力或 Ladybird 必需 Qt private API 无法构建；先停在此处，评估 ArkUI/XComponent，不先迁移数十个 UI 文件。

### Gate B：依赖和 OHOS ABI

**Go：** LibCore/IPC/Gfx/Web/JS 及必要 Rust crates 用 OHOS toolchain 构建；依赖能打包并从 HAP 加载。  
**No-Go：** 关键依赖无法获取 OHOS arm64 构建方式或运行时存在无法解决的 ABI/runtime 冲突。

### Gate C：Native Child Process + IPC

**Go：** Browser 主进程启动 WebContent child，IPC 和共享帧回传成功，crash/exit/kill 行为在目标 API 可控。  
**No-Go：** child 无法在 API 生命周期内长期运行；IPC/FD/shared memory 不可用且没有符合平台的 adapter；无法从 UI 主进程管理所有 helper。

### Gate D：安全

**Go：** 隔离配置经实测，WebContent 进程的文件/网络权限边界明确，父退出时 child 结束。  
**No-Go：** 为让网页工作必须关闭全部隔离，或无法证明恶意 WebContent 与主 UI 的基本隔离。

## 风险登记与依赖

| 项目 | 风险 | 缓解/决策时点 |
|---|---|---|
| Qt 6.12 HarmonyOS 为 technology preview | Widget/窗口/插件行为可能随 Qt 版本变化 | 阶段 0 真机 Spike；锁定 Qt、SDK 配套版本 |
| CMake/Vcpkg 未有项目级 OHOS preset/triplet | 依赖构建难以一次全通 | 阶段 1 先探核心库和 Rust，再逐项接入 |
| Ladybird Rust target 自动探测按 host triple | 可能生成 host `.a` 混入 arm64 HAP | 阶段 1 显式 RUST_TARGET_TRIPLE 和 linker；检查产物架构 |
| `AK/Platform.h` 未定义 OHOS | 编译路径选择错误或缺少平台宏 | 新增明确 OHOS 平台识别；审计所有 `AK_OS_LINUX` 分支 |
| helper process tree 不适配 | child 不能继续 spawn child | 阶段 3 由 Browser 主进程统一调度 |
| AF_UNIX FD传递/共享内存权限不确定 | Ladybird IPC、buffer 无法原样工作 | 阶段 4 双探针优先；之后决定保留 socket transport 或适配器 |
| UI与renderer默认共享 UID/权限 | 不满足浏览器安全基线 | API 21+ 验证独立 UID；记录文件、网络访问实测矩阵 |
| Linux dma-buf路径不可直接复用 | 首期 GPU性能不确定 | CPU bitmap先通；GPU为后续独立优化 |
| Qt UI直接用 private APIs | Qt 升级风险与 OHOS 编译阻塞 | 构建时优先关掉无关桌面 GPU/UI路径，替换平台专属私有调用 |
| 上游 Ladybird pre-alpha | 页面兼容、崩溃、媒体支持不成熟 | 把移植成功与引擎产品成熟度分开验收 |

## 资源与计划估算

下列是范围估算，不是完成承诺；假设目标真机与商业/签名资源可用、人员具备 C++/CMake 和 HarmonyOS NDK 经验。

| 切片 | 粗略周期 | 主要技能 |
|---|---:|---|
| Qt Widgets HAP + PC真机基线 | 1–2 周 | Qt/HarmonyOS应用、DevEco、签名 |
| OHOS toolchain + Rust/C++依赖探针 | 2–4 周 | CMake/vcpkg、Rust/Cargo、ABI/链接 |
| Child process + IPC 纵向切片 | 3–6 周 | Ladybird IPC/LibCore、Ability Kit、IPC Kit |
| 浏览器 UI + bitmap + 键鼠/IME | 3–6 周 | Qt Widgets/ArkUI、Gfx/输入桥接 |
| 安全、稳定性、Alpha 打磨 | 4–8+ 周 | 多进程、安全、测试/性能 |

- **单机可行性纵切：预计 3–5 周，2–3 名工程师。** 产物是可运行 spike 和 Gate A–C 的证据，不是可发布浏览器。
- **首个内部 Alpha：约 3–5 工程人月或更多。** 依赖链、Qt 私有 API、FD transport 或 UID 隔离遇阻时会显著延长。
- 媒体、下载、扩展设备适配、产品级安全审计和广泛网页兼容不包含在上述最小 Alpha 估算内。

## 真机验证记录模板

每次测试记录：

```text
设备型号：
系统版本 / API：
ABI：
SDK / NDK / DevEco：
Qt HarmonyOS 版本：
Ladybird commit：
HAP targetSdk / compatibleSdkVersion：
child API（StartNativeChildProcess / WithConfigs）：
child 数量及类型：
隔离模式 / isolation UID：
AF_UNIX socketpair：pass/fail + errno
SCM_RIGHTS FD传递：pass/fail + errno
memfd/anon_create：pass/fail + errno
mmap(MAP_SHARED)：pass/fail + errno
OHIPCParcel FD传输：pass/fail
child退出/kill/parent退出：
Qt窗口/标题栏：
鼠标/触摸/滚轮：
物理键盘/IME：
bitmap格式、stride、DPI：
测试URL / TLS证书：
APK/HAP体积、峰值RAM、启动时间：
系统日志与 crash 信息：
结论：GO / 条件GO / NO-GO
未决项：
```

## 参考

- [Ladybird upstream](https://github.com/LadybirdBrowser/ladybird)
- [Ladybird build instructions](https://github.com/LadybirdBrowser/ladybird/blob/master/Documentation/BuildInstructionsLadybird.md)
- [Ladybird UI target selection](https://github.com/LadybirdBrowser/ladybird/blob/master/UI/CMakeLists.txt)
- [Ladybird helper process launch](https://github.com/LadybirdBrowser/ladybird/blob/master/Libraries/LibWebView/HelperProcess.cpp)
- [Ladybird process abstraction](https://github.com/LadybirdBrowser/ladybird/blob/master/Libraries/LibCore/Process.cpp)
- [HarmonyOS Native Child Process API](https://github.com/openharmony/docs/blob/master/en/application-dev/reference/apis-ability-kit/capi-native-child-process-h.md)
- [HarmonyOS Native Child Process development guide](https://github.com/openharmony/docs/blob/OpenHarmony-6.0-Release/en/application-dev/application-models/capi_nativechildprocess_development_guideline.md)
- [HarmonyOS IPC C API guide](https://github.com/openharmony/docs/blob/OpenHarmony-6.0-Release/en/application-dev/ipc/ipc-capi-development-guideline.md)
- [HarmonyOS NDK CMake build overview](https://developer.huawei.com/consumer/cn/doc/doccenter-capabilities/build-with-ndk-overview)
- [Qt for HarmonyOS 6.12](https://doc.qt.io/qt-6/harmonyos.html)
- [Qt HAP build and deployment](https://doc.qt.io/qt-6/harmonyos-building-deploying-apps.html)
- [Rust OpenHarmony targets](https://doc.rust-lang.org/stable/rustc/platform-support/openharmony.html)
- [XComponent custom rendering](https://developer.huawei.com/consumer/cn/doc/doccenter-capabilities/napi-xcomponent-guidelines.md)
