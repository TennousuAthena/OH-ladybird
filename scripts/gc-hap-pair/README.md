# WebContent GC 标记线程普通包对照

2026-11-25 主机交付目录为 `build/gc-hap-pair/pair-lkkhnr69/`。ON/OFF 各有 264 个签名包条目，263 个逐字节相同，唯一差异为 `libohos_service_bootstrap.so`。两份证书链和签名 profile 均与冻结 0047 相同。相对 0047，两包各有四个条目变化：两个共享观测库、bootstrap 与签名阶段生成的 `.pages.info`。

| 本次交付 | SHA-256 |
| --- | --- |
| ON/gc-ON.hap | `5b38e84e7fd1e989de49cd2c029510e80b764d79b18be6057a40a0ce96dc6419` |
| OFF/gc-OFF.hap | `a43dbc7dbd4b77dd9e849e033633299387a41a43b883a26b7ed4500f3d0998d3` |
| build.log | `8d01a825baf3c71e8965d6e75558eb30c262bfa427d05c1bec749d7a7545009d` |

在仓库根目录执行 `python3 scripts/gc-hap-pair/build.py`。首行给出全新的私有构建目录。成功后看 `verified.json`，其中列出两份已签名 HAP 的相对路径、完整 SHA-256、实测长度和差异。完整编译、链接、打包和校验日志在同目录的 `build.log`。每个模式的 `entries.json` 保存所有签名包条目的 SHA-256，`verify/` 保存 SDK 验签、证书链、profile、原生库和资源报告。

复跑使用本机冻结的 0047 构建图、对象、移植源树、普通 Hvigor 工程及已有的签名材料，依赖同版 DevEco Studio、Xcode、Cargo/Rust 1.98.1 和 APFS。入口先核对冻结签名包 SHA-256，再克隆源树。两个 bootstrap 均从提交 `4961ecbae0b830d35ba8a1bac15cc5980471d0b8` 提取；仅 ON 定义该提交的 `OHOS_WEB_GC_TWO_THREADS`。Rust 归档、服务入口、链接依赖文件、打包工程与 HAP 均输出到本轮目录。两侧使用同一份重新链接的 LibGC 和 WebContent、同一套冻结依赖、同一打包路径和同一签名身份。打包时复用冻结 `libentry.so`，消除从其他路径重编模板产生的二进制差异。新构建路径、ELF build ID 及重新签名均可能影响整包哈希，每次以当次清单为准。

## 用操作者导出的宿主报告验收

1. 按 `verified.json` 记录所用 HAP 和哈希。ON、OFF 使用同一应用身份，每次更换包后冷启动，分别保存该次的 `browser-loader-report.json` 和 `browser-startup.log` 到独立目录。保留安装记录、启动时间和运行标识，以便把报告关联到该次安装。
2. 在主机执行 `python3 scripts/gc-hap-pair/check-report.py ON /路径/ON采集目录`；对照组把两处 ON 改为 OFF。有独立记录的启动标识时，加 `--run-id 标识`。命令只读取已导出的文件。
3. 判读器从 JSON 获取宿主 PID，逐条核对日志中所有 WebContent 的 `OHLadybird.NativeReady`。要求父 PID 一致、子 PID 和 UID 独立、启动令牌、隔离和宿主 socket 校验成功。每个子进程都必须满足预期。缺字段、混入其他启动、没有回执或配置不符，均以非零状态退出。

| 回执中的来源与线程数 | 含义 |
| --- | --- |
| ON：`environment`、`2` | 该 WebContent 的 LibGC 已从环境解析出 2 并缓存，计数包含堆所属线程。 |
| OFF：`default`、1–8 | LibGC 使用可用并行度的默认算法。默认结果也可以是 2。 |
| OFF：`environment`，或 ON 的其他组合 | 当前环境未形成预期对照。bootstrap 保留原有显式环境；无法解析的环境值会走默认算法。两包比较前应排除外部预设。 |

观测函数和标记池的 `thread_count()` 读取同一个 Rust `OnceLock`。WebContent 在就绪回执中写入实际缓存值与来源，宿主验证子进程身份后输出该条 JSON。两包共享此观测代码，因此最迟在 WebContent 就绪时会完成一次配置读取。回执可以确认有效配置；某轮 GC 实际启动或调度了几个辅助线程、以及 Speedometer 性能收益，仍需要另行测量。

构建内置主机测试使用同一份已打补丁的 Rust 池源码，分别在独立进程检查未设置、无效值、0、2 和 65，以及读取后更改环境仍保留原值。另对实际签名 HAP 中的 ELF 导入、导出、ON/OFF 的 setenv 差异及宿主判读器的合成正反例做校验。启动帧继续使用原有 2048 字节限制。用现存 0047 五轮 Speedometer 日志的 25 条 WebContent 记录离线加入两字段并按紧凑 JSON 估算，最大 1406 字节；该数字是历史记录的容量检查。
