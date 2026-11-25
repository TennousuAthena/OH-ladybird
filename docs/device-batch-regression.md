# 冻结基线双包的 HAD-W32 验证记录

2026-11-25。两个候选均以 Ladybird d8ecca134 为基线。普通包 SHA-256 为 `25344c0a0b17890cdbc6ef4f4b0251ef4374278ad35da8d78c0bfdb9b0c645f0`，GPU 包为 `f3411f74505ca8b46e84eb0b630ab402befec4f48d0125e6be8b9f38359c1758`。签名、打包资源与原生库核对记录在 build/device-batch-release 下各版本的 verification 目录。后续选用不同优化、启动器或补丁的交付包须单独验收。

| 真机项目 | 普通包 | GPU 包 |
| --- | --- | --- |
| 覆盖安装、连续冷启动、设置 | 10/10 到达欢迎页，两个设置文件逐字节一致 | 10/10 到达欢迎页，两个设置文件逐字节一致 |
| HTTPS | example.com、debug.kiwi.moe 均加载；自签名、过期、域名不符及不受信任根四个站点均显示证书验证错误 | 相同六例均得到预期结果 |
| PDF | 正文可见，放大后文字宽度由 379 增至 418 像素 | 418 增至 469 像素 |
| 中文输入与失焦重入 | 三次组合提交后两个字段分别为“我我”和“你好” | 同左 |
| 触控 | 10/10，包括触摸帧、慢拖、惯性停止、长按、双指平移与捏合、Qt 回退 | 10/10 |
| 地址栏与标签 | 输入地址、两个标签来回切换、Ctrl+T 新建、在新标签导航并回到原标签均有正文截图 | 本表未计入专项 |
| 像素 | 中文、缺字回退、JPEG、PNG、WebP、AVIF、普通包 WebGL 关闭，共 7 项通过 | WebGL 上下文创建见 gpu-pages；本表未计入实例化和纹理采样像素专项 |

普通包证据根目录为 build/device-batch-normal-regression，GPU 包为 build/device-batch-gpu-regression。两个目录均保留原始启动尝试、设置、截图和页面回传。普通包 PDF 的独立放大回执位于 pdf-zoom-confirm；中文和新标签复验分别在 normal-ime-retry 和 normal-tabs-retry。早期失败采集也保留在各自原目录。启动日志中没有检出 16000050；启动计数基于窗口、标题和服务就绪检查，首帧耗时另行采集。错误页显示统一的 SSL verification failed，页面文字未区分底层具体错误码。

普通包另有物理标题栏动作证据。在 titlebar/summary.json 的同一窗口中，可见自由窗口最大化、还原、最小化。重新激活后窗口顶边从 0 变为 75 像素，整轮严格位置恢复检查未通过。未经这个包的真机媒体回执验证，不能由已打包的 FFmpeg 和 Qt 插件判定硬解及 OHAudio 通过。

主机五项 CTest 的实际测试名为 system-proxy、process-regression、certificate-binding、touch-gestures、settings-geometry，结果在 build/device-batch-ctest.log。可用 scripts/run-frozen-device-regression.sh 复跑所选版本；scripts/run-render-pixels.py 采集像素，scripts/collect-navigation-tabs.py 的 --new-tab 复测 Ctrl+T 与原标签正文。
