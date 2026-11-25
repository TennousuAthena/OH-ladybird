# 0047 JetStream 2.2 标签崩溃复测

## 监督 #14 服务输出

2026-11-25 在独占 API 26 平板 JS14TabletDiag 实测，最初的诊断包两次在创建首个 RequestServer 时返回 16010003，AppMgr 记录 StartChildProcess 29201。冻结原包在同一实例取得 NativeReady。诊断专用 stderr 描述符改用 AF_LOCAL 流式 socketpair 后，父进程成功接收 RequestServer、Compositor 和 WebContent 的 bootstrap、入口及故障前末条日志。显式输出捕获仍走原管道。固定标签为 LBService，必须按正文的 childPid 配对故障事件。

OHOS 诊断构建可启用 CMake 选项 `OH_LADYBIRD_SERVICE_HILOG=ON`。普通浏览器启动服务时由父进程持有 stderr 管道读端，从服务 bootstrap 到退出均使用固定标签 `LBService`。HiLog 行头属于父进程的转发线程，正文中的 `role` 和 `childPid` 来自启动回执。核对故障线程时使用系统故障事件的 PID/TID。服务正文以 public 文本写入，所以该选项默认关闭。显式请求测试框架捕获输出的调用方继续独占 stdout/stderr 管道。

冻结源码的 `dbgln` 在 OHOS 分支用 `write(STDERR_FILENO, ...)`，`warnln` 经 `outln(stderr, ...)` 输出。主机模拟子进程通过这两类写入接口输出两行，再写入无换行尾段并中止。父端在子进程退出后读到全部三段。本项检查使用替代 HiLog 接收端，系统投递仍需在独占模拟器核验。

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
