# 监督 14 · 主机 Release 浏览器基准

目标提交为 d8ecca1344ade9afc29c14992333cc32b5cabc9d。每个套件使用同一份原生 Qt Ladybird 与 helper 跑五对。第 1、3、5 对先 ON，第 2、4 对先 OFF。各轮使用临时 profile，计分时唯一的 JIT 设置为 LIBJS_JIT=on 或 off。

监督 11 的三项剖析与监督 12 的三对数字保留作 Sanitizer 诊断，原收益判断已撤回。用 otool -L 检查旧包的 Ladybird、Hub、WebContent 和 liblagom-web.0.dylib，四者均链接 libclang_rt.asan_osx_dynamic.dylib。nm -u 在四者中均列出 ___asan_after_dynamic_init。

## 复跑

在仓库根目录、已登录图形会话的 Apple Silicon Mac 上运行。已有独立构建可直接复跑，脚本为每次执行新建 matrix-* 目录。

    python3 scripts/release14-measure.py build/release14/frozen-02

要从冻结源码重建，指定与本次一致的依赖来源和一个尚不存在的输出目录。

    bash scripts/release14-build.sh /private/tmp/oh-screen-wake.ZCVzaX8e/src/Build/release build/release14/reproduction && python3 scripts/release14-measure.py build/release14/reproduction

本机参考树 HEAD 为 847f2732825ca3a6332d850ecc07daa471846d3a，有未提交修改，CMake 配置为 RelWithDebInfo。重建脚本仅取其第三方 vcpkg 依赖、工具链与 HSTS 缓存，从冻结提交编译 Qt 前端、服务和 Ladybird 库。独立配置为 Release（-O3 -DNDEBUG），开启 JS JIT 编译，关闭 Address、Undefined、Memory 和 Thread Sanitizer。本次 vcpkg 的 Qt 为 6.11.3，监督 12 诊断用 Qt 为 6.12.0。

## 核查与计分

- inputs.json 保存冻结版本、两套基准的 Git tree、应用与 helper 和 LibLagom 动态库的 SHA-256 及链接依赖。启动前检查构建缓存、编译命令、动态依赖和未定义的 Sanitizer 符号。
- hot-loop/verified.json 保存独立探针的相同校验和及 ON/OFF 机器码证据。探针额外启用 help 与 dump-asm。正式计分另起进程。
- 先运行本地页面检查进程树。在每轮的采样点递归识别浏览器后代，核对内核返回的可执行文件路径、已映射的 Qt 与 LibLagom 库，并回读 WebContent 的 JIT 环境。processes.jsonl 保存 PID、父 PID 和文件路径。轮询无法证明两个采样点之间已退出的瞬时进程加载了哪些库。
- 每轮启动前以 10 秒间隔连续三次检查编译工具和模拟器进程。计分期间约每 3 秒记录时间、1/5/15 分钟 load、CPU 前 12 个进程及阻塞进程。发现构建或模拟器进程则结束本轮自己的进程组，保留 host.jsonl，待停稳后以新 runId 重跑。其他主机活动如实记录。
- 官方页面通过随机回环端口回传原始 JSON。Speedometer 校验十轮各 20 套件、58 步和 Sync/Async 时间，复算每轮分数。JetStream 校验 64 个具名子项，复算几何平均，与网页显示的三位小数核对。
- runs.json 逐轮列出原始回执、总分、视口及 Speedometer 三个重点套件的平均毫秒数。summary.json 在两套各五对均通过后写出。总分比采用 ON/OFF，耗时比采用 OFF/ON。范围取五对极值。
