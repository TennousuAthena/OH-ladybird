# 平板第二轮：声音、标签页恢复、翻译、实验性功能、自由多窗、中文搜索引擎（2026-12-01 夜）

验收后用户提出的七项，都在 MatePad Pro（WEB-W00）和 HAD-W32 真机上做了改动和验证。本文按问题逐项说明原因、改法和结果。

| # | 问题 | 结论 |
|---|---|---|
| 1 | 平板上部分界面没有中文 | 补译约 180 条，修了翻译脚本的两处遗漏和地址栏建议的标题，中文界面统一称「七星浏览器」 |
| 2 | 从最近任务划掉后再打开，标签页全部丢失 | 鸿蒙上默认恢复上次的标签页；退到后台时把会话写盘并记为正常保存；启动器不再多开一个空白页 |
| 3 | 哔哩哔哩没有声音 | 实际是所有网站都没有声音：音频服务进程被系统拒绝访问音频服务；修好后又修了播放只有 0.64 倍速的问题 |
| 4 | 视频硬解应默认开启 | 改为默认开启，只认用户此后自己做的选择 |
| 5 | 实验性功能页太丑 | 按 Ladybird 设置页的样式重做 |
| 6 | 平板「自由多窗」也要有窗口按钮 | 用 `isInFreeWindowMode()` 和 `freeWindowModeChange` 判断，与电脑模式一样显示；同时去掉系统自带的那一套按钮 |
| 7 | 中文用户的搜索引擎 | 加入百度、搜狗、元宝搜索，中文界面里与必应一起排在最前 |

两台真机的测试结果见文末「真机测试」，补丁和安装包见「补丁与安装包」。

## 3. 没有声音

### 原因一：音频服务进程无法创建播放器

- 七星浏览器的声音由单独的子进程 AudioServer 通过 OHAudio 播放。它原来以「隔离」方式启动（独立 UID，`NCP_ISOLATION_MODE_ISOLATED`）。
- 系统的 SELinux 策略不允许隔离进程访问音频策略服务（SA 3009），所以创建播放器失败。真机日志：

  ```
  moe.kiwi.ladybird:AudioServer/SA_CLIENT: GetSaWrap SA:3009 selinux denied
  moe.kiwi.ladybird:AudioServer/AudioRenderer: [CreateRenderer]sa not start
  moe.kiwi.ladybird:AudioServer/OHAudioStreamBuilder: [Generate]Create OHAudioRenderer failed
  ```

- 结果是所有网站都没有声音，并不只是哔哩哔哩。播放器拿不到输出，媒体时间不前进，测试音停在 2.9 秒。
- 改法：AudioServer 和网络服务、媒体服务一样，以应用自己的身份运行（`NCP_ISOLATION_MODE_NORMAL`）。四处一起改：
  - `platform/ohos/BrowserProcessBridge.cpp`：启动时请求的隔离方式；
  - `platform/ohos/ChildProcessManager.cpp`：子进程管理器对各角色的预期；
  - `platform/ohos/NativeServiceEntry.cpp`：子进程入口自检的身份；
  - `platform/ohos/ServiceSandbox.cpp`：音频服务的沙箱自检。
- 代价：AudioServer 可以访问本应用的数据和网络，与 RequestServer、MediaServer 相同。处理网页内容的 WebContent 仍然隔离。

### 原因二：播放只有 0.64 倍速、断断续续

- 修好第一点后，测试音每秒只前进约 0.64 秒，系统日志 6 秒内出现 140 次「有声/静音」切换。
- 系统的 OHAudio 默认每次回调要约 4458 帧（约 93 毫秒）的数据。网页进程只在共享环形缓冲里提前准备 60 毫秒（目标延迟 100 毫秒减去设备延迟 40 毫秒）。混音器交不出的部分补成静音，60/93 ≈ 0.645，正好是测到的速度。
- 改法：`platform/ohos/OhosPlaybackStream.cpp` 用 `OH_AudioStreamBuilder_SetFrameSizeInCallback`（API 12）把每次回调固定为 20 毫秒（960 帧），与系统音频服务的混音周期一致。创建后在系统日志记一行实际的每回调帧数（标签 `OHLadybirdAudio`）。
- 修好后播放速度为 1 倍，只在循环播放的接缝处有一次短暂静音。

## 2. 划掉后标签页丢失

### 鸿蒙的规则（华为文档）

- 《UIAbility 生命周期》：从 API 13 起，在最近任务里一键清理时，没有实况窗的应用不会收到 `onDestroy()`，进程直接被结束；最近任务里的最后一个应用在前台时才会收到。
- 《应用恢复》：用户主动退出（按返回键退出、清理最近任务）算正常退出，系统会清掉应用保存的恢复状态。所以系统的应用恢复（`appRecovery`、`onSaveState`）在这种情况下不会把页面带回来。
- 《应用被终止》：最近任务上划或清理的退出原因是 `UserRequest`，文档写明「无需处理」。

也就是说，划掉应用是用户主动结束；要在再次打开时恢复标签页，只能由浏览器自己保存并恢复。手机和平板上的主流浏览器都是这样做的。

### 原因

- 上游 Ladybird 默认「正常退出只保留固定的标签页」，设置里的「启动时恢复上次的会话」默认关闭。
- 划掉时如果走了正常退出，会话被清得只剩固定标签页；如果进程直接被结束，下次启动会被当成崩溃：只弹「意外退出」提示，用户不点就没有了。连续两次被结束后连提示都不会自动恢复（防崩溃循环）。

### 改法（`patches/ladybird/0068-ohos-session-restore.patch`）

- `Libraries/LibWebView/Settings.cpp`：鸿蒙上「启动时恢复上次的会话」默认开启。以前保存的设置文件里写的是上游默认值（关），所以和 0063 处理语言列表一样，只认带 `restorePreviousSessionChosen` 标记、由用户自己关掉的选择。
- `UI/Qt/SessionStore.{h,cpp}`、`UI/Qt/Application.cpp`：应用退到后台（Qt 的应用状态不再是 Active）时，把会话写盘，并在会话数据库里记为「正常保存」；回到前台再记为「正在运行」。之后无论用户划掉、一键清理，还是系统回收内存，下次打开都按正常退出处理，直接恢复全部标签页，也不会弹「意外退出」。真正在前台崩溃时，仍按上游的规则处理。
- 用户可以在「设置 → 启动和浏览」里关掉「启动时恢复上次的会话」。

### 启动器多开的空白页（`probes/browser/main.cpp`）

- 测试时发现：恢复出上次的标签页后，最后总多一个空白的新标签页。
- 原因：启动器每次都把 `about:blank` 当作启动网址交给浏览器，浏览器恢复完会话后，又为这个网址单独开一个标签页。
- 改法：只有明确指定了网址（测试参数或冒烟测试版本）才传给浏览器。从桌面打开时不传，浏览器恢复上次的会话；没有会话时显示它平常的第一个标签页。

## 4. 视频硬解默认开启

- `probes/browser/PerformanceOptions.h`：「视频硬件解码」的发布默认值改为开启（包内有 OHCodec 解码器时）。
- 以前是手动开启，设置文件里的 `false` 只说明当时没有打开，不再沿用。和 GPU 加速改默认值时一样，只认带 `hardwareVideoChoiceVersion: 1` 标记、此后由用户自己做的选择。

## 5. 实验性功能页

按 Ladybird 设置页（about:settings）的样式重做（`probes/browser/SettingsDialogLayout.h`、`PerformanceOptions.h`、`ExperimentalFeatures.h`）：

- 页面自带标题和一句说明（平板上的弹窗没有标题栏）。
- 每个功能一行：标题下面是一句白话说明，右边是开关。行在圆角卡片里，用细线分隔；点整行都能切换。
- 开关是 Ladybird 设置页那种胶囊开关，开启时用浏览器的强调色，切换有滑动动画。图形先画在图片上再贴上去，GPU 包也有抗锯齿。
- 颜色跟随浏览器窗口：深色模式、用户选的强调色都会带过来。
- 需要重启时，底部才出现淡色提示条；GPU 加速启动失败等情况也写在这里。
- JIT 的状态改成一句结论（「本次启动已生效」「本次启动未生效：网页进程缺少可执行内存权限」），不再显示进程号和技术细节。
- 确认框同样的样式，按钮按鸿蒙惯例「取消」在左、「确认开启」在右。
- 原有控件的对象名都保留，主机测试（`probes/process-host`）7 项全部通过；`jit-settings` 改为按英文原文断言（测试环境不加载翻译表，原来的中文断言自多语言改造后就过不了）。

## 6. 平板「自由多窗」

- 华为文档《自由窗口适配》：`window.isInFreeWindowMode()` 查询窗口是否处于自由窗口状态，`on('freeWindowModeChange')` 监听变化（API 22）。鸿蒙的 C 接口里没有对应函数。
- `patches/qt/0012-ohos-free-window-mode.patch`：
  - Qt 模板的 `QAbility.ets` 在窗口创建时注册监听并查询当前状态；窗口还没准备好、查询失败时，等窗口第一次显示再查一次。结果交给插件新导出的 `setFreeWindowMode()`（`libqohos.d.ts` 同步声明）。
  - 插件的「窗口管理」能力（`WindowManagement`）改为「电脑模式或自由窗口」，并设置应用属性 `ohosWindowManagement`。
- `patches/ladybird/0070-ohos-free-window-controls.patch`：浏览器窗口监听这个属性的变化，立即刷新窗口按钮。系统有时先改窗口大小、后发自由窗口通知，单靠尺寸变化（0067）会漏掉。

### 自由窗口里出现两套按钮

- 真机上第一次进入自由多窗时，标题栏右上角有两个「最大化」：一个是七星浏览器自己画的，一个是系统的（`uitest dumpLayout` 里是 `ContainerModal` 下的 `EnhanceMaximizeBtn`、`EnhanceMinimizeBtn`、`EnhanceCloseBtn`）。
- 原因：浏览器窗口是无边框窗口，靠插件告诉系统「不要系统标题栏」。插件把这类设置标成「只在窗口模式下生效」（`SystemUpdateData` 的 WindowModeOnly），平板上只认电脑模式，自由窗口里直接丢掉了；设置标题栏按钮的 `setWindowTitleButtonVisible` 也只放行电脑模式。
- 改法（同在 `patches/qt/0012`）：
  - `render/qohosview.h`：WindowModeOnly 的判断加上「或自由窗口」；
  - `render/qohoswindowproxy.cpp`：平板在自由窗口里也可以设置标题栏按钮；
  - `render/qohosview.cpp`：新增 `reapplyWindowFrame()`。进入自由窗口时，按窗口当前的标志重新告诉系统要不要边框和哪些按钮（之前被丢掉的那次不会重发）。
- 结果：自由窗口里只剩七星浏览器自己的一套按钮；退出自由多窗后按钮隐藏，与以前一样。
- 插件用 `build/manual-1201/qt/build_qohos.py` 按冻结的 Qt 套件（final-release-24）重编；改过的头文件放在 `overrides/` 里优先引用。在套件源码上依次打 0010、0011、0012，结果与实际编译所用的文件逐字节相同。

## 7. 中文搜索引擎

- 各家的网址都按实际请求核实过：
  - 百度：`https://www.baidu.com/s?wd=…`，搜索建议用 `https://www.baidu.com/su?wd=…&action=opensearch&ie=utf-8`（OpenSearch 格式，UTF-8）；
  - 搜狗：`https://www.sogou.com/web?query=…`，它的建议接口不是 OpenSearch 格式，所以不提供建议；
  - 元宝搜索：腾讯 2026 年 11 月上线的 so.qq.com，按它自己公布的 OpenSearch 描述（`/content-search.xml`）使用 `https://so.qq.com/isearch?query=…`，没有建议接口；
  - 必应：沿用上游的 Bing，在国内访问会自动转到 cn.bing.com。
- `patches/ladybird/0069-ohos-chinese-search-engines.patch`：
  - `Libraries/LibWebView/SearchEngine.cpp` 在鸿蒙上加入这三个引擎；
  - 欢迎页和「设置 → 搜索」在中文界面里把百度、必应、搜狗、元宝搜索按这个顺序排在最前，其余按名称排在后面；
  - 引擎名称和首字母方块都显示中文（百度、必应、搜狗、元宝搜索；繁体为百度、Bing、搜狗、元寶搜尋）。
- 不改用户已经选好的引擎，也不替用户预选。

## 1. 平板上没翻译的界面

### 怎么找的

- 静态：`scripts/l10n/extract-ui-strings.py --missing` 显示界面层（UI/Qt）该翻译的字面量已经全覆盖。
- 真机（中文系统、深色模式）：逐个打开主菜单和子菜单、长按菜单、设置页全部分区、历史、书签、下载、新标签页、欢迎页、版本页、about:about、出错页、实验性功能页，截图后用 macOS 文字识别（`build/read-device-screenshot`）列出含英文单词的区域。

### 找到的问题和改法

| 位置 | 原因 | 改法 |
|---|---|---|
| 设置页各分区右侧的大标题（Search、Startup and browsing、Memory 等） | 标题写在 `data-title` 属性里、用 CSS 显示，翻译脚本不处理这个属性 | `l10n/l10n.js` 加入 `data-title` |
| 页面脚本拼出来的句子：磁盘占用、下载计数和剩余时间、历史记录的「Today · 日期」、崩溃报告的「几分钟前」、代理说明、欢迎页「您在地址栏中输入的内容会发送给……」等 | 翻译表里只有两条带占位符的句型 | 补 40 余条带 `%名称%` 占位符的译文；单复数各写一条 |
| 设置 → 高级：全部 13 个选项的名称和说明 | 文字来自 C++（`Settings.cpp` 的 `config_variable_definitions`），由页面原样显示 | 补译文 |
| 设置 → 内容拦截：各过滤列表的说明 | 同上（`Settings.cpp` 的 `add_list`）。列表名称是专有名词，保留英文 | 补译文 |
| 出错页的原因，例如「Load failed: Unable to resolve host」 | 引擎给出的英文原因 | 补「Load failed: %reason%」句型和 15 条网络错误原因；占位符里的内容也查表翻译（`l10n.js` 改为递归查找） |
| about:about 里的「Certificate Warning」、支持页的系统探测结果、设置页的几条出错提示 | 同为 C++ 给出的文字 | 补译文 |
| 中文界面里仍写「Ladybird」（关于、意外退出、欢迎使用等 41 处） | 译文保留了英文品牌名，而桌面上的应用名是「七星浏览器」 | 统一为「七星浏览器」（繁体「七星瀏覽器」） |
| 地址栏建议里内置页面的标题，例如输入 `about:set` 时显示「Settings」（HAD-W32 上发现） | 建议来自 LibWebView 内置的英文页面列表（`WebUI.cpp`），不是页面本身的标题，也不经过翻译脚本 | `patches/ladybird/0071-ohos-web-ui-suggestion-titles.patch`：Qt 的建议列表显示这类建议（来源为 `WebUI`）时查翻译表。改后显示「设置」 |

- 新增的搜索引擎名称、实验性功能页的新文字也一并加入。共新增和修改约 180 条，`catalog_checks.py` 检查两份翻译表 0 个问题。
- `patches/ladybird/9000-ohos-ui-localization.patch` 按新翻译表重新生成。
- 版本页底部的「Privacy Policy」「Trademark Policy」仍是英文：翻译脚本按设计跳过指向外部网站的链接（避免把网站标题当成界面文字），这两条链接指向英文页面，保持不变。

## 真机测试

两台都是中文系统。声音只在用户允许的「1% 或很小的音量」下测：系统媒体音量调到最低一格，测试页的音量再设为 5%。

### MatePad Pro（WEB-W00，无线 HDC，GPU 包）

| 项目 | 结果 |
|---|---|
| 声音 | 测试音（WAV、AAC）1 倍速播放；哔哩哔哩视频有声（系统日志里 AudioServer 的输出从静音变为有声） |
| 标签页恢复 | 从最近任务划掉、退到后台后被结束、在前台被安装结束，三种情况再打开都直接恢复全部标签页，不弹「意外退出」 |
| 翻译 | 设置页全部分区、历史、书签、下载、新标签页、欢迎页、出错页（「加载失败：无法解析主机名」）、菜单和长按菜单逐一截图检查，没有残留英文（版本页的两条外部政策链接除外，见下） |
| 搜索引擎 | 中文界面里依次为百度、必应、搜狗、元宝搜索；百度的搜索和建议、搜狗、元宝搜索都能出结果，必应在国内自动转到 cn.bing.com |
| 视频硬解 | 默认开启 |
| 实验性功能页 | 深色模式下显示正常，开关、提示、确认框都按新样式 |
| 自由多窗 | 窗口按钮出现，最大化、还原可用，系统自己的那套按钮不再出现；退出自由多窗后按钮隐藏 |

### HAD-W32（USB，GPU 包）

| 项目 | 结果 |
|---|---|
| 声音 | AudioServer 以应用自己的身份运行（UID 与主进程相同）；测试音 1 倍速，系统每 2 秒回调 100 次（每次 20 毫秒），输出有声 |
| 窗口按钮 | 鸿蒙样式的还原、最小化、关闭；悬停关闭按钮变红，点击后正常退出 |
| 标签页恢复 | 用关闭按钮退出后再打开，两个标签页直接恢复；在前台被安装结束后再打开，三个标签页直接恢复，都没有提示 |
| 翻译 | 设置页（外观、搜索、高级等）、主菜单全部中文；地址栏建议里的「Settings」由 0071 改为「设置」 |
| 搜索引擎 | 排序与平板相同；用户原来选的必应保持不变 |
| 实验性功能页 | 浅色模式下显示正常；视频硬件解码默认开启；JIT 显示「本次启动未生效：网页进程缺少可执行内存权限」 |

## 没有改动、需要知道的

- **哔哩哔哩的「点击恢复音量」**：在平板上用手指点这个按钮，视频会暂停，不会取消静音。网站对触摸点击的处理与鼠标不同，本轮没有改。点视频本身、或用播放器的音量按钮可以取消静音。
- **百度第一次搜索要拖滑块**：没有百度 Cookie 时，第一次搜索会出现百度的安全验证。打开过一次 baidu.com 之后，搜索都能直接出结果。这是百度的反爬机制。
- **在屏保遮挡时被拉起，GPU 加速会退回 CPU 绘制**：HAD-W32 上，浏览器在屏保显示时被安装后重新拉起，这次启动的 GPU 加速失败，实验性功能页提示「本次已临时改用 CPU 绘制」。用户正常打开、或关闭后重开，GPU 加速都正常。只影响那一次启动，设置不变。
- **旧设置文件的迁移**：HAD-W32 上，旧设置文件里上游默认写入的「启动时恢复上次的会话：关」和系统默认的网站语言列表，新版本不再写入（0068、0063，只认用户自己的选择）；书签和性能选项不变。
- **版本页底部的「Privacy Policy」「Trademark Policy」**：指向英文网页的外部链接，翻译脚本按设计不翻译。
- **测试痕迹**：浏览历史里留有测试页。平板上是本机测试服务器的 audio.html、about 页面、哔哩哔哩和各搜索引擎的结果页，笔记本上是 audio.html 和设置页。两台设备的标签页都已还原为一个新标签页，书签、搜索引擎和音量也都已还原。
- **平板最后一次安装没有看界面**：0071 是在平板还原、断开之后才加的。重新连接时，平板已按原来的 10 分钟策略熄屏并上锁（我没有密码，也不应解锁），所以只装上最终包，并核对了系统记录的更新时间（00:31:45）。0071 的效果已在 HAD-W32 上验证；平板上的浏览器装包前已在后台，会话按正常保存记录，下次打开会直接恢复。
- **HAD-W32 的音量键**：媒体音量为 0 时按一次「音量+」，会恢复到上次的 6（包括系统提示音）。本轮测试时在没有播放任何声音前立即降回了最低一格，测完按一次「音量-」，全部回到 0。

## 补丁与安装包

本轮新增或改动：

- `patches/ladybird/0068-ohos-session-restore.patch`（标签页恢复）
- `patches/ladybird/0069-ohos-chinese-search-engines.patch`（中文搜索引擎）
- `patches/ladybird/0070-ohos-free-window-controls.patch`（自由多窗按钮）
- `patches/ladybird/0071-ohos-web-ui-suggestion-titles.patch`（地址栏建议里内置页面的标题）
- `patches/ladybird/9000-ohos-ui-localization.patch`（按新翻译表重新生成）
- `patches/qt/0012-ohos-free-window-mode.patch`（自由窗口：模板、插件能力、系统标题栏）
- `platform/ohos/`：`BrowserProcessBridge.cpp`、`ChildProcessManager.cpp`、`NativeServiceEntry.cpp`、`ServiceSandbox.cpp`（AudioServer 以应用身份运行），`OhosPlaybackStream.cpp`（20 毫秒回调）；`cmake/ohos-service-targets.cmake`（链接 hilog）
- `probes/browser/`：`PerformanceOptions.h`、`ExperimentalFeatures.h`、`SettingsDialogLayout.h`（实验性功能页、视频硬解默认开启），`main.cpp`（不再多开空白页）；`probes/process-host/jit_settings.cpp`（按英文原文断言）
- `l10n/`：`l10n.js`、`zh-Hans.json`、`zh-Hant.json`、`zh-Hant.overrides.json`

安装包由 `build/manual-1201/r2/build.py` 生成（`gpu` 与 `normal` 两种），两台设备装的都是 GPU 包：

| 包 | SHA-256 |
|---|---|
| `build/manual-1201/r2/out/gpu/qixing-r2-signed.hap` | `ce5bb4603bb0bd6a4212fa45f197b8d3e8f370e804c597ddd8f80cb4a619e76e` |
| `build/manual-1201/r2/out/normal/qixing-r2-signed.hap` | `81ae0cccf0ad10211580d9df491d3bc66fb3253303e1c80b3b1a34863dc6cf65` |

设备的接管和还原记录在 `build/manual-1201/matepad/takeover-before-2.txt`、`build/manual-1201/had/takeover-before.txt`。

### 未签名的发布模式包（2026-12-02）

`build/manual-1201/clean/pack_clean.py` 用上面测试过的 GPU 包的工程重新打包，得到 `build/packages/browser-20261202-004255-unsigned/qixing-browser-0.1.0-unsigned.hap`：

- 发布模式（`buildMode=release`）：`app.debug` 为 false，不带 ArkTS 源码映射；ArkTS 只按模板的发布配置做默认混淆（混淆规则里没有开启属性名混淆，插件接口名都保留）。
- 工程里去掉了签名配置，hvigor 只生成未签名包；SDK 的 `verify-app` 报告「No Hap Signing Block」。
- 从干净的工程副本打包，不带上次构建的中间文件。
- 与测试包相比：100 个原生库和全部资源逐字节相同，只有 `module.json`（debug、buildMode 两项）和 `ets/modules.abc` 不同。原生库检查 `PASS`。
- SHA-256：`b4addbef36f6026f792794a9109567ea01541d073643054f3f3c45b8e946fbdf`。同目录有 `package-summary.json`、`native-libraries.json`、`verify-app.log`。
- 这个包本身没有在真机上装过（未签名不能安装）。签名后即可安装；包名仍为 `moe.kiwi.ladybird`，版本 0.1.0（versionCode 1）。

## 应用市场发布（2026-12-02）

### 权限

- 包里只声明两项普通权限：`ohos.permission.INTERNET`、`ohos.permission.PREPARE_APP_TERMINATE`，都是系统授权，不用申请。
- 唯一可能需要申请的受限（ACL）权限是 JIT 用的 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY`（system_basic，仅 PC/2in1 和平板，审核约 3 个工作日）。按用户决定这一版**不申请**，网页脚本继续用解释器。
- 位置、麦克风、通知都不是受限权限，这一版也不声明：
  - 鸿蒙上没有接入系统定位，网页定位返回「无法获取位置」；
  - 麦克风只检查了权限，没有录音实现；
  - 网页通知用的是上游的空实现（`NoOpNotificationBackend`）。
  以后真正接入时，位置、麦克风是用户授权的普通权限（声明并在运行时申请即可），系统通知不需要声明权限。声明了却没有用到的权限会导致审核被驳回。

### 签名与发布包

- 账号已有 3 张发布证书。七星浏览器复用其中「Yunzhi-Workshop-Release-20261114」，在开发者中心新建发布 Profile「QixingBrowserRelease」（发布类型，未勾选任何受限权限，有效期至 2029-11-14）；Profile 存在 `~/.ohos/config/ladybird-release/`。
- `build/manual-1201/release/pack_release.py`：从测试过的 GPU 包工程复制一份，设备类型改为只有 `2in1` 和 `tablet`（华为要求未上架过的应用不要勾选手机），`versionCode` 改为 2（开发者中心已有一个 versionCode 1 的旧包），发布模式，`assembleApp` 签名。
- 结果 `build/packages/browser-20261202-010120-release/qixing-browser-0.1.0-2-release.app`（SHA-256 `5e9d5ef8ec8b5b78f8c973c5760f45f9cdedc98573ae276ffb96196016a08296`）：
  - SDK `verify-app` 验证 `.app` 签名成功（发布模式下内层 HAP 不签名，由应用市场重签）；
  - 100 个原生库与测试过的 GPU 包逐字节相同，原生库检查 `PASS`；
  - 开发者中心解析结果「已达标」，已选为 0.1.0 的发布版本。

### 宣传截图

- 旧的介绍截图是英文界面。重新在真机上拍：HAD-W32（PC/2in1，浅色）5 张，MatePad Pro（平板，深色）4 张，`build/manual-1201/store/`：
  - `dev.py` 驱动设备打开页面并截 PNG 原图（`shots/`）；
  - `compose.py` 做成 JPEG：平板 2880×1920（3:2，开发者中心要求至少 1920×1280），PC/2in1 2880×1620（16:9，要求至少 1920×1080）；上方中文标题和一句说明，下方是截图。电脑截图去掉了桌面状态栏和程序坞；平板截图去掉了状态栏和标签栏（平板上开着用户自己的标签页）。
- 画面用的网站是华为消费者业务官网和华为开发者联盟官网；没有放 JIT 和实验性功能页（这一版没有 JIT 权限）。
