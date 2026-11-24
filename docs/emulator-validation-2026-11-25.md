# 手机与平板 DevEco 模拟器实测 · 2026-11-25

正式普通 HAP 在手机上被安装器拒绝，在平板上安装成功。平板系统能旋转，但浏览器横、竖屏启动均崩溃。四个组合均未取得可用于判定系统栏避让的浏览器界面。

| 目标 | 安装与启动结果（香港时间） | 系统状态栏、底部手势栏 |
| --- | --- | --- |
| Pura 90 手机，横屏及竖屏 | 安装被拒，两个方向均未进入启动测试 | 未测，无应用截图 |
| MatePad Pro 13，横屏 2880×1920 | 05:14:25.117，PID 3371 收到 SIGABRT | 状态栏 y=0、高 78 px，手势栏 y=1864、高 56 px；应用避让未测 |
| 同一平板，竖屏 1920×2880 | 旋转并确认系统窗口宽高后启动，05:16:03.712，PID 4185 收到 SIGABRT | 状态栏 y=0、高 78 px，手势栏 y=2824、高 56 px；应用避让未测 |

## 正式包与环境

使用 `build/accept-0045-normal/verification/package.sha256` 指向的普通发行签名包，实算 SHA-256 为 `75a7df4c28ce016584113b2df403668b95a4966bb913629221b855ee6fb99b18`，与发行记录一致。包内 module.json 声明 moe.kiwi.ladybird、入口 QAbility、仅支持 2in1，最低和目标 API 字段均为 260000026。构建记录显示 SDK 验签成功，包内有 98 个 arm64 库。

本机 macOS arm64，DevEco 自带 Emulator 26.0.0.402。通过 `Emulator -list -details` 核实既有 Pura 90、MatePad Pro 13 均已停止，分别引用 `system-image/HarmonyOS-6.0.31/phone_all_arm/` 和同级的 `tablet_arm/`，版本为 6.1.0.115（API 23）。两个目录都缺失，即使补齐也低于正式包最低 API。镜像根目录 ~/Library/Huawei/Sdk 起初只有 HarmonyOS-7.0.0/pc_all_arm。

分别按 phone、tablet 运行 `Emulator -imageList -deviceType <类型>`，两类均列出未下载的 Release 7.0.0.107（API 26）。用 `Emulator -install -deviceType <类型> -osVersion 7.0.0.107` 下载，两次均返回 The image is downloaded successfully。本次无需手动登录。按 Pura 90、MatePad Pro 13 配置新建 Ladybird_Phone_26、Ladybird_Tablet_26 并冷启动。

## 身份与故障证据

本机监听进程和 Emulator 启动参数分别将两个实例映射到 127.0.0.1:15281 和 127.0.0.1:15283。HDC 在这两个指定端口读回设备类型 phone、tablet，型号均为 emulator，API 均为 26。全程未向真机发送设备命令，未卸载或清数据。结束时正常停止两个新实例。

- **手机**　安装器原文为 `code:9568413 error: check syscap filed and device type is not supported.`。HDC 进程退出码为 0，安装结果以包管理器正文为准。
- **平板**　安装器返回 `install bundle successfully`。两次 `aa start -b moe.kiwi.ladybird -a QAbility` 均受理。横屏 loader 报告停在 executing upstream Qt frontend。两个方向的 Hiview 崩溃记录都指向 QtMainThread 上的 `QOhosWindowProxy::setWindowTitleButtonVisible(bool, bool, bool)`，致命错误为 `This window state is abnormal.[window][setWindowTitleButtonVisible]msg: Set title button visible failed.`。
- **系统栏**　表中坐标来自 WindowManagerService 的物理像素窗口矩形。两次崩溃后焦点均回到 SCBDesktop8（窗口 ID 11），无法计算浏览器内容与系统栏的交叠。

## 本机留证

原始记录保存在工作区 `build/emulator-validation-20261125/`，Git 提交仅含本文档。

| 文件 | 采集时点与用途 |
| --- | --- |
| tablet-landscape-after-crash.png | 横屏退出后的屏幕，2880×1920 |
| tablet-portrait-launch.jpeg | 竖屏启动请求后约 1 秒的屏幕，1920×2880 |
| initial-windows.txt、portrait-windows.txt | 两种方向的窗口矩形及焦点 |
| initial-loader.json、tablet-crashes.txt | 横屏启动阶段及两次系统崩溃摘要 |
