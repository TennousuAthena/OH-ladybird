# 平台识别与沙箱模型

更新：2026-11-17。本文说明两项会影响安全判断、但此前没有成文的设计决定。

## 鸿蒙不同时定义 `AK_OS_LINUX`

补丁 `patches/ladybird/0001-recognize-ohos-platform.patch` 让 `__OHOS__` 只定义 `AK_OS_OHOS`，不再落入 `AK_OS_LINUX`。上游对 Android 的处理不同：Android 同时定义两者。

这样做是为了不把鸿蒙当 Linux 桌面（见[移植计划](plan.md)第 1 条约束），代价是上游所有只在 `AK_OS_LINUX` 下编译的代码在鸿蒙上都不生效，包括：

- LibSandbox：Landlock、`PR_SET_NO_NEW_PRIVS`、seccomp 等进程自限制。
- CrashHandler、部分 LibMedia 与 DevTools 路径。

**维护要求：** 每次跟进上游时，搜索新增的 `AK_OS_LINUX` 分支并逐个判断鸿蒙是否需要等价实现，结论写进对应补丁说明。

## 子进程隔离依赖系统，不做进程自限制

各服务的 `apply_sandbox` 由 `platform/ohos/ServiceSandbox.cpp` 替换为 `verify_service_sandbox`：它**检查**系统给出的隔离是否符合预期（UID、隔离模式），不符合就拒绝启动；但它**不额外施加**任何限制。

| 服务 | 系统隔离 | 说明 |
| --- | --- | --- |
| WebContent、ImageDecoder | ISOLATED，独立 UID | 只拿到界面进程转交的已连接 IPC 通道 |
| RequestServer、MediaServer | NORMAL，共享应用 UID | 持有网络权限 |
| Compositor | 默认独立 UID；开启 WebGL／普通网页 GPU 后改为共享应用 UID | GPU 驱动访问需要；关闭后重启恢复独立 UID |

因此渲染进程的安全边界完全由鸿蒙 Native Child Process 的隔离实现决定。系统 API 名称带 `ISOLATED` 不等于满足浏览器渲染进程沙箱要求；文件、网络、UID 边界的实测结果见[子进程记录](stage3-child-validation.md)。开启 GPU 实验功能会削弱 Compositor 的隔离，设置界面已有相应提示。

## HTTPS 证书验证

RequestServer 在没有本地 CA 路径时，用 NetworkKit 的 `OH_NetStack_CreateAndVerifySortedCertChain` 替代 OpenSSL 的链验证（`platform/ohos/SystemCertificateVerifier.cpp`）：

- 系统接口无法加载时拒绝连接。
- 主机名优先取本连接实际发送的 SNI；没有 SNI（IP 地址）时才用请求 URL 的主机。
- 系统接口会自行排序和构建证书链，所以验证通过后还要求排序结果的第一张证书就是服务器在握手中出示的证书（`CertificateChainBinding.cpp`，主机测试 `certificate-binding`）。
- 吊销检查（OCSP／CRL）完全取决于系统实现，本项目未单独验证。
