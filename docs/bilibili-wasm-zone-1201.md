# bilibili.com 网页进程崩溃：zone 预留超出地址空间（2026-12-01）

## 结论

在 HAD-W32 上打开 bilibili.com 首页，网页进程（WebContent）启动约 4 秒后收到 SIGABRT 退出，页面显示崩溃。修复前用同一个包冷启动 2 次，2 次都崩溃；修复后冷启动 3 次，每次停留 45 秒，均未崩溃，首页正常显示。原因和改动如下：

| 问题 | 改动 |
|---|---|
| bilibili 首页加载 WebAssembly。引擎为 Wasm 即时编译开了「LibWasm JIT」线程，数量是核数减 1，HAD-W32 上是 19 个。每个线程的汇编工作区（`ak::Zone`，上限 16 GiB）在第一次使用时预留整整 16 GiB 地址空间，另外每个线程还有 1 GiB 的代码区。鸿蒙的进程只有 39 位地址空间（512 GiB），再加上 GC 的 64 GiB 等其他预留，后面的线程 `mmap` 失败，Rust 断言 `mapping address space for a column failed` 触发 panic，进程 abort。 | 扩展 `patches/ladybird/0054-ohos-parser-zone-reservation.patch`，改在 AK 的 `Zone` 本身：鸿蒙上每个 zone 先只预留 32 MiB，不够时再接一段新的地址空间，每段至少是上一段的两倍，并且至少装得下这次分配，直到原来的上限。其他平台行为不变。 |

0054 原先只给 JS 解析器的 zone 改了初始预留。这次改在 `Zone::new` 一处，正则引擎、JS JIT 的几个 zone、Wasm 编译线程，以及以后上游新增的 zone 都会自动覆盖到。LibJS `work_zone.rs` 里原来那一处单独改动已经多余，已还原为上游原样。现在 0054 只修改 `AK/Rust/src/zone.rs` 一个文件。

## 怎么定位的

1. 用 `hilog` 在启动全程抓系统日志。系统崩溃转储（DfxFaultLogger）给出崩溃线程 `LibWasm JIT` 的调用栈：`ak::zone::Zone::grow` → `ak::region::Region::commit` → `core::panicking::assert_failed::<*mut c_void, *mut c_void>` → `std::process::abort`。寄存器里残留的 panic 文本是「…for a column failed」，对应 `AK/Rust/src/region.rs` 里 `mmap` 结果为 `MAP_FAILED` 时的断言。
2. 崩溃线程的栈地址在 `0x70_xxxx_xxxx`，shell 的栈在 `0x7f_a7xx_xxxx`，说明用户地址空间上限是 `0x80_0000_0000`，即 512 GiB。设备有 20 个核。
3. `Libraries/LibWasm/JIT/src/lib.rs` 里汇编工作区的上限是 `1 << 34`（16 GiB），代码区是 `1 << 30`。19 个线程合计预留约 323 GiB。
4. 0047 JetStream 诊断时，JS 解析器也因为同样原因失败过（见 `docs/jetstream-0047-diagnosis.md`）。

## 0054 现在的做法

- `Zone::INITIAL_RESERVATION`：`target_env = "ohos"` 时为 32 MiB，其他平台为 `usize::MAX`，也就是一次预留到上限，与上游一致。
- 当前段装不下时，新开一段，大小取 `max(本次大小, 当前段 × 2)`。原先的写法是新段直接按剩余上限（约 16 GiB）预留，碰到需要多段的工作量照样会失败；而在 32 MiB 起步时，单次超过 32 MiB 的分配还会无限递归。
- 只有最后一段对外分配内存，前面的段保持不变。`scope()` 记录「第几段、用了多少」，结束时回到那个位置，并丢掉期间新开的段。`grow_in_place()` 只在最后一段里原地扩展。一个切片不会跨两段。

## 测试

主机（macOS）上用打好全部补丁的源码跑：

```sh
export LLVM_LIBC_INCLUDE_DIR="$PWD/.local/src/llvm-libc/libc"
(cd "$SOURCE" && cargo test --offline --manifest-path AK/Rust/Cargo.toml --lib)
```

- AK 全部 67 项通过。其中 zone 16 项，新增 3 项：大块数据单独成段、多段翻倍且 `scope` 丢掉期间新开的段、向量跨多段增长后内容不变。
- 压力验证：临时把 `INITIAL_RESERVATION` 改成 64 KiB，并对所有平台生效，让真实代码频繁走多段路径。AK 67 项、Wasm JIT、Wasm 引擎（含全部 fixture 模块）和正则引擎的测试全部通过。这个改动只用于测试，没有进入补丁。

真机（HAD-W32，GPU 包）：`build/manual-1130/zone/bili_check.py` 冷启动打开 `https://www.bilibili.com/`，全程记录 `hilog`，并统计 WebContent 的信号退出和 `NativeExit`：

| 包 | 次数 | WebContent 崩溃 |
|---|---|---|
| 修复前（多语言包 `84034776…`） | 2 | 2（SIGABRT，栈同上） |
| 修复后（`qixing-zone-signed.hap`） | 3 × 45 秒，最后一次多停留约 4 分钟 | 0 |

为了遵守静音要求，测试没有打开视频播放页，也没有点击页面。浏览器设置里的自动播放策略是「阻止有声自动播放」，测试期间音频服务里没有浏览器的播放流。

## 构建

`build/manual-1130/zone/build.py gpu|normal` 在多语言包的基础上增量构建，不写入冻结目录：

1. `src/` 是 release58 冻结源码的副本，换上新的 `zone.rs` 和上游原样的 `work_zone.rs`。
2. 用冻结的 cargo 命令重编全部 15 个 Rust 静态库。每个库都带一份 `ak`，而且 `liblagom-webcommon`、`url`、`regex`、`wasm` 会导出 zone 的符号，运行时互相顶替，所以必须全部重编。重编后生成的 FFI 头文件与原来逐字节相同。
3. 按冻结的链接命令重新链接 13 个用到这些静态库的 .so。`libCompositor.so` 使用 fix58 里带 QoS 的服务入口对象。脚本会检查每个带 zone 代码的库都换成了新版本。
4. 替换多语言包工程里的这些库，组装、签名并验签。

输出：GPU 包 `build/manual-1130/zone/out/gpu/qixing-zone-signed.hap`，普通包 `build/manual-1130/zone/out/normal/qixing-zone-signed.hap`。

## WebAssembly 支持现状（修复后，HAD-W32 GPU 包实测）

脚本是 `build/manual-1130/wasm/wasm_check.py`。测试页用手写字节的 wasm 模块（`wasm_modules.py`，已在本机 Node 中校验），经 `hdc rport` 由本机提供，服务端带 COOP/COEP 头。结果在 `build/manual-1130/wasm/runs/run1.json`。

| 项目 | 结果 |
|---|---|
| 特性校验 | MVP、符号扩展、饱和浮点转整数、多返回值、批量内存、引用类型、多内存、SIMD、Relaxed SIMD、尾调用、异常处理（旧版 try/catch 和新版 exnref）、线程原子操作、Memory64、扩展常量表达式、GC，16 项全部通过；非法模块被正确拒绝 |
| JS API | `Module`、`Instance`、`Memory`、`Table`、`Global`、`Tag`、`Exception`、`compileStreaming`、`instantiateStreaming` 齐全；流式实例化可用；i64 与 BigInt 互转正确 |
| 共享内存 | 跨源隔离（`crossOriginIsolated = true`）下可以创建 `shared: true` 的内存，其 buffer 是 `SharedArrayBuffer` |
| 计算正确性 | i32 循环、f64 循环、内存读写三个函数在 0 到 300 万次迭代下，结果与 JS 参考实现完全一致 |
| JIT | 生效。同一 200 万次迭代的整数循环，wasm 每次 2–5.5 ms（波动来自大小核调度），JS 每次约 79 ms，wasm 约快 15–30 倍。按解释执行估算需要数百毫秒，所以 wasm 跑的是编译后的本机代码 |

JS 和 Wasm 的 JIT 现在情况不同：
- JS JIT 由我们 0052 的策略先查询系统权限，结果是 acl-denied，所以关闭。
- Wasm JIT 不做这个查询，直接映射可执行内存。当前包是调试签名（profile 类型 debug，未申请 JIT 权限），系统允许这样做。

换成正式发布签名后是否仍然允许，还没有验证。如果系统直接拒绝可执行映射，引擎会退回解释执行，只是变慢。但如果映射成功、写入代码后切回可执行时被拒，引擎会直接 abort。正式签名前需要专门测一次。
