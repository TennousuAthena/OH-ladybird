# 0047 普通包静态链接兼容性评估

**结论**　保留当前入口 DSO，把唯一消费者使用的 WakeLock 静态收进 Qt 前端，已用真实 OHOS arm64 对象完成链接。七个服务也已采用“角色实现归档进可加载 DSO”的结构。保留现有启动协议时，独立静态可执行文件无法替代这些入口。把整个引擎分别静态链接进 UI、服务和插件，还会改变同一进程内共享状态的所有权，本次证据不足以判定兼容。

## 基线与实际链接图

基线为 0047 已签名普通 HAP，SHA-256 为 `3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62`。包内 `libLadybird.so` 与未剥离构建产物的 Build ID 均为 `a8fc78c5740eb96d`。从包内 98 个 arm64 ELF（含插件）读出 843 条直接 `DT_NEEDED` 边，其中 617 条指向包内库。AK、LibCore、LibIPC 分别有 56、42、28 个直接消费者。动态加载的服务边另行核对，没有计入上述数量。[完整依赖图、符号与体积数据](evidence/static-link-0047/audit.json)

| 加载路径 | 已核对的证据 | 对静态化的约束 |
|---|---|---|
| Qt 启动器 → `libLadybird.so` → `main` | `probes/browser/main.cpp` 按文件名打开前端，再按名取入口。原包和本次重链接均导出 `main` | 保留可加载的前端外壳和动态导出 |
| NativeChildProcess → bootstrap → 角色 DSO | SDK 的 `AbilityKit/native_child_process.h` 规定 `库名:函数名`。ChildProcessManager 选择 `Ladybird<角色>Main`，bootstrap 以 `RTLD_NOW` 和 `RTLD_LOCAL` 打开 `lib<角色>.so`，再按句柄查 `LadybirdServiceMain` | 七个 bootstrap 导出、七个角色的同名导出均已在 HAP 中查到。bootstrap 直接依赖只有 libc 和 deviceinfo；若删掉角色 DSO，单查静态依赖闭包不能发现入口中断 |
| 七个角色 DSO → 对应角色归档 | 逐份读取 Ninja 的最终链接命令，WebContent、RequestServer、ImageDecoder、MediaServer、AudioServer、VideoDecoderServer、Compositor 各自链接一个 `lib…service.a` | 可以在每个外壳内部收拢私有实现。若把七个入口直接合并，还须解决同名入口、角色分发和初始化隔离 |

可选的原生 Compositor IPC 还有独立入口。系统打开 `libohos_native_process.so`，走 `NativeChildProcess_OnConnect` 和 `NativeChildProcess_MainProc`，再加载 bootstrap 的 Compositor 入口。服务入口仍负责启动信封、FD、父进程身份及 UID/沙箱检查，并在 READY 前报告失败。调整打包时应保留这两条启动路径及原有检查。Qt 平台与图像插件也属于运行时发现的模块；评估没有改动其加载方式。

## 已链接的局部候选

冻结 HAP 的 98 个 ELF 中，仅前端直接依赖 `liblagom-wakelock.so`；按完整库名扫描包内 ELF，仅该库和前端含这个字符串。用实际 `OhosDisplaySleepInhibitor.cpp.o` 制作私有归档，重放 UI 最终链接。改动限于以归档替代 WakeLock DSO、显式补上原叶子的 `-lnative_window_manager`，并用 `--exclude-libs` 隐藏归档符号。原链接的未定义符号检查保持启用。

| 对比项 | 结果 |
|---|---|
| 链接映射 | LLD map 中有归档成员 `OhosDisplaySleepInhibitor.cpp.o`；候选中有一个局部 `WakeLock::Detail::s_windows` |
| 前端动态导出 | 新增 0，删除 0。比较的是定义符号的名称集合 |
| 动态依赖与导入 | 移除 `liblagom-wakelock.so`，新增 `libnative_window_manager.so`。四个 WakeLock 导入消失，新增两个系统窗口 API 和两个 Qt 6 导入 |
| 同参数 strip 后的 ELF 字节数 | 原前端 6,570,216，原 WakeLock 17,856，候选前端 6,578,896。移除独立叶子后，两项合计减少 9,176 字节。压缩 HAP 大小、启动耗时和 PSS 均未测量 |

WakeLock 自身也有共享状态。`platform/ohos/OhosDisplaySleepInhibitor.cpp` 的 `s_windows` 按 QWindow 记录持有计数与原始亮屏状态。本例成立的条件是整个进程只保留一份实现。引入第二个消费者或保留可按名打开的旧 DSO 时，要重新检查窗口销毁回调与最后一个持有者释放的行为。

## 不能逐个 DSO 复制的状态

| 状态 | 0047 包内的定义与实际导入 | 重复静态吸收的风险 |
|---|---|---|
| `GC::Heap::the()` | 仅 LibGC 定义；WebContent 和 LibWeb 同时导入，且 WebContent 直接依赖 LibWeb。未剥离 LibGC 中存在 `GC::s_the` 的 emulated TLS 描述符 | 同一 WebContent 进程、同一线程内，两个模块可能读到不同的当前堆；跨边界对象的分配、追踪和回收失去一致性 |
| `Core::EventLoopManager::the()` | 仅 LibCore 定义；Qt 前端导入。源码用同一原子指针实现 `the()` 和 `install()` | 一个模块安装 Qt 事件循环，另一个模块可能仍读到未安装的状态 |
| `ChildProcessManager::the()` | 仅 `libohos_native_process.so` 定义；前端、LibCore、LibWebView 等六个 ELF 导入。未剥离文件可见函数局部 `manager` 及初始化 guard | 同一父进程中的退出回调、PID 表、等待者可能落入不同注册表，影响回收和重启 |

这些定义和引用是现有二进制证据；表中故障是改变所有权后可能出现的后果。不同 UID 的服务本来就有独立地址空间。保留一个共享运行时提供者可以维持**每个进程内部**的所有权。若进一步收拢 LibCore、GC、AK、LibIPC、Qt 或 C++ 运行时，需要按加载闭包检查导出与 TLS、跨库创建/释放、回调注册、插件元对象及注册副作用；无普通符号引用的初始化成员还需检查是否进入最终链接图。

## 复跑与验证边界

从仓库根目录运行 `python3 scripts/audit-static-link-0047.py`。需要本机已有的 0047 HAP、native 构建树和原工具链。命令按哈希锁定基线，只读取既有包、对象和 Ninja 命令。每次在 `build/static-link-audit/` 下新建目录，留下 `audit.json`、`frontend.map`、完整链接命令、剥离前后的候选 ELF。仅重放一次前端链接，LLD 限制为单线程。

本次验收截止于主机交叉链接与 ELF 核对。要把局部候选用于分发，仍需单独打普通 HAP，检查移除叶子后的打包清单，并验证前端启动、多窗口亮屏引用计数及窗口销毁。全引擎静态化还需要逐角色启动、退出、重启和多进程 PSS 对照。此次没有生成安装包或进行设备测试。
