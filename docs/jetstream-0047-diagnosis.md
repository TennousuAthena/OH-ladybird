# 0047 JetStream 2.2 标签崩溃复测

## 冻结主机及 API 26 平板单项结论

冻结 macOS Qt Release（d8ecca134，全套构建输入、Mach-O 依赖和未定义符号通过非 Sanitizer 检查）完成了 JetStream 2.2 的 bomb-workers。独占平板 JS14TabletDiag 上，0047 诊断包先遇到冻结 Qt 平台插件的窗口标题按钮异常。复用项目已验证的移动设备 Qt 修复后，页面完成资源准备并进入子项。WebContent PID 7353 随即报告 Rust 在 AK/Rust/src/region.rs 第 45 行断言列存储的地址空间映射失败。nativespawn 记录该 PID 以信号 6 退出。

冻结 JS 解析器会在每个解析线程首次使用工作区时预留 16 GiB 连续虚拟地址。0054 在 OHOS 上先预留 32 MiB，首次装不下的分配使用剩余预算建立第二段，已交给调用方的数据保持原址，单个解析作业继续使用原有 16 GiB 总上限。修前日志记录了 MAP_FAILED，缺少 errno 和映射名。根因判断还依据同一平板、同一 Qt 插件和同一日志配置下仅更换引擎库的前后对照。

修后两次独立冷进程均记录 enter、leave 和 suite-complete。再用未加阶段打点的锁定 JetStreamDriver.js，冻结主机和修后平板均回传 valid=true，子项列表均只有 bomb-workers。64 项主机 AK 单元测试通过，包括跨段后原引用有效、向量继续增长及回收预算。诊断包经过 SDK 验签，证书链和 profile 与原 0047 一致。这些回执只用于兼容性验证；原真机无效轮保持缺项。本轮独占平板的故障与先前 2in1 的阶段及信号相符，后者缺少同一条 Rust panic 正文。

从仓库根目录执行以下命令可复测主机单项。第一条在独立终端运行，第二组读取该轮的新 URL。平板复测使用同一 URL，通过独占实例的反向端口映射打开。正常结束的阶段文件应包含唯一一对 enter:bomb-workers、leave:bomb-workers，末项为 suite-complete。

    python3 scripts/diagnose-jetstream.py --output build/js14-new-run

    build="$PWD/build/release14/frozen-02"
    QT_PLUGIN_PATH="$build/deps/arm64-osx-dynamic/Qt6/plugins" LADYBIRD_SOURCE_DIR="$build/src" \
      "$build/native/bin/Ladybird.app/Contents/MacOS/Ladybird" --temporary-profile --test-mode "$(cat build/js14-new-run/url.txt)?test=bomb-workers"

本机产物为 `build/jetstream-0047-diagnosis/supervision14-3OKXVI/tablet-fixed.hap`。完整前后包差异、两个平台的标准驱动回执、分阶段时间及原始日志哈希见[监督 #14 证据](evidence/jetstream-0047/supervision14.json)。

## 监督 #14 服务输出

2026-11-25 在独占 API 26 平板 JS14TabletDiag 实测，最初的诊断包两次在创建首个 RequestServer 时返回 16010003，AppMgr 记录 StartChildProcess 29201。冻结原包在同一实例取得 NativeReady。诊断专用 stderr 描述符改用 AF_LOCAL 流式 socketpair 后，父进程成功接收 RequestServer、Compositor 和 WebContent 的 bootstrap、入口及故障前末条日志。显式输出捕获仍走原管道。固定标签为 LBService，必须按正文的 childPid 配对故障事件。

OHOS 诊断构建可启用 CMake 选项 `OH_LADYBIRD_SERVICE_HILOG=ON`。普通浏览器启动服务时由父进程持有 stderr 管道读端，从服务 bootstrap 到退出均使用固定标签 `LBService`。HiLog 行头属于父进程的转发线程，正文中的 `role` 和 `childPid` 来自启动回执。核对故障线程时使用系统故障事件的 PID/TID。服务正文以 public 文本写入，所以该选项默认关闭。显式请求测试框架捕获输出的调用方继续独占 stdout/stderr 管道。

冻结源码的 `dbgln` 在 OHOS 分支用 `write(STDERR_FILENO, ...)`，`warnln` 经 `outln(stderr, ...)` 输出。主机模拟子进程通过这两类写入接口输出两行，再写入无换行尾段并中止。父端在子进程退出后读到全部三段。这项主机检查使用替代 HiLog 接收端。独占平板的系统投递已由本节的 LBService 与退出记录核验。

本机目录 `build/jetstream-0047-diagnosis/service-hilog/` 保存 `service-hilog.hap`、`hap-delta.json` 和 `verify/`。诊断包 SHA-256 为 `65ac0d2f5e193c81c4178469cf4b9f186564e43258af0b3cb3ec00c077013882`。与冻结 0047 签名包逐项比对，差异为 `libs/arm64-v8a/liblagom-webview.so` 和 `.pages.info`，SDK 验签通过，证书链与 profile 逐字节一致。

## 原轮证据

原轮证据位于 `build/accept-closeout-11/0047-bench/JetStream2.2/1-ladybird/`。2026-11-25 12:54:05 收到入口 GET，12:54:08 收到由 `prepareToRun()` 设置的带时间戳的 SVG 请求，12:56:07 的 `early-inspection.jpeg` 同屏显示该轮 URL 和 `This tab crashed`。可定位到页面已执行准备代码。截图时间是崩溃已发生的上界，首个子项是否开始、进程退出状态和信号均缺少原轮记录。两条 RequestServer 的 NativeReady 没有配对的退出记录。该轮结果目录为空。

0047 的 Qt 崩溃页在浏览器自身标记内存超限时显示 `This tab ran out of memory`。通用标题不能区分 IPC 断开、进程故障和系统回收。发生崩溃后，正式采集器会归档当前 HiLog、进程表、faultlogger 目录以及与启动日志身份匹配的 cppcrash。模拟器的 cppcrash 文件名带 UID，报告头分别列出 PID 与 UID。判因时应再核对时间、进程名、Reason、Fault thread 和模块标识。读取失败会保留错误信息。

## 独立模拟器实测

同一签名包、3120 × 2080、原按钮点击时机。直接打开诊断页后，start 先于 fetch-complete 和 prepare-complete，首项 WSL 于 49 秒后返回。第 53 项 Box2D 返回，第 54 项 bomb-workers 在 13:44:42.766 进入。13:44:43.237，系统故障处理器记录 WebContent PID 3870、WebWorker TID 12094 收到信号 6。13:44:43.774，nativespawn 确认 PID 3870 以信号 6 退出。浏览器记录同一 URL，截图显示崩溃页，替代 WebContent PID 为 12176。两个原 RequestServer PID 3850 和 3968 当时均存活。

从诊断页文档加载到该子项约 22 分 19 秒。原真机从页面 GET 到截图只经过 122 秒，两轮缺少可关联的进程故障签名。模拟器 Faultlogger 拒绝了独立 UID 的 WebContent 模块名；可读归档缺少该 PID 的故障栈，因此具体触发 abort 的代码位置仍待确认。主机 Chromium 使用初始化完成后的点击时机，记录到全部 64 项返回及 suite-complete。

另外两轮从正式启动页进入，在独立模拟器写入原轮保存的两份浏览器设置并逐字节回读核验。旧时机的顺序是 start、fetch-complete、prepare-complete；新时机的顺序是 fetch-complete、prepare-complete、start。旧时机完成 WSL 并跨过原轮观测窗口后主动停止。新时机完成 WSL、UniPoker 后进入 uglify-js-wtb；其后截图采集超时，进程快照仍有 WebContent，缺少后续页面回执。可在本机目录 `build/jetstream-0047-diagnosis/{gate-button,trace2}/` 核对原始回执。

本提交保留完整阶段回执和源自系统、父进程的退出证据摘录，可按 SHA-256 核对本机原始文件。见 [phases.jsonl](evidence/jetstream-0047/phases.jsonl) 和 [renderer-exit.json](evidence/jetstream-0047/renderer-exit.json)。

## 独立模拟器复测

从仓库根目录运行。使用已安装 0047 签名包的独立 2in1 模拟器。原包 SHA-256 为 `3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62`。每轮选新的输出目录和空闲端口。

    python3 scripts/diagnose-jetstream.py --start button --port 57907 --output build/js47-replay

服务在 `gate-url.txt` 写入与正式采集相同的启动页，在 `url.txt` 写入可直接打开的基准页。在另一终端仅连接独立模拟器并打开启动页。

    hdc=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc
    target=127.0.0.1:15347
    test "$("$hdc" -t "$target" shell 'param get const.product.model' | tr -d '[:space:]')" = emulator || exit 1
    "$hdc" -t "$target" rport tcp:57907 tcp:57907
    python3 - "$hdc" "$target" build/js47-replay/gate-url.txt <<'PY'
    import json, pathlib, shlex, subprocess, sys
    hdc, target, path = sys.argv[1:]
    url = pathlib.Path(path).read_text().strip()
    from urllib.parse import parse_qs, urlsplit
    run = parse_qs(urlsplit(url).query)['run'][0]
    args = ['aa', 'start', '-a', 'QAbility', '-b', 'moe.kiwi.ladybird', '-m', 'entry',
            '--ps', 'io.qt.appArgsJson', json.dumps(['--diagnostic-run-id=' + run, url])]
    subprocess.run([hdc, '-t', target, 'shell', shlex.join(args)], check=True)
    PY

点击模拟器内的“开始本轮测量”。`phases.jsonl` 按主机时间依次保存入口、预取、资源转换、界面准备、实际 start、各子项进入与返回，以及完成或错误事件。若末条是 enter，先核对进程是否仍存活及 CPU 是否增长。长耗时子项可能持续数分钟。复测修复后的入口改用 `--start initialized`。结束后停止本轮服务并移除对应映射。

    "$hdc" -t "$target" fport rm tcp:57907 tcp:57907

诊断页的同步阶段打点会改变测量耗时。两种诊断模式都关闭正式结果回传。正式入口使用全套锁定资源，在初始化成功后自动点击，汇总时检查全部 64 个子项和总分。主机回归命令如下。

    node scripts/test-jetstream-start.mjs
    python3 scripts/media-measure/verify-browserbench.py build/accept-final-d8ecca134-device
## 0054 合入后的主机回归

> 2026-12-01 更新：0054 已扩展为在 AK `Zone::new` 一处处理，鸿蒙上所有 zone 都先预留 32 MiB，再按需逐段翻倍；LibJS `work_zone.rs` 已还原为上游原样。起因是 bilibili.com 上 Wasm 编译线程的 zone 同样预留失败，见 [bilibili-wasm-zone-1201.md](bilibili-wasm-zone-1201.md)。下文记录的是旧版 0054 的验证。

在冻结上游 d8ecca134 的独立工作树上顺序应用全部 48 个引擎补丁，并用校验模式复核。Zone 测试 13 项通过，AK 全部 64 项通过。两项扩容用例分别覆盖首段耗尽后原切片和总预算保持有效，以及向量跨到第二段后继续增长。这次结果与设备帧率、加载耗时和 PSS 分开统计。

在移植仓库根目录复现，SOURCE 指向打好完整补丁的 Ladybird 源码目录。

    export LLVM_LIBC_INCLUDE_DIR="$PWD/.local/src/llvm-libc/libc"
    (cd "$SOURCE" && cargo test --offline --manifest-path AK/Rust/Cargo.toml --lib zone::tests)
    (cd "$SOURCE" && cargo test --offline --manifest-path AK/Rust/Cargo.toml --lib)

日志在 `build/full-stack-0056.kND58Twi/` 下的 `verify.log`、`zone-with-headers.log` 和 `ak-all.log`。0054 前后三份镜像页的加载耗时和进程 PSS、Speedometer 一对及最终包完整 JetStream 五对仍待 HAD-W32 实测。
