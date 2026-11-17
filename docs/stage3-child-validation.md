# Native Child Process／跨进程位图基线

更新：2026-10-05。设备 HAD-W32／HUAWEI MateBook Pro 二合一，ARM64、API 26；Ladybird、Qt 和基础库沿用固定版本。

## 结论

**真实 Native Child Process、独立 UID、跨进程 IPC／位图和生命周期基础测试 PASS。**
Core／IPC／JS／Gfx／图片解码回归通过。父进程退出清理也已独立验证并重复通过。
当前仍为诊断应用；LibWeb、Browser UI 和 WebContent／RequestServer／ImageDecoder 的正式入口尚未集成，Gate B、C、D 保持 PENDING。

## 实现

- `platform/ohos/ChildProcessManager` 提供独立 OHOS 后端，使用 API 20 的 `OH_Ability_StartNativeChildProcessWithConfigs`、API 21 独立 UID 和 API 22 终止接口；API 26 检查调用者的 NCP 能力。
- 仅映射已打包的两个诊断入口，进程名校验、参数上限 150 KiB、最多 16 个命名 FD；FD 名使用最多 19 字节，为文档的 20 字节缓冲留出终止符。
- 启动期间保留参数、链表和复制的 FD；SDK 返回后关闭这些复制件，调用者保留原 FD。子进程接管传入 socket；后续位图 attachment 采用真实 LibIPC／AnonymousBuffer 所有权和 backing-size 校验。
- UI 进程统一启动 helper。PID 状态表和退出回调使用 mutex／condition variable；处理启动完成前收到退出回调的竞态。回调只记录状态和通知，关闭使用 SDK API。
- helper 独立加载实际 AK／Core／IPC／Gfx／Skia 库，运行 Core event loop；没有 Qt 依赖。主进程和 helper 使用真实 AF_UNIX socketpair、Ladybird framed transport 和 SCM_RIGHTS。
- 常规探针增加 INTERNET 权限，用于 UI 创建的受控 loopback TCP 服务。没有该权限时父进程 socket 返回 EPERM；该配置问题已修正。

## 真机测量

常规产物最后一次运行：UI PID **64872**、UID **20020265**。

| 情形 | 子进程 PID／UID | 私有文件／网络 | 退出回调 |
|---|---|---|---|
| NORMAL，入口正常返回 | 65175／20020265 | 本应用 marker 可读；loopback 连接成功 | signal 0 |
| ISOLATED，独立 UID，SDK 强制终止 | 65240／20110010 | marker 不可见，ENOENT 2；网络 EACCES 13 | SIGKILL 9 |
| ISOLATED，独立 UID，故意触发子进程崩溃 | 65247／20110011 | 同上 | SIGABRT 6 |
| ISOLATED，崩溃后重启，正常返回 | 65266／20110012 | 同上 | signal 0 |

四个子进程均通过：

- 使用实际入口字符串／FD 发送自己的 PID、UID、GID 和权限结果。
- 对有效的 no-op 入口尝试创建下一层 child，SDK 返回 `NCP_ERR_ALREADY_IN_CHILD`（16010005）；测试入口无法递归创建进程。
- UI → child：中文消息和 64 × 48 红色 ShareableBitmap；child 修改共享像素，UI 看到绿色。
- child → UI：Skia CPU 绘制的 16 × 16 蓝色共享 bitmap，经真实 FD attachment 传回并验证像素。
- 正常退出／终止／崩溃的 SDK callback、IPC EOF、状态回收及管理器拒绝已回收 PID；崩溃后新 PID 可重新通信。

独立 UID 模式仍允许显式授予的 IPC 和 bitmap FD 使用。这是指定共享资源的传递，不代表子进程能按路径打开父进程私有文件。
网络测试使用本应用控制的 loopback 服务；尚未覆盖外部网络、DNS、全部文件路径或恶意页面安全矩阵。

## 父进程退出

专用 `ohos-child-parent-exit` HAP 完成上述回归后，启动 NORMAL 心跳 helper，UI 在 12 秒后退出。
Qt native main 返回时 Ability runtime 可能仍持有 OS 进程，因此该诊断模式在事件循环结束后明确 `_Exit`。
helper 只经授予的文件 FD 写心跳，不轮询父 PID，也不因 IPC EOF 主动退出；120 秒上限只用于限制失败测试。

`scripts/validate-parent-exit.py` 先证明父／子命名进程同时存在且心跳递增，再观察 UI 进程消失、子进程消失、心跳停止；整个检查在上限之前完成。两次均 PASS。
证据保存在 `build/stage1/child-parent-exit-runtime/parent-exit-checks.json`。当前设备已恢复常规探针。

## SDK 接口限制

在本设备上，`OH_Ability_GetCurrentChildProcessArgs()` 在上述 `WithConfigs` 入口中返回 nullptr。
直接传入导出入口的 `NativeChildProcess_Args` 有效，字符串及 FD 已通过真实 IPC 验证，helper 使用该入口参数。
报告保留 `currentArgs: false`，不把全局参数获取接口记为通过。后续正式 helper 应继续显式传递并保存启动上下文。

接口依据：[官方退出回调指南](https://developer.huawei.com/consumer/cn/doc/doccenter-capabilities/capi-nativechildprocess-exit-info)及当前 SDK 的 `AbilityKit/native_child_process.h`；实际行为以本次报告为准。

## 产物与证据

两个 HAP 均通过 SDK 签名验证、**59 个 ARM64 库**的依赖／RPATH 检查，以及 **39 个项目／固定依赖 ELF** 的关键段比对。

| 保存产物 | 大小 | SHA-256 |
|---|---:|---|
| `build/stage1/artifacts/child-signed.hap` | 121,741,211 字节 | `2180bfc74d65bbfbb33f8c7fbf310c0f09c52aae55f4f5bfa287aa543a1d7dfd` |
| `build/stage1/artifacts/child-parent-exit-signed.hap` | 121,739,409 字节 | `005d576eaaba81e9101192edc8997ada0369fc538c2eefc5f95a52b10838ce00` |

- 产物记录：`child-hap-artifact.json`、`child-parent-exit-hap-artifact.json`；包含依赖、补丁和本项目实现文件 SHA-256。
- 常规真机报告：`build/stage1/child-runtime/`；原生日志：`child-native-stderr.log`。
- 构建／签名／静态检查：`build/stage1/child-*.log`、`child-*-native-libraries.json`。
- 完整 native build 重复执行：`child-complete-build.log`，Ninja 无待构建项。

下一步构建完整 Web 依赖并接合 Browser UI，将此后端用于实际服务拓扑；并发／损坏 IPC、FD 压力、完整页面安全边界与稳定性仍待完成。
