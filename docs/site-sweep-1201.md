# 常用网站测试（2026-12-01，HAD-W32，GPU 包 qixing-zone）

脚本和原件在 `build/manual-1130/sweep/`，完整报告为其中的 `report.html`。测试以中文网站为主，全程静音，不登录。

## 结果

- **逐站冷启动（31 个站）**：可访问的 29 个站里，26 个显示正常，网页进程没有崩溃过。HK01、PTT、维基百科在设备所在网络下打不开，不计入。
  - 从窗口出现算起，首屏内容中位数约 1.7 秒，加载完成中位数约 3.6 秒。
  - 单站总内存（全部进程 PSS）约 0.6–1.7 GB：界面进程固定约 315 MB，绘图进程 280–800 MB，网页进程 175–560 MB。
- **连续浏览**：同一实例经地址栏访问 10 个站，再开 3 个标签页，没有崩溃。4 个标签同时打开时峰值 2.44 GB，关掉后 20 秒回落到 0.93 GB。触摸快滑和空格键在多数站点能滚动，政府网的快滑没有生效（已随第 3 项修复）。
- **兼容性**：159 项中通过 132 项。
  - JS 内置 API 全部支持；中文日期、货币、分词和拼音排序正确。
  - 缺失：Service Worker、View Transitions、WebCodecs、WebGPU、MediaRecorder、WebAuthn、EME，以及 CSS 的 `text-emphasis`、`text-combine-upright`、`ruby-position`、`@starting-style`。
  - 媒体：H.264、HEVC、VP9、AV1、Opus、MP3 支持；AAC 不支持（已修复，见下文）。MSE 不支持 MP3，上游在 Mac 上也是如此。原先写的「MP3 不支持」有误。
  - IntersectionObserver 和原生图片懒加载经专项测试正常（`io.json`）。
- **JS 性能**：沿用此前 Speedometer 3.1 的结果，3.95，系统浏览器为 12.0；这一轮没有重跑。

## 待处理

下面第 1–3 项经 Mac 对照确认属于移植问题，已修复并在真机上验证；第 4 项及上文的其他缺失项在 Mac 上同样存在，属于上游。
详见 [site-fixes-1201.md](site-fixes-1201.md)。

1. **（已修复：patches/openssl/0002，OpenSSL 改为按 HWCAP 判断 CPU 能力）网络进程在 OpenSSL ChaCha20 的 SVE 实现上触发 SIGILL**。栈为 `ChaCha20_ctr32_sve` ← `chacha20_poly1305_*` ← `EVP_DecryptUpdate`，来自 `cold/21-12306-cn-index-hilog.txt`。只在 TLS 协商到 ChaCha20-Poly1305 时出现。网络进程会自动重启，但正在加载的请求会丢失，12306 首页因此失去了样式。怀疑 OpenSSL 按 HWCAP 认为 CPU 支持 SVE，但在这颗 CPU 或系统上执行 SVE 指令会出错。可以考虑在鸿蒙上关掉 OpenSSL 的 SVE 路径，例如修改 armcap 检测，或设置 `OPENSSL_armcap`。
2. **（已修复：附带的 FFmpeg 启用 aac 解码器）AAC 不能播放**。国内视频站的音轨大多是 AAC，这一项影响最大。
3. **（已修复：patches/ladybird/0064）京东首页商品区停在灰色占位块**，虎扑列表的缩略图未加载，政府网快滑不滚动。
   原因是鸿蒙单条消息最多只能传 32 个描述符，超出后到绘制进程的连接卡住。
4. **Service Worker 缺失**，依赖它的 PWA 和离线功能不可用。这是上游问题，Mac 上同样缺失。
