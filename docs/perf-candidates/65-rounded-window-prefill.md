# 普通签名包实验 · 圆角窗口填底

**仅作分析用例，不推荐采用。** 十对模拟器滚动的 FPS 配对差中位数为 −2.55，呈现间隔 P95 差为 +1.80 ms。十对终点像素与主机光栅用例覆盖了各自的取样时点，窗口生命周期内的完整覆盖仍未验证。正式双包继续使用原实现。[模拟器相对值及逐对结果](../release58-emulator-profile-64.md#圆角窗口预填的实测结果)

| 原件 | HAP SHA-256 | 包内 libLadybird.so Build ID |
|---|---|---|
| A · build/release58.WJ3dbzYU/pair/ohos-browser/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap | a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc | 341a938d927e867f10880a9d6fbc4c13c10779e0 |
| B · build/paint65-candidate/paint65-signed.hap | 3c6ef70ced504834a0ce712e6b0bafefc302ba82fe7c31080594fa5f69a55a17 | 721988579d5fbc8a1dad8c64d77db584e06fb3ed |

## 归因与改动

普通包 FP 的 99 个窗内样本中，10 个直接窗口填底样本返回 BrowserWindow::paintEvent+0x118，3 个来自窗口圆角光栅化，另 10 个来自 QRasterBackingStore::beginPaint。候选仅触及第一组的部分工作。10/99 是本次栈样本中可归入目标调用的上限，不能折算为帧时或 FPS 收益。详见 [Raman 的源码与反汇编复核](../release58-qt-paint-source-65.md)。

补丁只改 BrowserWindow.cpp。OHOS 圆角窗口启用 WA_OpaquePaintEvent、使用 Raster 画引擎、DPR 至少为 1、世界变换为单位矩阵、SourceOver 且画笔整体 opacity 为 1、窗口背景为完全不透明纯色时，第一次 fillRect 只画外围 8 个逻辑像素宽的带。两边各内缩 8 后还须有非空中央矩形。原来的 drawRoundedRect 随即使用相同背景覆盖中央。8 大于圆角半径 6，并为抗锯齿边缘留余量。外围的两次绘制、原 mask、边线和系统脏区裁剪均沿用原路径。条件失配回到原填充。此设计只依赖同一窗口同一 paintEvent 的后一次绘制，无须假设曝光、切标签或共享图像恢复时子视图会重绘。

## 主机证据

冻结源码来自上游 d8ecca1344ade9afc29c14992333cc32b5cabc9d 及 release58 产品补丁，外层项目 revision 为 4d7ca76bf0c29ec8fc38cb3beb26f91f90157064。独立目录 build/paint65-candidate 内的 build.py、build.log 记录完整命令。使用冻结 Ninja 图中的原 clang 命令编译 BrowserWindow.cpp，替换静态归档中的同名对象并核对成员顺序，以原 ThinLTO 参数链接。打包在独立 Hvigor 工程和缓存执行，libentry.so 取自冻结中间件。实验补丁已对冻结补丁栈执行 git apply --check。[上游相对路径补丁](65-rounded-window-prefill.patch)

verify/signature.log 记录 verify-app success。证书链与 profile 与 A 逐字节相同。发布验证检查了 98 个 arm64 库和 152 个资源。members.json 比较全部 ZIP 成员的解压字节，两侧各 264 项，唯一不同的是 libs/arm64-v8a/libLadybird.so。候选分离符号 libLadybird.so.debug 与包内 ELF 的 Build ID 相同，见 build-ids.txt。以上相对证据路径均以 build/paint65-candidate 为根。

## 配对复算

Avicenna 的入口读取 build/tablet-appearance-coordination/mencius-65-candidate.json，校验 A/B 的完整 HAP 摘要。build/paint65-ab/plan.json 固定 AB、BA 各五对，共二十臂。每臂复用同一页面、DPR、窗口几何、呈现栅栏分析器，对齐 runId、Surface 和计时时段。终点 PNG 前后均需回读 y=3360，正文逐像素比对。预演独立归档。

在仓库根目录执行以下离线复算，run_dir 指向正式二十臂目录，Python 环境需有 Pillow。

    python3 docs/perf-candidates/replay-paint-pairs.py "$run_dir"

查看每对 B−A 的 FPS、P50/P95 帧间隔与呈现数，并分别检查 AB、BA 及合并后的中位数和范围。终点正文无法验证顶窗圆角或过渡帧。外围和四角、初显、遮挡后暴露、缩放和部分重绘还需单独核对。此构建回执仅覆盖主机验证。
