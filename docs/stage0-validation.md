# 阶段 0 真机验收

## 已发现环境（2026-10-04）

| 项目 | 实际结果 |
|---|---|
| 开发主机 | macOS arm64 |
| DevEco Studio | 26.0.0，build `DS-261.23567.138.36.2600851` |
| SDK／NDK | API 26，`26.0.0.105`，OHOS Clang 15.0.4 |
| 真机型号 | HAD-W32 |
| 设备类型 | `2in1` |
| 系统参数 `const.ohos.fullname` | `OpenHarmony-7.0.0.105` |
| 系统 API／ABI | 26／`arm64-v8a` |
| 计划首选基线 | HarmonyOS 6.1／API 23+ |
| 当前验证切片 | Qt 6.12.0 + API 26 SDK／真机；API 23 验证另行记录 |
| Qt 工具包 | 6.12.0 主机工具与 HarmonyOS Core／Gui／Widgets／平台插件均已从固定源码构建 |
| 环境检查 | preflight 全项 PASS，buildReadiness 为 READY |
| 桌面启动检查 | offscreen 位图绘制、GuiPrivate 调用、JSON 报告导出通过 |
| HAP 打包／架构 | 最终包 24 个 `.so` 全部为 arm64；依赖闭包和无 RPATH 检查 PASS |
| 调试签名 | DevEco 管理的 debug profile；SDK `hap-sign-tool verify-app` PASS |
| 安装／启动 | DevEco 首次安装启动、命令行更新、卸载重装后冷启动 PASS |
| 真机运行报告 | `platform=ohos`、Qt 6.12.0、GuiPrivate 平台入口有效、260 个字体族、位图持续绘制 |
| 人工操作确认 | 用户确认色带／动画／中文、英文／中文 IME、窗口状态、键鼠／触摸正常 |

设备信息来自 hdc 的只读系统参数查询；不依据设备名称推断系统版本。
完整本机采集结果见 `build/stage0/environment.json`。重新采集会覆盖该文件。
有多台设备时，preflight 要求 `--device <connect-key>` 明确选择。

## 探针与执行步骤

1. 按 README 构建工具包和 `qt_widgets_probe_make_hap`；核对生成的 `app.json5`、`module.json5`、SDK 字段和 `arm64-v8a` 库。
2. 在 DevEco Studio 打开生成的 Qt HarmonyOS 工程，配置调试签名，构建并安装 HAP。
3. 记录 HAP 路径／哈希、签名 profile 标识（不记录口令）、bundle、ability、安装结果和系统日志。
4. 启动探针，执行下表各项；点击 `Save report`，导出应用沙箱报告。
5. 正常退出、重新启动、卸载重装，并在可控条件下重启真机后复测启动和签名。
6. 把证据和结论写入新的日期记录；全部必要项通过后才标记 Gate A 为 GO。

探针只保留 Qt 生命周期处理所需的 `PREPARE_APP_TERMINATE`。
Qt 模块自动导出的持久文件授权／文件图标／受限剪贴板读取权限在本工程的 CMake 导入目标上过滤，工具包源码与安装文件保持原样。
剪贴板读取留到后续输入桥接阶段授权和验证；阶段 0 不将其计入验收。
HAP 库禁用开发主机 RPATH，通过应用 native 库命名空间加载；实际加载结果须由真机验证。

## 本次执行记录

- bundle：`org.ohladybird.qtprobe`；ability：`QAbility`；deviceTypes：`2in1`。
- compile／target／compatible SDK：`26.0.0`。当前包不宣称 API 23 兼容性。
- 已签名 HAP：`build/ohos-qt-probe/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`。
- 固定副本：`build/stage0/artifacts/qt-widgets-gate-a-signed.hap`；阶段 1 使用同一诊断 bundle 更新，原始阶段 0 包保留供回归。
- 包大小：72,653,448 字节；SHA-256：`dfc53117fe073b7630ed3ea2c9e7b23a9c6590dc8166f9e185e743998f11974d`。
- SDK 工具验证包签名、原生库 code signature 和 permission signature 成功；profile 类型为 debug。
- 签名与原生库证据：`build/stage0/hap-artifact.json`、`signed-hap-native-libraries.json`、`hap-signature-verify.log`。
- 人工验收前后的报告与日志保存在 `build/stage0/manual-acceptance/`；重装后证据在 `build/stage0/reinstall/`。
- 人工验收报告记录 6 次 IME 事件、8 次 key press、44 次 key release、鼠标点击和前后台状态变化。
  位图已绘制 6,445 次，DPR 1.9，尺寸 1870×633，stride 7480；这些计数只证明事件／绘制发生，操作结果来自用户确认。
- DevEco 投屏连接未完成；未据此判定 Qt 窗口失败。真机可视与输入行为由用户现场确认。
- 读取 `/proc/<pid>/maps` 被设备拒绝；改用调试沙箱读取映射的请求也被自动审批拒绝。
  后续未重试该访问，使用本应用诊断报告和日志验证运行；尚未逐个触发所有可选插件的加载路径。

| 验收项 | 操作与所需证据 | 状态 |
|---|---|---|
| HAP 安装／启动／签名 | 首次安装、更新、卸载重装后冷启动与签名验证通过；设备重启回归待执行 | PARTIAL PASS |
| 窗口 | 最大化／恢复／最小化获用户确认；标题栏细节、拖动、全屏完整矩阵待补充 | CORE PASS |
| 位图 | 用户确认色带、中文、动画正常；报告确认持续绘制、stride／DPR | PASS |
| DPI／显示器 | 缩放和显示器切换；文字清晰，画布和窗口尺寸同步 | PENDING |
| 鼠标／滚轮 | 用户确认基本鼠标／滚轮正常；点击事件已记录；完整按钮／触摸板矩阵待补充 | CORE PASS |
| 触摸 | 用户确认基本触摸正常；尚未获得完整 begin／update／end 序列证据 | MANUAL PASS |
| 键盘 | 英文输入获用户确认，键盘事件已记录；快捷键／编辑操作矩阵待补充 | CORE PASS |
| 中文 IME | 用户确认基本中文输入正常，IME 事件已记录；候选位置／预编辑／取消矩阵待补充 | CORE PASS |
| 前后台 | 最小化／恢复获用户确认，状态变化已记录；全屏与系统终止待补充 | CORE PASS |
| 应用路径 | 自动报告已写入应用数据目录并导出；重装后生成新报告 | PASS |
| Qt private API | GuiPrivate 编译、链接、平台入口运行通过；Ladybird 具体调用须在集成时审计 | PROBE PASS |

Gate A 核心 UI／IME／键鼠路径已通过；当前记录为 **条件 GO（设备重启回归待完成）**。
可准备阶段 1 的工具链和依赖探针；阶段 0 完整验收尚有上表回归项。
桌面启动报告仅用于探针代码检查。
如果真实 Qt Widgets／窗口／IME 路径失败，应记录可复现问题并评估 ArkUI/XComponent 工作量。
