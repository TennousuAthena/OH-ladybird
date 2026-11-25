# JavaScript 即时编译（JIT）

在“性能优化（实验性）”中开启 JIT 需要确认。选择只在完整退出并重开浏览器后成为本次请求。默认关闭。启动和查看设置只读原文件。用户修改某项时只更新该项及其同意版本，保留其它键。旧文件缺少 `javascriptJit` 或缺少版本 1 的 `javascriptJitConsentVersion` 时，读取结果均为关闭。

0052 的 WebContent 启动桥读取 UI 进程的 `OH_LADYBIRD_JS_JIT_REQUESTED=0|1`，并在启动信封中传递布尔值 `jsJitRequested`。UI 从通过身份校验的 WebContent NativeReady 读取 `libJsJit.{requested,active,reason,errno}`，以最近一次就绪回执的 PID 标明来源。缺少回执、请求不匹配或状态字段无效时显示未知。进程退出后仍可查看上次启动结果。浏览器诊断报告中的 `webContentJit` 保留原始原因码。

在已配置主机 Qt Widgets 的 `probes/process-host` 构建目录执行：

    cmake --build . --target jit-settings settings-geometry
    ctest --output-on-failure -R '^(jit-settings|settings-geometry)$'

主机测试在临时目录创建旧格式的两个设置文件，点击真实 Qt 控件并注入 WebContent 回执。实际设备引擎结果可与同 PID 的 `OHLadybird.NativeReady` 对照。
