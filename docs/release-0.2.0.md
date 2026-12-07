# 七星浏览器 0.2.0（versionCode 5）未签名发布包

更新日期：2026 年 12 月 7 日。包名 `moe.kiwi.ladybird`，设备类型 `2in1`、`phone`、`tablet`，目标 API 26。

## 这一版改了什么

这一版是 0.1.1 之后的平板性能优化，分三步，每步对应一个补丁和一个提交：

| 步骤 | 补丁与文件 | 内容 |
| --- | --- | --- |
| 运行时 | `patches/ladybird/0079`、`cmake/ohos-arm64.cmake`、`cmake/ohos-release-thinlto.cmake`、`platform/ohos/FontCatalogMatcher.*` | UI 与合成线程用 `OH_QoS_SetThreadQoS` 调度到大核；启用 `-march=armv8.2-a` 与 ThinLTO；中日韩字体回退的缓存键和查找更省；关闭 mimalloc 的 `MI_SECURE`。Rust 静态库只在 `ENABLE_THIN_LTO` 开启时才用 `CARGO_PROFILE_RELEASE_LTO=thin`，避免没有 allocator 特性的库把系统 `malloc` 内联后与 `ladybird_alloc` 跨分配器释放。 |
| 合成与 GPU | `patches/ladybird/0080`、`platform/ohos/OhosSkiaBackendContext.cpp` | Skia 着色器写入磁盘缓存，冷启动后的编译耗时收敛到约 0；按滚动方向不对称的 Tile 窗口与预取；复用表面与缓存，降低整组 PSS。 |
| 触控与刷新率 | `patches/ladybird/0081`、`patches/qt/0021`、`platform/ohos/OhosFrameTimeline.*`、`platform/ohos/OhosTouchGestureRecognizer.*` | 触控惯性滚动由合成器原生驱动（`ScrollFlingController`），点按立即停止；LTPO 刷新率投票；Qt 入口合并同一帧内多余的 `TouchMove`。 |

`probes/process-host/scroll_and_bug_properties.cpp` 补充了三步对应的属性断言。

## 真机对比

同一台 HUAWEI MatePad Pro（`WEB-W00`，2880×1920，120 Hz）、同一充电状态、同一脚本与输入序列。数据在 `build/tablet-opt/runs/`（不入库）：`baseline-0.1.1` 对比 `opt-tablet-final`。

| 场景 | 0.1.1 | 本版 |
| --- | --- | --- |
| Stress 页冷滑，合成器帧率 | 70.3 FPS | 119.4 FPS |
| Stress 页热滑，合成器帧率 | 66.2 FPS | 119.8 FPS |
| GitHub 页滚动，合成器帧率 | 74.8 FPS | 117.2 FPS |
| Bilibili 首页滚动，合成器帧率 | 46.2 FPS | 79.0 FPS |
| Stress 页整组 PSS | 1247.7 MB | 744.5 MB |
| Bilibili 页整组 PSS | 1660.8 MB | 1255.6 MB |

Bilibili 是在线信息流，多次测得 79.0–90.7 FPS，随内容波动。以上只在这一台平板上测过，别的机型没有数据。

## 验证

- 21 项触控端到端测试在 MatePad Pro 上全部通过：19 项自动断言，`bottom_input`（悬浮键盘）和 `select_popup`（下拉菜单）两项看截图确认。`long_press` 在整套运行里被上一项留下的悬浮键盘挡住，单独重跑通过。
- 宿主测试 `ctest` 5/5 通过；本地化测试通过。
- 补丁重放校验：Ladybird 74/74，Qt 14/14。
- 测试期间平板的 `faultlogger` 没有新增崩溃记录。
- 这一版没有在鸿蒙笔记本和手机上重测。

## 未签名包

`build/packages/browser-20261207-102110-unsigned/qixing-browser-0.2.0-unsigned.hap`，由 `scripts/pack-unsigned-release.py` 从上面测过的工程重新打包得到：

- 发布模式（`app.debug` 为 false，无 ArkTS 源码映射），去掉了签名配置，SDK 的 `verify-app` 报告没有签名块。
- 与测试过的调试签名包比较：100 个原生库里 99 个逐字节相同；`libentry.so` 大小、代码段一致，只有 GNU build-id 的 20 个字节不同。`module.json` 只有 `debug`、`buildMode`、`versionName`、`versionCode` 四项不同。
- 原生库检查通过（100 个 arm64 库）。
- SHA-256：`36fec13b0cf04acecb3b638f987bfd14ba1ecbd7a2e2d527b1f498e43f78a2b1`，大小 250728592 字节。

这个包装不上设备。要安装，需要用自己的证书和 Profile 签名：

```bash
# 例：用 DevEco 的 hap-sign-tool 签名后用 hdc 安装
hdc install -r qixing-browser-0.2.0-signed.hap
```

新包没有在真机上装过；真机测试用的是同一工程的调试签名包。

## 重新打包

```bash
python3 scripts/pack-unsigned-release.py \
  --project build/scroll-opt-hap/harmonyos-build \
  --tested build/scroll-opt-hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap \
  --version-name 0.2.0 --version-code 5
```

`--project` 是 `scripts/build-browser.sh` 产出的工程目录，`--tested` 是实际安装测试过的签名包，用于逐库比对。输出目录是 `build/packages/` 下带时间戳的新目录，已存在则不会覆盖。
