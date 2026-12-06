# 平板端到端测试与触控修复（2026-12-01，MatePad Pro）

设备是 HUAWEI MatePad Pro（WEB-W00，OpenHarmony-7.0.0.111，横屏 2880×1920，DPR 2，120 Hz），通过无线 HDC 连接。
测试基于 [site-fixes-1201](site-fixes-1201.md) 的 fix1201 包，重点检查触屏和触控体验。共发现七个问题，全部属于移植问题，
已修复并在真机上验证。

## 接管与恢复

- 开发者选项里没有「充电时保持唤醒」或「充电时不锁屏」。「显示和亮度 → 休眠」原值为 10 分钟，可选项只有 15 秒到 10 分钟，没有「永不」。
- 等价做法：用 `hidumper -s PowerManagerService -a -t` 加一把屏幕常亮锁（PowerMgrKeepOnLock）。它不改「休眠」设置，也不动密码和电池供电时的锁屏策略。
  结束时用 `-f` 撤销。
- 15:15 接管时：AWAKE，`ScreenOffTime=600000ms`，`Last Screen Off=15553817`，`pluggedType=1`。
  静置到 15:27，超过原休眠时长：仍为 AWAKE，`Last Screen Off` 没有变化。
- 记录保存在 `build/manual-1201/matepad/takeover-before.txt`，恢复后的读数附在同一文件末尾。

## 测试方法

- **触控实验页**：`build/manual-1201/matepad/www/touch-lab.html`。页面包含普通按钮、横向滚动区、只认 touch 事件的轮播、
  只认 pointer 事件的轮播（`touch-action: pan-y`）、`touch-action: none` 的画板、嵌套滚动区、输入框、滑块和下拉框。
  页面每 0.4 秒把事件计数和各区域状态发回 Mac，并通过 `/cmd` 接收复位命令。
- **测试脚本**：
  - `lab.py`：服务器、冷启动和坐标换算；
  - `e2e_touch.py`：21 项检查。注入方式为 `uitest` 的点按和滑动，以及 `uinput -T` 的按住和双指操作。
- **真实网站**：高德地图（拖动平移和双指缩放地图）、京东和哔哩哔哩（滚动、点开视频、点按暂停）。

## 发现的问题与修复

| # | 问题 | 原因 | 修复 |
|---|---|---|---|
| 1 | 平板上所有弹出菜单都打不开：浏览器主菜单、网页下拉框、长按菜单 | Qt 插件判断「平板转屏」时，拿物理像素的窗口矩形和逻辑像素的 Qt 几何直接比较，弹出窗口一创建就被当成转屏而关掉；而且非电脑模式下插件不声明 `NonFullScreenWindows`，QWidget 会把每个顶层窗口挪到 (0,0)，大小也停留在创建时的初始值 | `patches/qt/0010`：只对主窗口、按长边是否换轴判断转屏；始终声明 `NonFullScreenWindows`，主窗口的位置大小仍由系统决定 |
| 2 | 网页收不到触摸事件：只认 touch 或 pointer 事件的轮播、`touch-action: none` 的画板、地图都拖不动 | 0039 把手指操作全部换成鼠标点击和滚轮滚动 | `patches/ladybird/0065`：手指先作为 touch 类型的指针输入交给页面（引擎已支持 touchstart、pointerType=touch 和兼容鼠标事件）。页面取消 touchstart/touchmove，或 `touch-action` 禁止这个方向，引擎就回报 Cancelled，界面不滚动；否则界面开始滚动，并给页面发 pointercancel/touchcancel |
| 3 | 网页认不出触屏：`maxTouchPoints=0`、`pointer: fine`、`hover: hover` | 引擎写死为鼠标设备 | 0065：平板和手机（`OH_GetDeviceType`）报 10 个触点、`pointer`/`any-pointer` 为 coarse、`hover`/`any-hover` 为 none；2in1 不变 |
| 4 | 手指在滑块上竖向滑动页面时会改动滑块的值；手指拖不动滑块 | 滑块只听鼠标事件（触摸的兼容鼠标事件要到抬手才有），并且把滚轮当成步进 | 0065：鸿蒙上改听 pointer 事件；横向移动占优才跟随手指，单纯点一下在抬手时定位；只认按下时的那个 pointerId；滚轮不再改滑块 |
| 5 | 页面缩放不是 100% 时，手指滚动距离偏小 | 0039 先把位移除以缩放倍率，`enqueue_input_event` 又除了一次 | 0065：只除一次 |
| 6 | 系统返回手势（Back 键）不会回到上一页，直接把浏览器退到桌面 | 主窗口的 ArkTS 页面没有实现 `onBackPress` | `patches/qt/0011`：页面的 `onBackPress` 交给插件，插件给焦点窗口发 Qt::Key_Back，没人处理时，弹出窗口按 Escape 关闭，主窗口最小化。`patches/ladybird/0066`：网页视图不再吞掉 Key_Back；能后退时由「后退」动作处理（`QKeySequence::Back` 本来就含 Key_Back），不能后退时浏览器退到桌面 |
| 7 | 平板全屏时，标签栏仍显示最小化、最大化、关闭按钮 | 浏览器自绘的窗口按钮只看是否全屏，平板全屏在 Qt 里是「最大化」 | 0066：非电脑模式（插件不声明 `WindowManagement`）下不显示。0067 起按钮改为鸿蒙风格，电脑模式下显示，见[窗口按钮](window-controls-1201.md) |

触摸的归属判定逻辑：
- 每次触摸的 pointerId 互不相同。
- 界面在手指开始拖动的那一刻，记下已发给页面的触摸事件数；等这些事件都有了回复（被合并的移动事件也会以 Dropped 回复），再决定由谁处理。
- 页面 250 毫秒内没回完，就按浏览器处理，以免忙碌的页面拖住手指。
- 快速滑动期间的触摸只用来停住滚动，不交给页面。
- 点按由引擎在 touchend 时生成 click，界面不再合成鼠标点击。
- 长按仍打开右键菜单，同时取消页面的这次触摸。

## 结果（`e2e_touch.py`，GPU 包）

| 检查 | 修复前 | 修复后 |
|---|---|---|
| 网页识别触屏（maxTouchPoints、coarse、hover none） | 不通过 | 通过 |
| 点按：一次 click，页面收到 touchstart/touchend 和 pointerType=touch | 通过（无触摸事件） | 通过 |
| 拖动滚动、快速滑动、横向滚动区、嵌套滚动区 | 通过 | 通过 |
| 快速滑动中点一下：停住，不触发 click | — | 通过 |
| 只认 touch 事件的轮播 | 不通过 | 通过（偏移 −173） |
| 只认 pointer 事件的轮播（横向），竖向滑动仍滚动页面 | 不通过 | 通过 |
| `touch-action: none` 画板 | 不通过 | 通过（160 个点，类型 touch） |
| 滑块：横向拖动；竖向滑过不改值；之后点别处不改值 | 拖动靠滚轮误判通过 | 通过 |
| 复选框、锚点链接、`target=_blank` 链接 | 通过 | 通过 |
| 输入框弹出软键盘并输入 | 通过 | 通过 |
| 长按：选中单词并弹出菜单 | 菜单不显示 | 通过 |
| 下拉框弹出、浏览器主菜单、点菜单项 | 不显示 | 通过 |
| 双指缩放 | 通过 | 通过（visualViewport 3.4） |
| 返回手势：先后退，无历史时退到桌面 | 直接退到桌面 | 通过 |

- 普通包抽测了点按、拖动、两种轮播、画板、滑块和下拉框，全部通过。
- 真实网站：
  - 高德地图：拖动和双指缩放都由页面处理（pageOwned=2），地图跟手，页面不滚动；
  - 京东、哔哩哔哩：滚动交给浏览器（browserOwned）；
  - 点封面在新标签页打开视频，点画面能暂停。
- 主机上的触控手势测试（`touch-gestures`）通过。

## 未修复与注意事项

- 屏幕底部的输入框会被**浮动键盘**挡住。浮动键盘由用户放置，系统不会因此缩小页面。固定在底部的全宽键盘下的表现没测，因为要改用户的键盘设置。
- 引擎没有 `ontouchstart` 这类事件处理属性，`'ontouchstart' in window` 仍为 false。网站一般还会看 `maxTouchPoints`，这一项现在已经正确。
- 菜单行高约 26 vp，比鸿蒙建议的触控尺寸小；文字选择手柄、双击缩放没有做；这台设备没法用命令行转屏，横竖屏切换没测。
- 高德提示「浏览器未开启 WebGL」，和触控无关，另行跟进。
- 用 uitest 注入拖动时，开头的停顿会被高德识别为它自己的长按菜单。这是注入方式的问题，浏览器统计里没有长按。
- 2in1 也走同一套触摸逻辑（只是不报 coarse）。HAD-W32 这轮没有接管，发布前要在 2in1 上重跑 `collect-touch-gestures.py`
  和这套实验页。

## 构建与安装包

- `build/manual-1201/touch/build.py gpu|normal --with-qt`：
  - 在 fix1201 的基础上，重编 liblagom-web（EventHandler、HTMLInputElement、Navigator、Window）和 liblagom-webview（ViewImplementation）；
  - 界面层用多语言树加本次的 WebContentView、BrowserWindow 重编全部 69 个源文件，重链 libLadybird；
  - 换入 `build/manual-1201/qt/libqohos.so`（`build_qohos.py`，用 final-release-24 冻结的 Qt 套件重编，只含 0010 和 0011）；
  - 给打包工程里的两个 ArkTS 页面加上 `onBackPress`，签名打包。
- 产物：
  - GPU 包：`build/manual-1201/touch/out/gpu/qixing-touch-signed.hap`；
  - 普通包：`build/manual-1201/touch/out/normal/qixing-touch-signed.hap`；
  - 哈希见 `build/manual-1201/touch/hap.sha256`。
  - 这两个路径现在是加了 0067 的新包，哈希见[窗口按钮](window-controls-1201.md)；上面的哈希是本轮测试时的包。
- 补丁：
  - `patches/ladybird/0065-ohos-touch-events-for-pages.patch`、`0066-ohos-tablet-window-and-back.patch`；
  - `patches/qt/0010-ohos-tablet-popups.patch`、`0011-ohos-system-back.patch`；
  - `platform/ohos/OhosTouchGestureRecognizer.h` 新增 `is_flinging()`。
  - 用 `make_tree.py --with-generated` 验证过，58 个补丁加 9000 能按顺序全部打上。
