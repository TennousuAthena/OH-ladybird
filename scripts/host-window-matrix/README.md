# 主机 Qt 主窗口响应式矩阵

2026-11-25 的 [11 组主窗口截图和逐档测量](../../docs/evidence/host-window-matrix/matrix.md) 覆盖 319/320 与 599/600 两组断点、横屏、大字号及左右内边距对照。319 宽窗口与左右各注入 28 的 360 宽窗口均出现地址栏和两个导航按钮相交 48×8。主窗口设置 24 pt 后，地址栏实测仍为 13 px。此次主机 DPR 为 1，系统安全边距为左 0、上 32、右 0、下 0。

在 OH-Ladybird 仓库根目录运行以下命令。脚本为每次采集创建新的 `build/host-qt-window-capture/results.*` 目录，并打印绝对路径。

```sh
bash scripts/host-window-matrix/run.sh
```

此命令面向已有依赖的 Apple Silicon 主机。需要已登录的图形会话、支持 ScreenCaptureKit 的 macOS 14.4 或更新版本、Xcode、CMake、Ninja、Python 与 Pillow，以及仓库现有的 Qt 6.12.0 主机 SDK、0047 生成头和 Hub 端点源码、Skia、LLVM libc 与 Homebrew OpenSSL 头文件。首次准备从本地上游 Git 对象取出 `d8ecca1344ade9afc29c14992333cc32b5cabc9d`，并应用 0042 补丁。脚本优先复用已缓存的同提交 macOS arm64 Sanitizer CI 压缩包。缺少缓存时使用已认证的 `gh` 取 artifact 14954148117，解压前校验 SHA-256。CI 产物有保留期限，长期复跑请保留经校验的 `mac-ci.zip`。

真实 Qt 前端在独立目录中编译和链接。只有 WindowToolbar 的平台条件和屏幕密度查询在主机构建中适配，固定每 vp 对应一个 Qt 逻辑像素。应用进入事件循环后，驱动对同一可见 BrowserWindow 改变尺寸，在每次布局后读取 QWidget 几何、实际字体与行高。主窗口复用生产导航动作、标签栏和地址栏，Hub 和 WebContent 来自同提交。通过临时配置和本地文件 URL 加载页面。

ScreenCaptureKit 只抓取本进程的原生窗口，包含网页的原生合成层。报告逐张核对标题、网页背景像素、截图尺寸和窗口身份。各档 JSON 保留请求尺寸、实际逻辑尺寸、DPR、字体、按钮矩形、系统安全边距（左上右下）和单独注入的工具栏左右内边距。字号对照在窗口层设置 24 pt，并独立读取子控件实际字号。

报告的相交尺寸来自同一窗口坐标系下的可见控件矩形。脚本成功退出表示证据完整，布局异常列保留实测相交结果。主机测量适用于本次 Cocoa 窗口、字体和显示器。系统标题栏和 OHOS 的状态栏由各自平台管理。
