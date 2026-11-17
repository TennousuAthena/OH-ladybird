# 完整 Web 引擎实施记录

更新：2026-10-05。本记录与原始开发计划分开维护。

## 当前范围

- **编译／链接 PASS**：固定 Ladybird `921bc80b58a0d0e016c4311480280122233f4cb8` 的完整 LibWeb、LibWebCommon、LibCompositing。
- 上游 CMake 源列表含 LibWeb **1850**、LibWebCommon **67**、LibCompositing **22** 个编译单元，包含实际 WebIDL／Python／IPC 生成结果。
- 实际 OHOS Rust target 编译 HTML tokenizer、Web layout／painting、content blocker 和 compositing crates；沿用上游 release LTO 设置。
- 签名 HAP／页面运行检查：**PASS**。77 个 ARM64 库的完整依赖闭包与 SDK 签名通过；真机冷启动并两次采集新鲜报告，27 项自动检查均通过。

完整 Web 所需网络、数据库、XML、Wasm、SDL 和媒体基础已经单独通过真机检查，见 [Web 基础记录](stage1-web-foundation-validation.md)。

## 平台调整

1. 上游 `UserAgent.h` 显式识别 OHOS，操作系统为 `HarmonyOS`，UA 平台为 `HarmonyOS; AArch64`。
2. 通用 Wasm 解释器需要的 trap 文案移出 fault recovery 条件；本次使用上游解释器配置，未启用 Cranelift JIT。
3. LibCompositing 显式依赖真实 `GLFunctions.h` 生成任务。GL 命令类型和常量来自固定 ANGLE `79ac1a8cd767a32cce6401203e20c4bd4ca4d539` 的官方头文件；该接口不提供 GL 执行库。
4. 将上游 ELF Rust 私有符号策略用于 OHOS，避免不同共享库间的 Rust runtime 状态相互绑定。
5. Gfx 的 OHOS 字体目录为实际 `/system/fonts`。独立 `platform/ohos/SystemFontProvider` 加载字体文件，使用真实 FontCatalog 做样式匹配，并按 cmap 检查 fallback 字符覆盖。
6. LibMediaColor 与 LibMedia 使用相同的导出头命名和定义，消除每次配置时覆盖头文件所触发的重复编译。FontCatalog 的序列化 buffer 保留到 Rust catalog 销毁后，满足借用数据的生命周期。

相关补丁为 `0009`、`0010`、`0011`；`bash scripts/bootstrap-ladybird-source.sh` 可重复确认已应用状态。

## 页面探针

`probes/core/page.cpp` 使用真实 Page／Document 和 Web realm，在主进程内检查：

- HTML fragment、中文 DOM、CSS cascade 和两块 80×48 的 flex 布局。
- JavaScript 修改 DOM／CSS、注册和派发事件、Promise job、GC 后节点保留。
- Rust display-list recording、Skia CPU replay、绿色／蓝色／白色的实际像素，以及中文字符区域的墨色像素。
- 系统字体 catalog、中文 fallback；Qt 显示原始 512×256 bitmap，并保存应用私有 `libweb-page.png`。

本探针只使用初始 about:blank 文档和固定 HTML fragment。浏览器级导航、外部资源加载、页面输入、多进程 WebContent／Compositor 和 GPU 尚待接入。

## 真机结果与保存产物

设备沿用 HAD-W32／MateBook Pro 二合一、API 26、arm64，Qt 6.12。安装新 HAP 后冷启动自己的应用，UI PID 为 **48684**。报告 PID 与实际正在运行的进程匹配；原有 Core／IPC／JS／Gfx／图片、NCP 和 HTTPS 基础检查也均通过。

页面运行结果：

| 检查 | 实测 |
|---|---|
| 原生页面返回值 | `0`／PASS |
| 系统字体 faces | **272**；与 Qt 的字体族计数含义不同 |
| HTML／CSS／flex | DOM 中文与样式正确；80×48 元素位于预期坐标 |
| Web realm JS | DOM／CSS 修改、事件、Promise、GC 保留均通过 |
| Rust display list | **880 bytes** |
| CPU replay | 512×256 BGRA bitmap；绿、蓝、白指定像素通过 |
| 中文字符区域 | **237** 个墨色像素；保存 PNG 视觉检查中文字形正常 |
| 自动报告 | **27 项 PASS**，连续两次采集 |

保存位置：

- HAP：`build/stage1/artifacts/libweb-page-signed.hap`，**216,434,384 bytes**。
- SHA256：`3c2c6ece17129bc19b319f4e2a7906433673a619be4fd959b61c03a937b6b493`。
- 元数据与原始库路径：`build/stage1/page-hap-artifact.json`。**77 个库**的 `.text`／`.rodata`／动态符号与依赖等 ELF 段均与实际构建或 SDK 原始库匹配，包含 Qt 子目录内的 plugins。
- 静态检查／签名日志：`page-hap-native-libraries.json`／`page-hap-signature-verify.log`。
- 真机报告：`build/stage1/page-runtime/`；再次采集：`build/stage1/page-runtime-repeat/`；私有 stderr：`build/stage1/page-native-stderr.log`。
- 应用实际生成的页面 PNG：`build/stage1/page-runtime/libweb-page.png`，**5,838 bytes**，SHA256 `21c3f32360c392a6fae6ef9bd4f28183ffb1575469cb9c66e059a9589a470477`。这是页面渲染结果，不是屏幕截图。

![真机 LibWeb CPU 页面渲染](/Users/takuenn/Workspace/DevEco/OH-Ladybird/build/stage1/page-runtime/libweb-page.png)

`page-smoke-build.log` 记录了完整构建脚本通过。导出头修复后的重新配置只补编剩余 23 项，未再次全量编译 LibWeb；随后 `ninja -C build/ohos-core-probe -n` 返回无待构建任务。

## 重复构建

在 README 中的 SDK／Clang／Rust／Qt／Node／Java／Hvigor 环境下：

完成依赖准备后，可直接运行 `bash scripts/build-page-smoke.sh`。以下为分步命令：

```bash
python3 scripts/bootstrap-web-dependencies.py --only angle
bash scripts/bootstrap-ladybird-source.sh
cmake -S probes/core -B build/ohos-core-probe \
  -DOH_LADYBIRD_ENABLE_WEB_FOUNDATION=ON -DOH_LADYBIRD_ENABLE_WEB_ENGINE=ON
CARGO_NET_OFFLINE=true CARGO_BUILD_JOBS=4 \
cmake --build build/ohos-core-probe --target ohos_page_probe --parallel 4
cmake --preset ohos-page-smoke \
  -DOH_LADYBIRD_COMPILE_API=26 -DOH_LADYBIRD_TARGET_API=26 -DOH_LADYBIRD_COMPATIBLE_API=26
cmake --build --preset ohos-page-smoke
python3 scripts/collect-stage0-device.py --device DEVICE_KEY \
  --expect-toolchain --expect-core --expect-ipc --expect-js --expect-gfx --expect-images \
  --expect-children --expect-web --expect-page --output-dir build/stage1/page-runtime
```

编译日志：`build/stage1/libweb-build.log`；页面探针日志：`build/stage1/libweb-page-native-build.log`。

Gate B 仍待 Core 平台路径和完整集成验证；生产 CA、OHAudio、正式 helper 服务、安全与稳定性仍未完成。
