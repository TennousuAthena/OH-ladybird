# 0045 双包真机回归

2026-11-25 在 HAD-W32 上测试。普通包 SHA256 为 75a7df4c28ce016584113b2df403668b95a4966bb913629221b855ee6fb99b18，证据根目录为 build/accept-0045-device。GPU 包 SHA256 为 0c62dc1619be33fbc4332105caec4c5dfe47bfde858ce67521788bc91396850c，证据根目录为 build/accept-0045-device-gpu。下表目录前缀分别为 normal 和 gpu。

| 验收项 | 普通包 | GPU 包 | 证据子目录 |
| --- | --- | --- | --- |
| 冷启动、设置 | 10/10，设置字节一致 | 10/10，设置字节一致 | *-install、*-startup |
| HTTPS | 2 个正例加载，4 个负例拒绝 | 同左 | *-https。错误页均显示 SSL verification failed。certificate-controls 中的具体错误码来自 Mac 的独立证书校验 |
| 中文字体、缺字回退、四种图片格式 | 7/7 | 8/8，另含 WebGL2 实例化和纹理采样像素 | *-pixels/results 和 display.jpeg |
| 网页中文组合输入、失焦后重入 | 两框最终为“我我”和“你好” | 同左 | normal-ime-retry、gpu-ime |
| 单指、双指与 Qt 回退 | 10/10 | 10/10 | *-touch/summary.json |
| 本地 PDF 正文放大 | 正文宽 296→340 px | 正文宽 339→379 px | *-pages/pdf-viewer-check/viewer-screen |
| 地址栏和标签 | 内建新标签触发进程退出，见 normal-tabs/browser-startup.log | 地址栏访问本地站点、来回切换两标签，三次正文匹配 | gpu-tabs-address/summary.json 和同目录截图 |

普通包新标签和较早 Speedometer 候选的故障记录都包含跨进程大消息读取时 fstat 被拒。0047 单独更换大消息传输机制，其主机验证与候选哈希见 [IPC 专项](ipc-0047-ashmem.md)。

单独复跑地址栏和标签测试可执行下列命令。采集器按可见正文判断每次导航或切换是否生效，保存对应截图和识别结果。

    python3 scripts/collect-navigation-tabs.py --device 192.168.2.121:40679 --output-dir build/tabs-retest
