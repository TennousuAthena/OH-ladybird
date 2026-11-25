# 0052 请求与 0056 代码安装

0052 在普通版和 GPU 版的 AArch64 LibJS 中编入 JIT。0056 接入 WebContent 的真实安装路径。UI 仍通过 `OH_LADYBIRD_JS_JIT_REQUESTED=1` 请求下次启动开启；桥接层只把精确的 `1` 转为启动信封的 `jsJitRequested=true`。关闭时跳过模式、ACL、设备类型和代码内存操作。新 VM 和 worker 读取同一进程状态。继承的 `LIBJS_JIT=on` 无法打开它。

## SDK 与固定源码依据

核对的 DevEco Native SDK 为 API 26，版本 26.0.0.105。以下 SDK 路径以 `sdk/default` 为根。

| 证据 | 范围 |
| --- | --- |
| 华为《受限开放权限》本地副本 `restricted-permissions.md:455–490`；`openharmony/toolchains/lib/PermissionDefinitions.json:6538` | 自带 JS 或脚本引擎使用 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY`，API 14，system_basic，system_grant。支持 PC/2in1、Tablet，坚盾守护下禁用。该许可覆盖匿名代码内存，特定进程中每次映射和权限转换仍受内核裁决。 |
| 同一权限表第 6600、6647 行；《受限开放权限》第 492 行起 | 系统 JS 引擎的 FORT 内存和 JitFort 接口各有独立权限。本实现只查询自带引擎权限。 |
| `hms/native/sysroot/usr/include/DeviceSecurityKit/device_security_mode.h:41,54`；`openharmony/native/sysroot/usr/include/accesstoken/ability_access_control.h:53`；同目录树的 `deviceinfo.h:57` | WebContent 查询坚盾模式、自身有效权限和设备类型。只接受普通模式、明确授权及设备值 `2in1` 或 `tablet`。库、符号或结果缺失时回退。 |
| `openharmony/native/sysroot/usr/include/sys/mman.h:26,59,114–117` | 公开 libc ABI 提供匿名映射和页保护。0056 只用普通匿名私有 RW 页和 RX 转换，系统拒绝即回退。 |
| 同目录树的 `ark_runtime/jsvm.h:126,411,3137` 及 AArch64 SDK 链接库 `libjsvm.so` 的同名导出 | 创建 JSVM、运行 JSVM 脚本、编译 JSVM 脚本。三个接口都没有接收自带引擎任意机器码的契约。 |

Ark 取证固定在 `openharmony/arkcompiler_ets_runtime@edc5231fdbc81d0d7477d03347c0ea44408f6726`。已将主仓 `build/jit17-sources` 中五个 C++ 文件逐一与该提交的 Git blob 核对。

- `ecmascript/jit/jit.cpp:63–64` 在启用前检查签码支持和 Ark 的 ACL。
- `ecmascript/mem/jit_fort.cpp:152` 使用 Ark 自身的 MachineCodeDesc 分配空间。
- `ecmascript/mem/machine_code.cpp:45–64` 按构建和签码对象选择复制路径；`ecmascript/jit/jit_fort_write_scope.h:22–41` 管理特定构建下的线程写窗口。
- `ecmascript/jit/jit_task.cpp:322,349,374` 将代码装入 Ark VM 的机器码对象并安装到对应编译层。这些 C++ 内部路径未在核对的 OpenHarmony/HMS 公共 native 头中提供第三方安装 ABI。0056 不引用这些符号、私有标志或私有系统调用。

## 发布与回退

上游 LibJS `d8ecca1344ade9afc29c14992333cc32b5cabc9d` 的 `Libraries/LibJS/Rust/src/jit/executable_memory.rs:182,191,307–312,490` 共享代码区，写入或修改时切换保护，部分错误会断言。0056 的 OHOS 后端每段使用独立页，复制后转换为 RX 并同步指令缓存，成功后才发布。启动安装上游生成的真实入口 trampoline。异步批次任一段失败即释放整个未发布批次。代码元数据分配可失败。需要修改已发布页的 artifact 保留解释执行，调用经运行时重新检查，已在执行的有效帧可正常返回。此处处理的是代码安装和相关专用分配错误；通用进程堆耗尽仍遵循上游行为。

`OHLadybird.NativeReady.libJsJit` **仅表示启动快照**。按本次启动的 WebContent PID 与父 PID 关联。缺失或不匹配时 UI 显示未知。

| reason | active | 含义 |
| --- | --- | --- |
| disabled | false | 未请求开启，零可执行映射。 |
| secure-shield / mode-unknown | false | 坚盾开启或无法确认普通模式。 |
| acl-denied / acl-unknown | false | 本进程被拒绝或查询接口缺失。 |
| device-unsupported | false | 设备未识别或不在支持范围。 |
| code-install-failed | false | 入口生成、授权复查或安装失败，保留内核 errno 或对应的 ENOTSUP/EACCES/ENOMEM。 |
| active | true | 已发布真实 RX 入口，可以尝试编译支持的脚本。其余成功或策略分支 errno 为 0。 |

后续第一次安装失败或授权复查失败在子进程 stderr 记录 `OHLadybird.LibJsJit requested=true active=false reason=code-install-failed errno=…`，并锁存故障直至退出。UI 不会收到第二条 NativeReady。同一 PID 的 `event=first-js-entry-returned` 只在执行页面的编译代码并从 trampoline 返回后记录一次。设备验收请分别保留启动回执、可获取的同 PID stderr 和页面校验结果；单凭 active 不足以确认页面使用了 JIT。

## 主机与设备验收

    scripts/libjs-jit-0052/test-host.sh /path/to/ladybird-with-0052-and-0056

主机测试使用真实 VM 选项、trampoline 生成器和 0056 分配器；平台授权由测试提供，页操作进入主机内核。覆盖关闭、拒绝、RW 分配失败、RX 转换失败、批次中途回滚、成功发布和撤权。在主机不跳入测试字节，缓存同步为测试替身。另一项 Qt 离屏测试为 `jit-settings`。两个目标配置分别交叉链接 `liblagom-web.so` 和 `libWebContent.so`。

普通签名候选仅供新 WebContent 验收 disabled 和 acl-denied。旧包 `9c1009cd0081855726c241d2346f759c030a54dfb725a35edb6b08e9503af73a` 的拒绝回执是 0052 对照。它查询的是当时的 FORT 权限。0056 改查自带引擎权限；实际设备授权后进入编译代码的结论仍须在支持设备上用对应签名和页面执行记录验证。

2026-11-25 普通签名专项候选 SHA-256 为 `3544f092e41fafa580799fa3759636a27ef7c70658fbae9a2c5683e3d73df04c`。与上述旧包逐项解包比较，变化为 LibWeb、WebContent、含 `cbb7a7f` 状态文案的 Qt loader 和生成的 `.pages.info`。三个 ELF 的代码段、只读数据段和 Build ID 均与签名前产物相符。签名链与 profile 和旧包逐字节相同。旧包请求开启时的 WebContent PID 30464 回报 `{"requested":true,"active":false,"reason":"acl-denied","errno":0}`。专项候选在冻结原生基线上增量构建；统一顺序另行在干净上游重放，将解析器置于 0054、滚动置于 0055、0056 置于最后。
