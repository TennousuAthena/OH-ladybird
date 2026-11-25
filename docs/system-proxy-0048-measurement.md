# 0048 系统代理与直连回执

## 最终普通 HAP 的持机采集

HAD-W32 只有无线 HDC。若无线 HDC 正经现网 Wi-Fi 连接，正式包的系统代理验收阻塞在网络准备阶段。切换 SSID 会中断控制链，修改现网代理会影响其他应用，HDC 转发也不能单独为正式包选择代理。此时请保留原网络和 HDC。

仅当主机与设备已经同处无上行的专用 SSID，且无线 HDC 已在该网络建立时，持机者才执行以下命令。全程保持原 SSID、地址、路由和 AP。需要 Python 3.11+、DevEco arm64 SDK、macOS Vision 及已安装的正式普通 HAP。持机者核对安装来源，脚本记录主机 HAP 哈希；请使用新输出目录。

```sh
xcrun swiftc scripts/read-device-screenshot.swift -o build/read-device-screenshot
python3 scripts/collect-proxy-0048.py --mode wifi-settings --device "$ISOLATED_WIRELESS_HDC_TARGET" \
  --hap "$SIGNED_HAP" --bind "$ISOLATED_HOST_IPV4" --output build/proxy-final-01
```

持机者核对当前专用 SSID，采集器检查到测试主机的 wlan 路由，记录当前默认路由和 SDK 代理。初始读回须成功且端点、排除表均为空。结束时在同一网络核对原值；HDC 中断时由持机者按第 5 步在设备本地恢复。

## 隔离模拟器实测

### 应用代理热清除修复后

旧实现只监听公共 HTTP 代理和连接变化，探针调用的是进程内的 setAppHttpProxy。应用清除没有触发原有刷新路径，存活的 RequestServer 继续使用上次配置。修复在浏览器进程同时注册 SDK 12 起提供的 OH_NetConn_RegisterAppHttpProxyCallback，两种通知均在浏览器事件循环重新读取有效代理，通过既有 IPC 更新存活实例。退出时按注册 ID 注销回调。读取失败仍保留上次成功快照。

修复包在独立工程中用同一 ArkTS 探针生成。与旧探针包相比，归档内容变更项为 liblagom-webview.so 和随工程重新生成的 libentry.so。首次启动因模拟器锁屏返回 10106102，尚无请求；解锁后以全新 run 重测。

有效 run 为 2426b752972481e300cd397d。请求 ID 为该 run 加路径后缀 /proxy 和 /direct。前者出现在代理和源站，回执 2481052833927034；后者仅出现在源站，回执 4147465995634550。两页 OCR 均匹配。浏览器 PID 3508、RequestServer PID 3920 和 4062 均未更换。应用日志读回从 127.0.0.1:52443 变为 :0。独立 SDK 读取前、中、后均为 2100208，未写系统或 SSID 代理。探针 HAP 哈希、事件、截图和 OCR 位于 docs/evidence/proxy-0048/hot-fixed/。结束时已覆盖回装原移动适配包，核对 15285 无转发、实例已停止。

### 修复前的热切换和冷启动对照

在 API 26 的 2in1 模拟器 127.0.0.1:15285，仅使用回环端点和本轮两个 HDC 反向转发。原普通包 SHA-256 为 25344c0a0b17890cdbc6ef4f4b0251ef4374278ad35da8d78c0bfdb9b0c645f0。单应用实验在独立工程副本应用 scripts/proxy-0048-app-scope.patch 后重新签名。探针包 SHA-256 为 319519ec050c2c94d512a6f47b3fba816b2b77231ecce880c273518196adcbbd。正式包没有探针参数。

SDK 的 network/netmanager/net_connection.h 提供 OH_NetConn_SetAppHttpProxy、OH_NetConn_GetDefaultHttpProxy 和应用代理变更回调。独立原生进程初读返回 2100208，设置返回 0，本进程读回 0、127.0.0.1:23456，清除返回 0，随后再次读取返回 2100208。保留原始错误码，不能据此判断任意真机的默认代理为空。ArkTS 探针在 Qt 启动前调用 connection.setAppHttpProxy，45 秒后清除。浏览器读回配置期间，独立进程的读回与初始值相同。

镜像带 /system/bin/network-cfg，内置用法列出 network-cfg set http_proxy ip:port。镜像的 network-cfg help 和 network-cfg get http_proxy 均无输出且退出 0，无法据此验证读取或清除。镜像活动接口为 eth0，wlan0 无地址。此轮未写系统全局代理。单应用实验只验证浏览器 HTTP 路径和独立观察者的代理读回。专用 SSID 模式中，遵循该网络默认 HTTP 代理的其他进程也可能发请求；测试代理仅转发本轮两个精确 URL，不提供互联网出口。其他应用、VPN 和绕过系统代理的连接均不在双回执覆盖范围内。

同 PID 热清除实测失败。浏览器 9558、RequestServer 10880 和 10996 保持存活；应用已读回空端点，但第二个 URL 仍到达代理，源站记录 direct / proxy。当前实现订阅公共代理及连接变更事件。应用级清除与真实 Wi-Fi 公共事件的行为须分别验证。冷启动对照用同一 run 的两个 URL，第二阶段重启浏览器和 RequestServer；该结果单列。两轮原始事件、摘要、SDK 读回与截图保存在 docs/evidence/proxy-0048/。

重跑时用已安装探针的模拟器标识及 HAP 路径。先运行热切换，再用新的输出目录增加 --cold-control 运行冷启动对照。

冷启动对照 run 78eb20c8d43af858fd40b78f 的代理回执为 7346757503282983，直连回执为 4735940708973705，均由截图 OCR 复核。浏览器 PID 从 16494 变为 16991，RequestServer 集合亦全部更换。代理端只记录第一条请求。结束时独立 SDK 读回与初始值一致。随后按既有模拟器交接记录回装移动适配包（主机文件 SHA-256 为 d3426d48101176b1185694d5ee88697bce883a71a8ecde741c62220b041f51c7），HDC 返回安装成功。已删除本轮临时探针，核对目标无本轮转发，实例清单显示 isRunning=false。

```sh
python3 scripts/collect-proxy-0048.py --mode instrumented-emulator --device 127.0.0.1:15285 \
  --hap "$PROBE_HAP" --output build/proxy-hot-01
```

## 网络准备与人工恢复

本规程由持机者执行。准备仅含主机和测试设备的一次性 SSID，关闭 AP 的互联网共享和上行路由。主机防火墙仅允许测试设备访问测试接口的两个监听端口。使用新的 Wi-Fi 配置，仅更改该配置的手动 HTTP 代理。若设备只提供全局代理，或有强制 VPN、管理策略、无法完整回读的原代理，停止本次测量。排除表无法保证只代理一个目标；连接这张网的其他应用仍可能尝试使用代理。若要求其他应用连尝试都不能发生，应使用独占测试设备或独立模拟器。

1. 确认当前已在专用网，无其他上行、无 PAC/VPN，代理为“无”，无线 HDC 可达。保存 SSID、默认代理及路由，将恢复步骤留在设备旁。任何前提不符就停止。
2. 上方采集器会启动回执服务，记录唯一 run 和两个一次性 URL，不需要另开服务。主机监听在指定测试接口上，源站与代理各用一个 TCP 端口。
3. 在该 SSID 的系统设置内填入代理端点，排除表留空，保存并回读。冷启动包含 0048 的 Ladybird，记录安装包 SHA-256、浏览器与 RequestServer PID。在地址栏打开首个 URL，保存显示回执的截图。代理必须出现一次 phase=proxy，源站必须出现一次 phase=proxy、route=proxy，页面末尾随机回执须与该源站记录一致。
4. 保持浏览器和 RequestServer 存活，把同一 SSID 的代理清为“无”并回读。回到原浏览器打开第二个 URL，保存截图并重新核对两个 PID。源站必须出现一次 phase=direct、route=direct，页面回执须一致，代理端不得有 phase=direct。出现重复事件、任一 PID 改变、缺页或缺配置回读时，将该轮标为不完整；重新测量需新启服务取得新 run。此轮验证冷启动读取与清除后的通知；排除表需要单独的测试轮次。
5. 无论成功、中断或失败，先在同一专用 SSID 本地恢复原代理“无”并保存，再核对原地址、默认路由、SDK 代理和 HDC。保持该网络连接及原有防火墙设置。若控制链意外掉线，先在设备本地恢复设置，再从同一网络重连原无线 HDC 目标，补录回读；将该轮标记中断。
