# 0052 · LibJS JIT 请求与解释器回退

普通版和 GPU 版在 AArch64 OHOS 上都编译 LibJS 的 `allocator,jit` features。独立 LibJS 和折入 LibWeb 的运行时共用这组选项。VM 创建时使用 OHOS 的关闭策略，包含工作线程创建的 VM；继承的 `LIBJS_JIT=on` 也不能启用编译或反馈收集。

## UI 交接

UI 将用户选项保存在自己的设置中。在创建 WebContent 前，将父进程的 `OH_LADYBIRD_JS_JIT_REQUESTED` 设为字符串 `1` 表示请求开启，关闭时清除或设为 `0`。只有精确的 `1` 有效。桥接层在每次启动时取快照，仅向 WebContent 的启动信封发送布尔值 `jsJitRequested`。切换在新 WebContent 生效，已有 VM 保留本次启动的状态。UI 无需探测内存。

WebContent 验证启动身份与沙箱后，在 READY 帧中返回 `libJsJit` 对象。父进程通过现有的 `OHLadybird.NativeReady` JSON 记录发布结果。用本次启动的 `role=WebContent`、`parentPid` 和子进程 `pid` 关联。记录尚未到达或字段缺失时，UI 显示“状态未知”。不要将设置值当作生效状态。

    {"requested":true,"active":false,"reason":"acl-denied","errno":0}

| reason | WebContent 的证据 |
| --- | --- |
| disabled | 默认或显式关闭。安全模式、权限、可执行映射查询调用数都是零。 |
| secure-shield / mode-unknown | 坚盾开启，或模式库、符号、返回值不可识别。跳过权限检查与映射。 |
| acl-denied / acl-unknown | 普通模式下，本进程权限检查为假，或接口不可用。跳过映射。 |
| mmap-failed / munmap-failed | 普通模式且本进程持有 ACL；系统调用失败，保留该次调用的 errno。 |
| allocator-unsupported | 匿名 RX 映射成功并已释放；官方授权范围尚未覆盖上游分配器，继续使用解释器。 |
| active | 预留给受支持且实际成功激活的引擎。当前产品没有此路径；主机用替身验证此分支的报告契约。 |

`requested` 和 `active` 均为布尔值。`errno` 为整数，仅两个系统调用失败分支有错误号。探针只向内核请求一次 4 MiB 匿名私有 RX 映射，成功后立即释放，不读写、不跳转、不切换页权限。

## 权限与引擎依据

固定上游 `d8ecca1344ade9afc29c14992333cc32b5cabc9d` 的生产实现位于 `Libraries/LibJS/Rust/src/jit/executable_memory.rs`。它先建立匿名私有 RX 区，再用 `mprotect` 切换 RW 与 RX；分配和保护失败有断言。映射成功无法证明后续转换、代码安装或执行获准。因此 WebContent 即使取得成功探测也保持解释器，VM 自身独立执行关闭策略。

SDK 将 FORT 权限列为 API 14、system_grant、system_basic、可 provision 的受限权限。已归档 0047 debug profile 的 ACL 数为零。普通/GPU 包均不添加此声明；只有另行取得对应签名授权的可选变体可在其专属清单声明。验收时核对候选包签名 profile，进程内再使用 API 12 的 `OH_AT_CheckSelfPermission` 查询本进程有效授权。Device Security Kit 的 API 13 `HMS_DSM_GetDeviceSecurityMode` 返回位图，只有零值普通模式允许推进。官方许可指南描述的是 JSVM 引擎，未给出第三方 LibJS 匿名映射分配器的适用接口。参见华为官方《JSVM-API 申请JIT权限指导》（文档 ID `jsvm-apply-jit-profile`）及《JSVM-API 坚盾守护模式》（`jsvm-secure-shield-mode`）。

## 主机复验与同签名验收

在移植仓库运行，参数指向已应用补丁的独立上游源码目录。需要 CMake 3.29+、C++17 和项目固定的 Rust 工具链。

    scripts/libjs-jit-0052/test-host.sh /path/to/patched-ladybird

主机复验覆盖实际 LibJS 的 CMake feature 选择、OHOS 条件下的真实 VM 选项函数，以及 WebContent 各分支的调用顺序、错误码和清理次数。可用分支只使用模拟回调。已使用 `aarch64-unknown-linux-ohos` 交叉编译完整 `libjs_rust` 静态库（Cargo 指纹含 allocator、jit）和 JIT 编译器；普通/GPU 的桥接与 WebContent 入口均交叉编译为 AArch64 ELF 对象。

设备负责人使用同一签名候选包，依次以关闭、请求开启两种设置创建新的 WebContent，在相同的普通 JS 页面确认结果一致。保留每次的页面结果、包摘要、签名 profile 授权摘要及对应 PID 的 READY 记录。关闭应为 disabled；普通模式且无 ACL 时应为 acl-denied。沿用设备已有安全状态，无需更改策略。整包链接、签名与设备运行由统一验收完成。
