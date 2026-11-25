# 圆角窗口填底 · 主机 Qt 光栅像素对照

macOS arm64 主机模拟，使用仓库已有的 Qt 6.12.0 macOS SDK。QPainter 实际绘制到 ARGB32_Premultiplied QImage。对照程序复刻[实验补丁](65-rounded-window-prefill.patch)的圆角、不透明窗口分支。基线先填整窗，候选按相同条件选择只填外围 8 个逻辑像素，最后两边用相同的笔和刷画抗锯齿圆角。每张图从相同、预乘 alpha 随位置变化的底图开始。

**165 组全部通过。** 40 组进入边带分支，125 组回退整窗填充，其中半透明纯色和渐变各 55 组，另 15 组为内缩后没有中央矩形的不透明纯色小窗。逐像素比较包含 alpha。下表是累计物理像素比较次数，可重复计入不同测试组的同一位置。

| 比较位置 | 次数 | 差异或越界改写 |
|---|---:|---:|
| 损伤内四角（距两条边均小于 8） | 55,092 | 0 |
| 损伤内其余边带 | 67,743 | 0 |
| 损伤内中央 | 154,806 | 0 |
| 损伤外，两侧均与原底图比对 | 351,438 | 0 |

逻辑尺寸为 73×51、17×17 和 16×15，覆盖常规、一像素宽中央和空中央。DPR 取 1、1.25、1.5、1.9、2，物理画布向上取整。损伤覆盖整窗、仅中央、两个不相连的对角区域、跨越边带与中央的窄条；空损伤跳过。用另一张同 DPR 的 QImage 经同一 QRegion 裁剪生成损伤掩码，再以物理像素中心划分角、边、中央。10 组整窗负对照故意删除全部预填，10 组均检出差异。

**适用范围。** 本结果验证上述合成底图、画笔、损伤和 DPR 的光栅输出。OHOS 窗口遮罩、QPA backing store、曝光与呈现时序仍由设备端或模拟器取证。该程序没有加载或改写 HAP，也没有测帧时。

从仓库根目录复跑，使用本机已有 SDK：

    qt="$PWD/build/host-qt-sdk/6.12.0/macos"
    mkdir -p build/paint65-host-pixels
    clang++ -std=c++17 -F"$qt/lib" -framework QtGui -framework QtCore -Wl,-rpath,"$qt/lib" docs/perf-candidates/65-prefill-raster.cpp -o build/paint65-host-pixels/check
    build/paint65-host-pixels/check
