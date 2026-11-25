# 0048 系统代理与直连回执

## 最终普通 HAP 的持机采集

使用 USB HDC 保持跨网络切换的控制连接。在接入专用网之前启动采集器。需要 Python 3.11+、DevEco arm64 native SDK、macOS Vision，以及已安装的本轮普通 HAP。传入的 HAP 用于记录主机文件哈希，设备安装来源须由持机者核对。输出目录须为新目录。

```sh
xcrun swiftc scripts/read-device-screenshot.swift -o build/read-device-screenshot
python3 scripts/collect-proxy-0048.py --mode wifi-settings --device "$USB_TARGET" \
  --hap "$SIGNED_HAP" --bind "$ISOLATED_HOST_IPV4" --output build/proxy-final-01
```

脚本记录测试前的 SDK 默认代理和路由。持机者在设置页核对专用 SSID，按提示设置、清除、恢复。脚本检查到主机的路由使用 wlan 接口，并独立读取代理端点和完整排除表。正式测试要求专用网初始 SDK 返回成功且配置为空；读取失败会停止。结束时核对专用 SSID 原值，再核对原网络的默认路由、代理及人工操作的开关。主机异常掉电时按下方第 5 步人工恢复。SSID 由持机者录入，路由与 SDK 代理由脚本读取。

## 隔离模拟器实测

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

1. 记录原网络与默认代理，确认可以重新接回。记录需要临时改变的蜂窝数据、自动切网等开关原值。进入专用网，停用其他可用上行并回读活动网络；确认此 SSID 的代理为“无”。把恢复顺序留在主机上，即使浏览器退出或测试中断也能执行。已有网络的密码、PAC、代理配置均无需编辑。
2. 在主机运行 `python3 scripts/measure-proxy-0048.py --bind <主机在专用网的IPv4>`，将标准输出保存到本轮新建的 JSONL。首行给出代理端点和两个 URL。测试使用明文 HTTP，两个 URL 共用相同数字 IP 和源站端口。代理只转发本轮两个精确 URL 的 GET 到固定源站，丢弃客户端请求头；不记录其他请求的地址或正文。
3. 在该 SSID 的系统设置内填入代理端点，排除表留空，保存并回读。冷启动包含 0048 的 Ladybird，记录安装包 SHA-256、浏览器与 RequestServer PID。在地址栏打开首个 URL，保存显示回执的截图。代理必须出现一次 phase=proxy，源站必须出现一次 phase=proxy、route=proxy，页面末尾随机回执须与该源站记录一致。
4. 保持浏览器和 RequestServer 存活，把同一 SSID 的代理清为“无”并回读。回到原浏览器打开第二个 URL，保存截图并重新核对两个 PID。源站必须出现一次 phase=direct、route=direct，页面回执须一致，代理端不得有 phase=direct。出现重复事件、任一 PID 改变、缺页或缺配置回读时，将该轮标为不完整；重新测量需新启服务取得新 run。此轮验证冷启动读取与清除后的通知；排除表需要单独的测试轮次。
5. 无论成功、中断或失败，先清除专用 SSID 代理并回读，再断开并忘记该临时网络，恢复原网络和临时变动的开关，核对活动网络及默认代理与原值一致。用 Ctrl-C 停本轮服务并关闭临时 AP，撤销本轮添加的防火墙规则。将前后配置、两组 PID、HAP 哈希、页面回执和服务 JSONL 按 run 放在一起；恢复失败须明确记录并交还持机者处理。
