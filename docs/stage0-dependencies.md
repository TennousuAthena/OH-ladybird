# 阶段 0 依赖记录

| 依赖 | 固定版本／校验值 | 用途 | 来源与许可证 |
|---|---|---|---|
| Qt Base | `v6.12.0`，commit `025bdad181de241e81bf853c8a2d7bf3d19261a9` | 匹配的主机工具与 OHOS Core／Gui／Widgets／平台插件 | [官方源码](https://github.com/qt/qtbase/tree/v6.12.0)，保留源码 `LICENSES/`；按各文件 SPDX 标记使用开源构建 |
| Qt OHOS additional packages | `20260415`，SHA-1 `fe3b77744659922977efd926b54a2534ff142f6a` | Fontconfig、FreeType、图片库、ICU、Node Addon API 等开发依赖 | [Qt 官方指南](https://wiki.qt.io/Building_Qt6_for_HarmonyOS)，压缩包保留 `share/*/copyright` 与 `vcpkg.spdx.json` |
| HarmonyOS Native SDK | 本机 `26.0.0.105`，API 26，Clang 15.0.4 | OHOS arm64 工具链与平台头文件／库 | DevEco Studio 自带 SDK；具体环境由 preflight 记录 |
| 桌面 Qt | 本机 6.11.2 | 探针桌面编译和 offscreen 启动检查 | 本机 Homebrew Qt；不进入 HAP |

Qt 官方附加包属于开发用依赖。其二进制 ABI、完整动态库依赖及资源路径仍须通过 HAP 真机加载确认。
JPEG 库另生成一份移除 `DT_RPATH`／`DT_RUNPATH` 的副本用于 HAP，原始库与压缩包保持不变。
此处理保持其余动态表项、符号和文件偏移，输入／输出 SHA-256 记录在 `build/stage0/libjpeg-rpath-cleanup.json`。
当前 Qt 构建使用 API 26 SDK；不将这次结果外推为 API 23 设备验证结果。

参考：[Qt HarmonyOS 构建](https://doc.qt.io/qt-6/harmonyos-building.html)、[HAP 打包](https://doc.qt.io/qt-6/harmonyos-building-deploying-apps.html)、[CMake 元数据 API](https://doc.qt.io/qt-6/qt-for-harmonyos-cmake-api.html)。
