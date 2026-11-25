# 0047 JetStream 2.2 标签崩溃复测

原轮证据位于 `build/accept-closeout-11/0047-bench/JetStream2.2/1-ladybird/`。2026-11-25 12:54:05 收到入口 GET，12:54:08 收到由 `prepareToRun()` 设置的带时间戳的 SVG 请求，12:56:07 的 `early-inspection.jpeg` 同屏显示该轮 URL 和 `This tab crashed`。可定位到页面已执行准备代码。截图时间是崩溃已发生的上界，首个子项是否开始、进程退出状态和信号均缺少原轮记录。两条 RequestServer 的 NativeReady 没有配对的退出记录。该轮结果目录为空。

0047 的 Qt 崩溃页在浏览器自身标记内存超限时显示 `This tab ran out of memory`。通用标题不能区分 IPC 断开、进程故障和系统回收。发生崩溃后，正式采集器会归档当前 HiLog、进程表、faultlogger 目录以及与启动日志身份匹配的 cppcrash。模拟器的 cppcrash 文件名带 UID，报告头分别列出 PID 与 UID。判因时应再核对时间、进程名、Reason、Fault thread 和模块标识。读取失败会保留错误信息。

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
