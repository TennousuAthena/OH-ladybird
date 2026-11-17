# 浏览器前端与正式服务接入记录

更新：2026-10-05。开发继续进行，完整浏览器运行与 Gate C／D 尚未完成。

## 已完成的编译与链接

- 完整 LibWebView、LibDNS、LibWebSocket、LibMain、LibSandbox、LibDevTools。
- 原有 Qt Widgets 前端：窗口、标签页、地址栏、菜单、事件循环、键鼠与 IME 代码；`libLadybird.so` 导出实际 LibMain `main()`。
- 原有 WebContent、WebWorker、RequestServer、ImageDecoder、MediaServer、Compositor 服务；六个共享库均导出 `LadybirdServiceMain`，调用各自原版 `ladybird_main`。
- 完整上游资源复制目标；原生构建产物位于 `build/ohos-core-probe/share/Lagom`。46 个资源已接入 HAP 与隔离进程，验证记录见[安装资源](stage2-resources-validation.md)。

入口符号证据：`build/stage1/browser-entry-symbols.json`。Qt Positioning 未接入，定位与屏幕常亮平台能力待实现。Compositor 使用 CPU 路径；WebGL 上下文创建保持不可用。

## 进程适配

`platform/ohos/BrowserProcessBridge.cpp` 创建真正的 UNIX stream socket pair，经已验证的 Native Child Process manager 传递命名 FD。固定角色解析到 HAP 内白名单入口；禁止任意可执行文件路径、未声明的文件操作及 `--disable-sandbox`。

| 角色 | 当前创建策略 | 运行验证 |
|---|---|---|
| WebContent／WebWorker | ISOLATED，独立 UID | 待正式网页验证 |
| ImageDecoder | ISOLATED，独立 UID | 两次运行的真实 PNG IPC／错误图片／EOF／终止／重启 PASS |
| Compositor | ISOLATED，独立 UID，CPU | 待资源／字体与页面集成 |
| RequestServer | NORMAL，应用 UID，网络权限 | 待正式请求验证 |
| MediaServer | NORMAL，应用 UID | 待实际 OHAudio 接入 |

SDK 调用先进入只依赖 C 运行库的 `libohos_service_bootstrap.so`，按固定角色加载真实服务库；入口与加载错误通过有界的专用 UNIX socket 启动通道返回 UI。

Native entry 校验协议版本、角色、参数和描述符。真机 ISOLATED 进程对 `SO_TYPE`、`getsockname`、`SO_PEERCRED` 均返回 EACCES（13），因此报告明确记录 `socketPeerVerified=false` 和三个实际返回码。UI 在创建时核对真实 SOCK_STREAM；随机 32 字节令牌分别通过 NCP 参数和 IPC socket 交付，子进程在调用原版 main 前核对两者，再一次性交给 Core 的原生 socket takeover。令牌不写入报告或日志。父身份来源记录为 NCP 启动 envelope 与令牌，未宣称取得 OS peer credentials。

沙箱在平台创建进程时建立；适配的 `apply_sandbox` 要求入口校验和实际 UID 策略已通过，不使用上游的 `SandboxUnimplemented` 成功占位。收到的 FD 先复制到标准 FD 范围之外，再重绑 stdio，保留每个 FD 的关闭责任。完整浏览器的安全验收仍待完成。

Browser 的 ProcessManager 通过 SDK 退出回调和事件循环 timer 消费退出事件，清除所属 PID。SDK 仅给出退出信号，不能提供 POSIX wait status，因此保留空状态。强制终止只调用所属子进程的 SDK API；通用外部 spawn、POSIX wait 和 POSIX graceful termination 返回 ENOTSUP。

## 共享库边界

- LibWeb 保留 Rust 布局的真实 C 接口，包括 WebContent 公共 inline 方法使用的 `layout_row_flags` 和 `layout_row_link_shell`。
- 单一 Rust crate 实例保留在 LibWeb；链接版本脚本隐藏 Rust mangled／运行时内部符号。检查到两项布局接口导出，Rust mangled 导出为 0。
- WebGL 生成层在 OHOS 经真实 `eglGetProcAddress` 查询驱动入口，并检查非空；系统 GLES 不被当作 ANGLE。此项是链接适配，不构成 WebGL／GPU 运行验收。
- ProcessManager 析构移至共享库内，避免外部使用者引用其私有 ProcessMonitor 符号。

## 当前真机检查

`probes/core/service.cpp` 使用真实 ImageDecoderClient 与 ProcessManager。已核对三次独立 PID：PNG 所有像素、错误图片拒绝、IPC EOF、SDK 强制终止、重新启动、独立 UID、启动令牌与退出注册表清理。

修复后的 91 库 HAP 两次运行各 30 项检查全部 PASS，包含原有 Core／IPC／JS／Gfx／图片／NCP／Web 基础／LibWeb 固定页面回归。

- 首次 UI PID 25622；ImageDecoder PID 25913／25924／25946，实际独立 UID 20110053／20110054／20110055。
- 第二次冷启动 UI PID 25795；ImageDecoder PID 26891／26901／26913，实际独立 UID 20110059／20110060／20110061。
- 每次均精确核对 16×8 PNG 全部像素，拒绝错误图片，并验证 EOF／SDK kill／重新启动、平台退出回调与空注册表。
- 拒绝 `--disable-sandbox`，拒绝通过 manager 终止非所属 UI PID；无伪造 POSIX wait status。
- 冻结 HAP：`build/stage1/artifacts/native-service-signed.hap`，234,077,506 字节，SHA256 `4df5469a9e7be15afff30df6cfb8b20ca37f4e54b5d094e5d8ae0c94792e95aa`。
- `service-hap-artifact.json` 保存 91 个实际原始 ELF 与打包 ELF 的段比对、依赖与实现指纹；`service-runtime/`、`service-runtime-repeat/` 保存两次报告。

首次失败证据保留：`build/stage1/artifacts/native-service-first-failed-signed.hap`、`build/stage1/service-failed-report.json`。根因为隔离域禁止 socket 元数据查询；动态库和导出入口本身可以加载。该 ImageDecoder 里程碑只验证该服务运行；后续原版 Qt 前端与其他服务的集成结果分别记录如下。

### 启动负例补充

负例版在同一真实 ImageDecoder NCP 入口中分别传入错误令牌、错误角色和带匹配令牌的普通文件 FD。三项均返回明确 FAILED 启动帧；普通 FD 通过真实 socket 操作以 ENOTSOCK 拒绝。每项都收到 SDK 退出回调并清除注册表。

两次各 30 项检查全部 PASS。首次 UI PID 32644，负例 PID 33675／33687／33703；冷启动 UI PID 33863，负例 PID 34736／34743／34747。该补充仍不是完整浏览器安全验收。

冻结 HAP：`build/stage1/artifacts/native-service-boundaries-signed.hap`，234,096,673 字节，SHA256 `dbf38bdd27dcd045b5cc56148df7ca641ebf37a197fe9ab4a59fa1dc5abaf65a`。91 个实际原始 ELF 段比对与实现指纹记录于 `service-boundaries-artifact.json`；运行证据见 `service-boundaries-runtime/`、`service-boundaries-runtime-repeat/`。

## 重复构建

### 原版 Qt 浏览器与 CPU 欢迎页

原版前端已通过小型 HAP loader 调用真正的 LibMain `main()`，使用应用私有 profile、CPU painting 和实际 NCP 服务。启动中的自动内容列表下载暂时关闭；sandbox 保持启用。

首次浏览器在未绑定 socket 上 `fchmod` 返回 ENOENT。OHOS 路径现改为实际 bind 后设置 socket pathname 的 0600 权限，并核对真实 inode 类型、所有者与权限；失败时关闭 FD 并删除自己的 socket。系统字体发现使用 `/system/fonts`。

窗口随后可以显示，但 WebContent 的默认等宽字体断言导致反复退出。通过保留的有界启动通道回传原版断言，定位到 `FontPlugin.cpp` 的 `m_default_fixed_width_font`。实际密封 memfd 映射修复见[安装资源记录](stage2-resources-validation.md)。修复后真机绘制出原版欢迎页，标题为 `Welcome - Ladybird`，截图包含完整标签栏、地址栏、书签栏和页面内容。没有以自制 Widgets 替换网页。

UI PID 38905 的短时运行未再出现 WebContent 崩溃；冷启动 UI PID 40123 的两次检查各 **11 项 PASS**，采集时间分别为 06:14:58 和 06:15:32 UTC。真正的 RequestServer 使用应用 UID 和实际 SO_PEERCRED；ImageDecoder、Compositor 与三个 WebContent 使用各自独立 UID。各服务启动报告的 46 文件资源、URI 和密封映射检查通过。此结果仅覆盖欢迎页启动与观察期间的稳定性，尚未覆盖完整导航、输入或全部服务。

HAP：`build/stage1/artifacts/browser-sealed-mapping-signed.hap`，237,418,429 字节，SHA-256 `8a04b5714a665e15a6df740d39fa80a0a89f673f7315673edca12463f71816eb`。94 个 ARM64 库的依赖检查、签名及实际原件 ELF sections 比较通过。指纹见 `browser-sealed-mapping-artifact.json`；截图与运行证据见 `browser-sealed-mapping-runtime`、`browser-sealed-mapping-runtime-repeat` 与 `browser-sealed-mapping-runtime-stability`。

Browser crash capture 与系统时区监控仍返回不支持，没有将这两项记录为成功。

### 原版地址栏、中文 fallback 与输入事件

独立的 `ohos-browser-smoke` 构建通过真正的 LocationEdit focus／IME commit／Return 事件导航到固定 data URL。网页脚本核对 DOM、flex 子项的 64／192 像素宽度与相邻位置、BigInt／Promise、正式解码的 16×8 PNG 与 canvas 红色像素，再通过真实 WebContent 标题更新返回结果。

初次事件注入没有进入地址栏编辑状态，记录为 FAIL；补充诊断 focus 事件后页面检查通过，但默认字体中文缺失。正式 UI FontService 现保留实际发现的字体与原版 Rust catalog，按原版 style 匹配和真实 glyph 覆盖选择字体，通过原有 font broker／FD 协议交给 SharedFontProvider，隔离进程继续使用原有资源和映射路径。截图已确认默认 sans-serif、指定中文字体、输入框和 DOM 回显均显示中文。

输入探针在网页确认完整英文按键结果后，再发送中文预编辑与提交事件；网页实际 input 值必须等于 `English 中文` 才设置 `OH-Ladybird INPUT PASS`。初次批量按键与立即 IME commit 的交错结果保留为 FAIL；目前通过的是分阶段的 Qt 事件链路，快速混合事件顺序与系统输入法人工验收仍待核对。

UI PID 49023 与冷启动 PID 49464 两次各 **13 项 PASS**。HAP：`build/stage1/artifacts/browser-font-broker-signed.hap`，237,482,414 字节，SHA-256 `16e070b09cefa0c9436c74722801feebc426d89ae3c36d6a98875619e86da858`。94 个库、46 个资源、签名与 94 份实际原件 ELF sections 比较通过。指纹见 `browser-font-broker-artifact.json`；报告、日志和实际窗口 PNG 见 `browser-font-broker-runtime` 与 `browser-font-broker-runtime-repeat`。此包不构成系统输入法、HTTPS 或完整浏览器验收。

### 平台信任与实际 HTTPS 页面

原版 RequestServer 已通过 NetworkKit 的 `OH_NetStack_CreateAndVerifySortedCertChain` 校验证书链及请求主机；显式配置 CA 的原有路径保留。SDK API 26 头文件声明了此接口，但链接 stub 缺少符号，因此从固定系统 `libnet_ssl.so` 动态解析真实接口；设备未提供接口或验证失败时拒绝请求，不跳过 TLS 校验。

真机 UI PID 58432 已实际加载 `https://debug.kiwi.moe/`，显示网络诊断及浏览器信息；窗口／服务启动与新鲜事件循环共 **12 项检查 PASS**。截图见 `build/stage1/debug-kiwi-runtime/debug-kiwi-ladybird.png` 和完整浏览器信息栏 `browser-info-scroll-1.png`。站点按兼容 User-Agent 识别为 Chrome 153，实际前端及引擎仍是 Ladybird。

HAP：`build/stage1/artifacts/browser-system-trust-first-signed.hap`，237,492,878 字节，SHA-256 `439362cd282207de6e75496e86b646c0cb3704b5aaaca35c2394d6df6ffb22cd`。94 库静态检查、签名与实际原件 ELF sections 比较通过，46 个资源精确匹配；指纹见 `browser-system-trust-first-artifact.json`。此记录仅覆盖该 HTTPS 正例，平台证书错误／主机错误负例及完整浏览器验收仍待完成。该包随后打开“关于”触发 UI 断言，修复记录将单独保存。

### “关于”页崩溃修复

用户报告点击“关于”后应用退出。更新前自身 `browser-startup.log` 保存了 `VersionUI.cpp:33` 的 `UNEXPECTED ERROR: Not supported (errno=95)`；UI PID 已不存在。根因是 `VersionUI::load_version_info()` 对 `Core::System::current_executable_path()` 使用 `MUST`，而 OHOS HAP 的库入口没有可供通用 executable dispatch 使用的独立可执行路径，此接口明确返回 ENOTSUP。

补丁 `0024-about-page-optional-executable-path.patch` 将路径查询和字符串解码改为可选元数据：失败时发送 JSON null，原版 `about:version` 显示 `Unavailable on this platform`，其余真实版本、commit、架构、系统、UA 和命令行继续正常返回。未修改 Core 的 ENOTSUP 语义，也未放宽 Native Child Process 白名单或权限。`build-browser.sh` 在生成签名资源清单前刷新原版 Qt 资源复制目标，防止页面更新后清单仍对应旧字节。

修复包的 94 个 ARM64 库、签名及 46 个资源检查通过。页面资源总量现为 2,258,924 字节；原有历史 HAP 与对应指纹保留。

真机 UI PID 32532 通过实际菜单 `Help → About Ladybird` 显示 `about:version`；关闭关于标签后再次通过菜单打开，仍正常。停止并冷启动后的 UI PID 37103 也通过同一路径显示关于页。三次采集分别 **12 项 PASS**，包括期望标题、窗口、更新后的资源和新鲜事件循环；自身日志没有观察到服务错误或致命断言。版本 `1.0`、完整 pinned commit、`AArch64`、`HarmonyOS` 与真实 UA 均在实际 PNG 中可见；滚动后的路径字段显示 `Unavailable on this platform`。

HAP：`build/stage1/artifacts/browser-about-fixed-signed.hap`，237,435,983 字节，SHA-256 `6b04a0adeca7aabd5935e38861046dabb469175a5838dcf7115b8ab2436dd035`。这是普通 `ohos-browser` 构建，不执行诊断输入注入。94 份实际原件 ELF sections 比较和实现指纹见 `browser-about-fixed-artifact.json`；对应清单为 `browser-about-fixed-resource-catalog.json`。运行证据分别保存在 `browser-about-fixed-runtime`、`browser-about-fixed-runtime-reopen`、`browser-about-fixed-runtime-cold`，路径字段截图为首个目录中的 `about-runtime-fields.png`。此结果覆盖本次关于页修复，不代表完整浏览器验收。

固定依赖先按 README 准备，然后执行：

```sh
bash scripts/build-service-smoke.sh
bash scripts/build-resource-smoke.sh
bash scripts/build-browser.sh
# 独立诊断构建：通过原版地址栏和 Qt 输入事件运行固定页面。
bash scripts/build-browser.sh ohos-browser-smoke
```

设备收集将使用 `scripts/collect-stage0-device.py --expect-services`，并同时启用现有的 toolchain／core／ipc／js／gfx／images／children／web／page 检查。

## 后续工作

系统信任负例；快速混合输入与系统 IME；WebWorker／MediaServer 运行；稳定性与权限边界回归。

华为文档给出的三方 TLS 系统 CA 目录为 `/etc/security/certificates`，见[网络连接安全配置](https://developer.huawei.com/consumer/cn/doc/doccenter-capabilities/network-connection-security-configuration)。此前 hdc 应用上下文的目录查询返回 Permission denied；当前通过上述实际 NetworkKit 接口使用平台信任，不依赖目录枚举。目录读取本身未标为通过。
