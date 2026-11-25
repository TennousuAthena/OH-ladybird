# JavaScript 即时编译（JIT）

在“性能优化（实验性）”中开启 JIT 需要确认。选择只在完整退出并重开浏览器后成为本次请求。默认关闭。启动和查看设置只读原文件。用户修改某项时只更新该项及其同意版本，保留其它键。旧文件缺少 `javascriptJit` 或缺少版本 1 的 `javascriptJitConsentVersion` 时，读取结果均为关闭。

0052 的 WebContent 启动桥读取 UI 进程的 `OH_LADYBIRD_JS_JIT_REQUESTED=0|1`，并在启动信封中传递布尔值 `jsJitRequested`。UI 从通过身份校验的 WebContent NativeReady 读取 `libJsJit.{requested,active,reason,errno}`，以最近一次就绪回执的 PID 标明来源。缺少回执、请求不匹配或状态字段无效时显示未知。进程退出后仍可查看上次启动结果。浏览器诊断报告中的 `webContentJit` 保留原始原因码。

在已配置主机 Qt Widgets 的 `probes/process-host` 构建目录执行：

    cmake --build . --target jit-settings settings-geometry
    ctest --output-on-failure -R '^(jit-settings|settings-geometry)$'

主机测试在临时目录创建旧格式的两个设置文件，点击真实 Qt 控件并注入 WebContent 回执。实际设备引擎结果可与同 PID 的 `OHLadybird.NativeReady` 对照。

## 0056 普通包真机复验

HAD-W32 候选包 SHA-256 为 3544f092e41fafa580799fa3759636a27ef7c70658fbae9a2c5683e3d73df04c。包内 liblagom-web.so 使用 ALLOW_WRITABLE_CODE_MEMORY，普通签名未声明、未获授该权限。默认 WebContent PID 3443 回报 disabled。回放此前已确认的开启配置并重启后，PID 3746 回报 requested=true、active=false、reason=acl-denied，同轮 HTTP 页面回传 sum=5050。手动点击确认框的证据来自旧包。

恢复后的两份设置与安装前逐字节相同。包内权限名见 build/had-fixed16.qkvvEaA5/jit17-link.json，启动状态及恢复哈希见同目录 jit17/result.json，页面回传见 jit17/on/http.json。授权签名下实际执行、最终普通包和 GPU 包仍待验证。

## HAD-W32 候选普通包

2026 年 11 月 25 日，签名包 `9c1009cd0081855726c241d2346f759c030a54dfb725a35edb6b08e9503af73a` 覆盖安装后，两个用户设置文件与安装前逐字节相同。此前候选 82e6f5e9 的启动回执正确，但真实菜单缺少性能设置入口。提交 636567c 兼容上游窗口菜单名，修复后的包已在同一台设备上点开。

| 操作 | 真机观察 |
| --- | --- |
| 保留旧设置，启动后打开性能菜单 | WebContent PID 23578 回报 requested=false、active=false、reason=disabled。[默认界面](evidence/jit0052/settings-off.png) |
| 点击 JIT 并确认 | 对话框展示系统权限、执行网页脚本的风险和重启要求。确认后界面提示重启生效。[确认框](evidence/jit0052/jit-consent.png) |
| 重启后再次打开性能菜单 | WebContent PID 30464 回报 requested=true、active=false、reason=acl-denied、errno=0。界面显示相同 PID 和缺少权限的原因。[回退界面](evidence/jit0052/settings-requested.png) |
| 回退后运行网页 | 在 Mac 上经无线 HDC 转发本地 HTTP 页，网页进程 PID 33140 仍回报 acl-denied。网页的 JavaScript 闭包、异常与整数计算通过，服务器取得同一 runId 的回传。 |
| 还原用户设置，再次启动 | 实验设置和性能设置在恢复前后按原始备份核对，重启后再次逐字节一致。新进程回报 disabled。已移除临时转发。 |

完整回执在 `build/accept-closeout-11/jit0052-menu-install/`。两次以 data URL 尝试诊断页时，启动参数校验提前退出，留下的是旧报告；表中网页结果来自后续 HTTP 测试，已用独立 runId 核对。该包使用无 ACL 调试签名。真机尚无授权后实际启用 JIT 的证据；最终普通包与 GPU 包仍需复验。
