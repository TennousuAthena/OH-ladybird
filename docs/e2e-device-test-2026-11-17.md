# 真机端到端测试：2026-11-17

目的：把当天[代码审阅修复](review-fixes-2026-11-17.md)构建成签名包，在 HAD-W32（2in1、API 26、USB）上实测。原始记录在 `build/e2e-20261117/`。

## 被测包

- 预设 `ohos-browser-webgl-shared-gpu`（含 WebGL 与 GPU 实验能力，默认全部按用户保存的设置），源码提交 `66125bb`，工作树无未提交改动。
- 签名 HAP 245 MB，SHA256 `e4e6e05b175fbc9f5f12e70125af4f9b374f7ae40a6989d3b3fb37558d8a8667`；96 个 arm64 库，`check-native-libs.py` 通过。
- 用 `hdc install -r` 覆盖安装，安装时间不变、更新时间变化、UID 不变。**设备上无法导出已装 HAP，因此"已装包即此哈希"只有安装回执支持，没有独立核对。**
- 此包默认带诊断探针（`OH_LADYBIRD_ENABLE_DIAGNOSTICS` 对 GPU 实验包默认开启），所以"普通包不含探针"这一项**没有**验证，需要另外构建 `ohos-browser`。

## 构建过程中暴露的问题（均已修复并提交）

从零重建依次失败三次，都是此前依赖本机残留缓存而没被发现的缺口：

| 次数 | 原因 | 处理 |
| --- | --- | --- |
| 1 | cargo 本地缓存缺 `cbindgen`，离线构建失败 | 按 README 执行 `cargo fetch --locked` |
| 2 | 新建构建目录默认用 Makefile 生成器，不会创建 `Bytecode/Op.h` 的输出目录 | 四个构建脚本固定 `-G Ninja`（`fdbb237`） |
| 3 | HAP 预设继承 `ohos-toolchain-smoke`，要求先有 `build/ohos-toolchain-probe` | 新增 `scripts/build-toolchain-probe.sh` 并在打包前调用（`66125bb`） |

为腾出磁盘（原剩 2 GiB），经用户同意删除了可再生缓存：Xcode iOS DeviceSupport 与 DerivedData、Brave／JetBrains／Playwright／SwiftPM 缓存。

## 结果

| 项目 | 结果 | 证据与边界 |
| --- | --- | --- |
| 安装、用户设置保留 | 通过 | 安装前后两个设置文件 SHA256 逐字节一致（含全部测试结束后再核对一次）：局部刷新开启，其余性能项关闭，WebGL 已确认开启 |
| 冷启动 5 次 | 5/5 出现欢迎页 | 采集器全部检查通过；窗口就绪上界 5.4–5.7 秒（轮询上界，不是首屏可操作时间）；全部记录中 `16000050` 出现 0 次。旧包也是 5/5，所以只能说没有退化，**不能说该错误已修复** |
| 6 个 helper | 通过 | RequestServer、ImageDecoder、Compositor、3 个 WebContent 都按预期 UID 策略启动；WebGL 开启时 Compositor 使用应用 UID（实验包设计如此） |
| HTTPS 正向 | 通过 | `example.com`、`debug.kiwi.moe` 加载并完整渲染 |
| 坏证书：自签名 | 拒绝 | 错误页 "SSL verification failed"，已走到证书验证 |
| 坏证书：有效证书链但主机名不符（用 Cloudflare 的 IP 访问） | 拒绝 | "SSL verification failed" |
| 坏证书：过期、主机名错误、不受信根 | 页面拒绝加载，但**无法证明是新验证逻辑拒绝的** | 错误文字是 "SSL handshake failed"，与上面两项不同，也可能是握手更早失败；子进程 stderr 没有被收集，系统日志也没有相关行 |
| IP 证书正向（`1.1.1.1`） | 结论不明 | 20 秒后仍在加载，国内网络对该地址常不通 |
| WebGL 2 绘制（补丁 0014） | 通过 | 本机服务的测试页：121 帧逐帧读回 0 错、实例化绘制、FBO 渲染到纹理、`getError` 全为 0，GPU 为 ANGLE Maleoon 916 |
| 站内导航画面更新 | 本次未复现滞留 | 本地页 → `debug.kiwi.moe` → `example.com`，截图内容都对应；这不是对上次问题（多标签、旧安装）的完整复现 |
| 多文字渲染 | 通过（间接） | `example.com` 的中、阿、法、俄、西文都正常 |

## 没有覆盖

- **中文输入法失焦重入：** 需要临时切换系统输入法，且本轮没有改动与输入相关的代码，未测。
- **合成器 IPC 超时恢复：** 该路径只在"图像共享"选项开启时使用，默认关闭；开启要改用户设置或用命令行临时覆盖，未做。只有主机单元测试覆盖。
- **证书"首证书不是服务器证书"的攻击场景：** 无法在真实网络上构造，只有主机测试 `certificate-binding`。
- 长时间稳定性、物理键盘、帧率、`16000050` 根因。

## 需要更正的说法

测试中途两张截图拍到的是系统屏保（"时刻"照片墙盖在所有应用上），不是浏览器画面，已改名为 `INVALID-screenshot-screensaver-*`，不作证据。屏保会盖住应用并抢走焦点；本轮每次截图前发一次 Shift 键唤醒，没有修改任何系统设置。

## 发现的缺口

**服务进程的 stderr 没有任何收集通道。** `SystemCertificateVerifier` 的失败日志、其他服务的 `fprintf(stderr)` 都看不到：启动日志里的 `NativeStartup/NativeReady` 是 UI 进程自己打印的，系统日志里没有任何 `OHLadybird` 行。因此证书拒绝原因目前只能靠错误页文字推断。建议把服务 stderr 转到应用沙箱内的日志文件，或随启动令牌通道回传失败原因。

## 副作用与恢复

- 设备上的七星已被本次构建覆盖，此前安装的包没有备份（无法导出）；要回退需要重新构建旧提交。
- 屏幕超时恢复为原值 `-1ms` 且无覆盖，应用已停止，我留在设备上的 15 个临时截图已删除，端口转发为空，测试用 HTTP 服务已停止，设备锁已释放。
