# 界面语言：英文、简体中文、繁体中文

七星浏览器的界面语言跟随系统：系统语言列表里第一个有译文的语言就是界面语言，都没有时用英文。网站语言（Accept-Language 和 `navigator.languages`）也跟随系统，只有用户在设置里自己选了网站语言，才改用用户的选择。

上游 Ladybird 没有界面本地化。我们的做法以「方便跟进上游」为第一原则：

- 源码里的界面文字保持上游的英文原文，翻译表以英文原文为键（gettext 的做法）。上游改了某句文字，这句只是暂时显示英文，不会冲突，也不会出错。
- 给 UI/Qt 加翻译调用的补丁完全由脚本生成，不手改。跟进上游后重新运行脚本即可。
- 原生界面、启动器、下载提示和浏览器自己的页面共用同一份翻译表。

## 组成

| 位置 | 作用 |
|---|---|
| `l10n/zh-Hans.json` | 简体译文，唯一需要人工维护的译文。格式 `{"language": "zh-Hans", "strings": {"英文原文": "译文"}}` |
| `l10n/zh-Hant.json` | 繁体译文，由 `scripts/l10n/make-zh-hant.py` 生成：OpenCC `s2twp`（台湾字形和用语），再换成台湾、香港用户熟悉的浏览器用语（分頁、網址列、瀏覽記錄、「」引号），最后应用 `l10n/zh-Hant.overrides.json` 里的逐条修正。不要手改 |
| `l10n/l10n.js` | 翻译浏览器自己的页面（about: 页面、错误页、目录页） |
| `platform/ohos/OhosLocalization.{h,cpp}` | 选择界面语言、读取翻译表、按英文原文查译文。编进 `libohos_native_process.so`，导出 C 接口 |
| `probes/browser/UIText.h`、`main.cpp` | 启动器在 Qt 启动时按系统语言配置界面语言，安装按原文查表的 `QTranslator`（Qt 自带的按钮、右键菜单和 UI/Qt 里的 `tr()`），启动器自己的对话框也用它 |
| `patches/ladybird/9000-ohos-ui-localization.patch` | 由 `scripts/l10n/mark-ui-strings.py` 生成：UI/Qt 里翻译表有译文的字面量改为经 `Ladybird::ui_text()` 等函数显示，新增 `UI/Qt/Localization.h`，内置页面先加载 `resource://ladybird/l10n/l10n.js` |
| `patches/ladybird/0074-ohos-localize-engine-ui-text.patch` | 手写补丁。引擎层（LibWebView）拼给人看的文字在源头查表：右键「使用 … 搜索」、地址栏「粘贴并访问 / 粘贴并搜索」和未选搜索引擎时的建议、下载失败原因、外部链接打不开的提示、报告网站问题和崩溃报告里的字段名与提示。新增 `Libraries/LibWebView/OhosUIText.h`。下载页进行中的「大小 · 速度 · 剩余时间 · 连接数」逐段查表 |
| `patches/ladybird/0063-ohos-content-languages-follow-system.patch` | 网站语言跟随系统，见下文 |
| `patches/ladybird/0058-ohos-picker-replace.patch` | 保存下载失败的提示改为英文原文，显示时查表 |
| `CMakeLists.txt`（应用名） | `zh`、`zh_CN` 为「七星浏览器」，`zh_Hant`、`zh_TW`、`zh_HK`、`zh_MO` 为「七星瀏覽器」，其余为「Ladybird」 |
| `cmake/ohos-qt-frontend.cmake` | 构建时把两份翻译表和 `l10n.js` 拷到 `share/Lagom/ladybird/l10n/`，随资源清单进入安装包 |

## 选哪种语言

按系统语言列表的顺序，取第一个能匹配的语言：

- `zh-Hant`，或地区为 TW、HK、MO 的中文：繁体（明确写了 `zh-Hans` 的除外）；
- 其他中文（`zh-Hans`、`zh-CN`、`zh-SG`、`zh`）：简体；
- `en-*`：英文；
- 其他语言跳过，看列表里的下一项；都不匹配时用英文。

调试时可以用启动参数 `--ui-language=zh-Hant`（或 `zh-Hans`、`en`）覆盖系统语言。启动回执 `browser-probe.json` 会记录 `uiLanguage`（实际界面语言）、`uiTranslations`（读到的译文条数，0 表示没读到翻译表）、`systemUILanguages` 和 `systemLocale`。

## 网站语言跟随系统（0063）

- 鸿蒙给出的语言带文字子标签（`zh-Hans`、`zh-Hant`、`en-Latn-US`），很多网站只认其他浏览器常发的写法。`platform_preferred_languages()` 去掉地区已经隐含的文字子标签：`zh-Hans` → `zh-CN`，`zh-Hant` → `zh-TW`（系统地区为香港、澳门时为 `zh-HK`、`zh-MO`），`en-Latn-US` → `en-US`。
- 上游每次保存设置都会把当时的语言列表写进 `Settings.json`，之后就不再跟随系统。鸿蒙上只有用户自己选的列表（与系统默认不同）才保存，并标上 `languagesChosen`；更早版本留下的没有这个标记的列表会被忽略，重新跟随系统。

## 时区跟随系统（0075）

引擎里的 ICU 读不到鸿蒙的时区设置：系统没有 `/etc/localtime`，ICU 只能按缩写猜，会把中国的「CST」当成美国中部时间（`America/Chicago`），网页里的时间和历史记录的日期全部错位。

- 启动器（`probes/browser/main.cpp`）用 `OH_TimeService_GetTimeZone` 问系统，放进环境变量 `OH_LADYBIRD_TIME_ZONE`，启动回执记在 `systemTimeZone`。
- 子进程不继承环境变量，`BrowserProcessBridge.cpp` 随启动信封把时区交给 WebContent，`NativeServiceEntry.cpp` 再设回环境变量。
- `patches/ladybird/0075` 让 `LibUnicode` 先用这个时区，并设为 ICU 默认时区；没有或无法识别时仍走 ICU 原来的猜测。
- 运行中改系统时区不会立即生效，下次启动生效（上游的时区监听在鸿蒙上还没有实现）。

## 浏览器自己的页面

`l10n.js` 在每个内置页面最先加载，按 `navigator.languages` 选语言，同步读取 `resource://ladybird/l10n/<语言>.json`，翻译文本节点和 `title`、`placeholder`、`aria-label`、`alt`、`label` 属性，以及按钮型 `input` 的 `value`。页面脚本后来加入的内容由 `MutationObserver` 继续翻译。

- 网站标题、网址等用户内容不翻译：指向外部网址的链接、`code`、`pre`、可编辑区域和标了 `translate="no"` 的元素都会跳过。
- 模板里带 `%failed_host%` 这类占位符的句子按模式匹配，占位符原样保留。模式按翻译表里的先后顺序尝试，占位符能匹配任意文字，所以较窄的模式要排在前面（例如「%h% hours %m% minutes left」在「%n% minutes left」之前，`test-localization.py` 会检查）。页面自己拼接的几段文字用 `window.ladybirdTranslate()` 逐段翻译。
- 被行内元素拆开的半句可以译成空字符串，例如「The certificate of」→「」。
- 页面用 `Intl.DateTimeFormat([])`、`toLocaleTimeString([])` 等默认语言格式化日期、大小和语言名称。`l10n.js` 把这些默认语言换成页面语言，所以历史记录的日期、网站语言对话框里的语言名称（「中文（中国）」「中文（台灣）」）也会跟着变。

## 跟进上游

1. 删除旧的 `patches/ladybird/9000-ohos-ui-localization.patch`（它随时可以重新生成），按常规更新上游版本，应用其余补丁。
2. 列出还没有译文的界面文字：

   ```sh
   python3 scripts/l10n/extract-ui-strings.py <Ladybird 源码> --missing
   ```

   把需要翻译的条目加进 `l10n/zh-Hans.json`。不确定的可以先不加，界面上会显示英文。

   这个脚本不扫描引擎层。`Libraries/LibWebView` 里新出现的、会显示给人看的文字要手工查，用 `OhosUIText.h` 的函数包起来，改进 `0074`。`test-localization.py` 要求 `0074` 里的每句原文都有译文。
3. 生成繁体并检查两份翻译表：

   ```sh
   python3 scripts/l10n/make-zh-hant.py        # 需要 pip install opencc
   python3 scripts/l10n/catalog_checks.py
   ```

   `catalog_checks.py` 要求每条译文保留原文的占位符。AK 的 `{}`、`{N}` 格式串会在运行时解析，多出或缺少字段、写错大括号都会让浏览器断言退出；Qt 的 `%1` 和页面的 `%name%` 少了会丢失内容。中文需要调换语序时用 `{0}`、`{1}` 这样的位置参数。
4. 重新生成补丁：

   ```sh
   python3 scripts/l10n/mark-ui-strings.py <Ladybird 源码> --report --patch patches/ladybird/9000-ohos-ui-localization.patch
   ```

   `--report` 会列出有译文但没有改写的地方和原因：用作名称或数据库名、与宏在编译期拼接、在常量初始化里等。新增的条目都要看一眼。
5. 主机测试：`python3 scripts/l10n/test-localization.py`、`python3 scripts/test-picker-replace-58.py`。

自动标注只改写 UI/Qt 里翻译表有译文的字面量，并跳过以下几类：已经交给 Qt 翻译的（`tr()`）；用于比较、查找或作名称的；数据库名、GLib 键名，以及赋给 file、path、key 类变量的文字；编译期常量（具名常量改为在使用处查表）；与宏拼接的字面量。

## 已知限制

- 中文译文里的浏览器名称与桌面上的应用名一致，称「七星浏览器」「七星瀏覽器」（2026-12-01 第二轮起；之前保留英文「Ladybird」）。英文原文不变。
- 内置页面按网站语言列表翻译。用户在设置里把网站语言改成别的语言后，内置页面跟着网站语言走，原生界面仍跟随系统。
- 网络错误页里的错误原因（`%error_message%`）来自网络层。常见的十几条已有译文，外层的「Load failed: …」「Request finished with error: …」按句型翻译（`l10n.js` 对占位符里的内容也查表）；其余原因仍是英文。下载失败原因里的系统错误描述、服务器返回的状态短语也保持原样。
- 地址栏建议里内置页面的标题（「设置」「新标签页」等）来自 LibWebView 的英文列表（`WebUI.cpp`），由 `patches/ladybird/0071` 在 Qt 列表显示时查表翻译。历史记录里网站的标题不翻译。
- 私密窗口标题后缀「 (Private)」与产品名宏在编译期拼接，保持英文。
- 网页翻译菜单只在 macOS 上可用，鸿蒙上看不到，相关文字照样有译文。
