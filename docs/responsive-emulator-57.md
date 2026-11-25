# 修订签名双包的模拟器密度、600 vp 和查找验收

本次在主机从安装回执、显示服务、同进程 loader、系统窗口表和截图回放。普通包 SHA-256 为 e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520，GPU 包为 96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957。两个实包均按文件重新计算 SHA-256，项目版本为 056f8c70091180f27384f4160f5351a4b7f10069。原件根目录为 build/verified-57-run。

| 实例 | 包 | 密度、Qt 与应用读取路径 | 600 vp 与查找 |
| --- | --- | --- | --- |
| 二合一 | 普通 | 显示屏 0，1.9 px/vp，DPR 1.9，逻辑像素/vp ≈ 1；PID 8727、窗口 104 | 600 vp 整窗实测 1140 px。页面 599 vp 的输入点击成立；查找命中前后切换及关闭未完成 |
| 二合一 | GPU | 显示屏 0，1.9 px/vp，DPR 1.9，逻辑像素/vp ≈ 1；PID 18573、窗口 141 | 600 vp 整窗实测 1140 px。最新查找轮页面 599 vp，网页输入框和查找字段均有点击；前后切换及关闭未完成 |
| 平板 | 普通 | 显示屏 0，2 px/vp，DPR 2，逻辑像素/vp 为 1；PID 2996、窗口 34 | 600 vp 换算 1200 px；未采窗口跨档或查找 |
| 平板 | GPU | 显示屏 0，2 px/vp，DPR 2，逻辑像素/vp 为 1；PID 3297、窗口 38 | 600 vp 换算 1200 px；未采窗口跨档或查找 |
| 手机 | 普通 | 显示屏 0，3.5 px/vp，项目 PID 3198、焦点窗口 29 | 仅显示能力提示；浏览器工具栏、网页和查找栏均不适用 |
| 手机 | GPU | 显示屏 0，3.5 px/vp，项目 PID 3412、焦点窗口 33 | 同一能力提示；浏览器工具栏、网页和查找栏均不适用 |

手机两包分别核对 phone/{normal,gpu}/density/ 下的 capture.json、display.txt、windows.txt、loader.json 和同包 initial.jpeg。屏幕为 1320×2856；两个 loader 均报告 native child processes unsupported，截图均说明无法打开网页。3.5 是系统显示服务的实测值。这里没有可供验证的浏览器 DPR 或运行时逻辑像素/vp。600×3.5＝2100 物理像素仅为单位换算。

## 最后构建的判定

截至已释放的 last 轮，未发现需要纳入最后一次构建的响应式产品修复。两包的查找操作都在输入法预编辑阶段中止，尚待持有者补齐数字查询的实点链。当前判定适用于表中两个 SHA。

| 二合一实际切宽 | 普通包 | GPU 包 |
| --- | --- | --- |
| 项目 PID / 窗口 ID | 5634 / 94 | 8106 / 97 |
| 同窗缩放，整窗物理宽 → 页面整数宽 | 1138 px → 592，1151 px → 599 | 1138 px → 592，1151 px → 599 |
| 页面 599 时查找栏 | 字段、上一个、下一个、关闭均同行 | 四个控件均同行 |
| 输入与退出 | 点击查找字段后出现中文候选，未取得三处匹配；已恢复窗口 | 同左 |

两包的 last/{normal,gpu}/find 原件中，probe 屏幕坐标均为 (125,1524)，页面回报可信点击 (62,682) CSS px，落在 [12,665,159,37] 输入框内。narrow-mark 原图及前后窗口表绑定同一项目窗口；narrow-boxes.json 中字段纵向 284–313 px，上、下按钮 285–310 px。narrow-typed 原图与 OCR 均显示预编辑 bir'ch 及中文候选。actions.json 中没有对上一个、下一个、关闭的实点。592 页面帧拍于开启查找之前，不能证明此宽度的查找栏布局。

三个宽度分别取自系统窗口表的整窗物理矩形、0044 传给 ToolbarMetrics 的原生 m_content_view->width() 和页面打印的整数 innerWidth。原生判断使用严格小于 600 × logicalPixelsPerVp。以原生内容宽 600 为例，按本轮 DPR 乘积 1139.9999999999998 截断为 1139，再折回并取整数可得到页面 599。该情形按源码应同行。现场回执没有直接记录该帧的原生内容宽；1151 是整窗像素，不能用来反推内容宽恰为 600。

持有者只需用同包、同窗复跑 592/608 两侧，查询数字 74063，页面恰有三处。保留窗口原图、控件边界、逐次点击、命中加一再减一和关闭回执。共享交接文件为 build/tablet-appearance-coordination/to-avicenna-57-retry.md。采集命令为 python3 build/verified-57-run/find-only.py normal gpu，主机回放为 python3 scripts/responsive-56/find.py find-replay 本轮目录。逐包原件指纹见 docs/evidence/responsive-emulator-57.sha256。

## #59 主机单元测试

2026-11-26 在 Qt 6.12.0 offscreen 平台编译并运行。每组固定一个 ratio（Qt 逻辑像素/vp），对同一组控件实际切宽。工具栏取 contentsRect 宽度，整窗另留左右各 8 个逻辑像素；查找栏取内容视图宽度，父窗口固定为 1450。表中为两个生产布局入口的实际逻辑宽度。

| ratio | 紧凑工具栏、查找分行 | 等号：完整工具栏、查找同行 | 等号以上：完整工具栏、查找同行 |
| --- | ---: | ---: | ---: |
| 0.5 | 299 | 300 | 301 |
| 1.5 | 899 | 900 | 901 |
| 2.0 | 1199 | 1200 | 1201 |

九组均通过。工具栏检查折叠菜单和前进、刷新按钮的可见性。查找栏检查输入区与四个按钮的实际分行或同行、左右次序、边界和中心命中对象。等号落在完整工具栏、查找同行一侧。独立临时副本分别把生产判断改为小于等于、去掉 ratio 乘数，两次均在 ratio 0.5、宽 300 的等号样本拒收。

**地址栏可证的范围。** 生产 update_field_panel 放置收起态面板，夹具中承担编辑的是 QLineEdit。九组的编辑框高度均为 23 Qt 逻辑像素，矩形在占位区内且不与可见导航按钮相交。每组从窗口坐标点击左右端内一像素、上沿和下沿中央，共 36 次均命中编辑框并获焦。上、下沿各向外一像素的 18 次均未命中编辑框或使其获焦。这里没有运行完整 LocationEdit 的内嵌站点信息、翻译等按钮，实际地址栏全控件是否具备 48 vp 可点击高度仍未验证。0042 中的按钮目标尺寸不能当作地址栏热区高度。

固定上游 UI/Qt/WindowToolbar.cpp 的 WindowToolbar::eventFilter 在展开态处理面板外点击，并在移动、缩放时刷新面板几何。UI/Qt/LocationEdit.cpp 的 LocationEdit::eventFilter 处理弹层与子按钮悬停时的焦点策略。在这两条生产路径未发现将编辑框上下外沿点击转发给编辑框的命中代理。上述上下沿结果只来自离屏夹具。

**复跑与来源。** 在仓库根目录运行 `python3 scripts/responsive-56/test_geometry.py`。脚本从 d8ecca134 的两份源文件顺序应用仓库相关补丁，编译原函数体 WindowToolbar::update_ohos_layout、size_navigation_buttons、update_field_panel、FindInPageWidget::reposition 及其查找栏构造布局，包含当前 OhosToolbarMetrics.h；注入密度和窗口依赖。既有 settings-geometry 独立重编并通过 1/1，覆盖设置对话框及少数策略值。正常原件在 build/responsive-59-host.log，设置测试在 build/responsive-59-settings/Testing/Temporary/LastTest.log。数字查找留给最终双包。

**另外观察到的动态切换。** 在已显示夹具上同时将 ratio 从 0.5 切到 1.5、将内容宽改为 899，只调用一次生产 reposition 后，查找栏高为 110、布局 sizeHint 高为 158，上一个按钮底部超出栏边界。原件在 build/responsive-59-diagnostic.log。正式九组各自在固定 ratio 下完成显示布局，再逐宽采样。生产 showEvent 和开场动画还会调用 reposition；单次调用的记录不足以判定实包切换密度后的最终画面。

## 首轮失败与重采条件

1. owner.py 使用“设备名-包名-时间戳”作为启动 ID。冻结源码 probes/browser/main.cpp 在解析 --diagnostic-run-id 时要求恰好 32 位小写十六进制。二合一普通包 density.log 停在 PID 断言。两包 matrix/before-windows.txt 的焦点均为 browser0（PID 6455、窗口 86），首轮没有采到项目窗口尺寸。此前同一包在另一专项得到的 DPR 单列为补充证据。
2. GPU 与平板首轮密度补启动使用合法 UUID，但当时的命令显式传入 about:blank。冻结 loader 对外部传入的初始 URL 要求有主机名的 HTTP(S)，在第 343–347 行拒绝此参数；省略 URL 参数时允许内部默认值。aa 的启动成功回执只证实系统接收了 ability 启动请求。
3. 密度重采使用 uuid.uuid4().hex，等待当前项目 PID 与本轮 loader 的 diagnosticRunId 一致，沿用包安装核验；查找使用同一页面的已转发本地 HTTP URL。主机核对应用同 PID 密度日志、显示屏 ID 与系统密度，再与 Qt DPR 配对。五档报告保留达不到目标时的实际窗口；跨断点须有页面实宽和宽窄查找栏的实际控件、点击及命中变化。

## 二合一与平板复核

同一显示屏、同一项目 PID 的 reason=ok 日志与系统值吻合，结合冻结实现中该日志在平台接口分派及系统密度读取成功后才产生，可证这两个实例走到了真实插件与显示服务。二合一 density≈DPR≈1.9，平板 density=DPR=2，两者每 vp 的 Qt 逻辑像素数都约为 1。即便观察到 600 附近变排，这两组样本也不能单独鉴别布局采用 vp 还是直接采用 Qt 逻辑像素。要用行为区分两种算法，需要 density/DPR 明显偏离 1 的条件，以及同窗实际切宽和控件回执。

二合一普通包 extra/normal/density/loader.json 读在窗口字段产生前，因此原采集程序退出 1。系统显示记录、应用密度日志、窗口表和随后 extra/normal/matrix/1280x800-loader.json 属于同一轮 0190526e075f4528a2676867d75c817b、同一 PID 和窗口。应用日志为 reason=ok、densityPixels=1.89999998、dpr=1.8999999999999997、logicalPixelsPerVp=0.99999998745165386。GPU 包 extra/gpu/density 有完整同轮原件，数值相同。平板两包的配对原件在 tablet-final/{normal,gpu}/density。各指标独立于首轮脚本的退出码。

二合一两包各自回放 extra/{normal,gpu}/matrix，五档 360×780、600×900、840×950、1280×800、1500×950 vp 和横屏 780×360 vp 全部与请求尺寸相符。每档核对窗口表、Qt 原件和截图；两包均恢复原窗口与 2280×1710 px 矩形。600×900 档物理矩形为 1140×1710 px。

## 查找专项的证据边界

- 普通包 extra/normal/find 在首次缩放后显示 VIEW56 592；再次缩放后显示 VIEW56 599 × 1.9000，窗口宽 1151 px。项目窗口物理点击 (125,1524)，页面收到可信点击 (62,682) CSS px，位于事件时实际输入框 [12,665,159,37] 内。actions.json 另记录 Ctrl+F，但 narrow-mark.jpeg 当时仍显示恢复提示。稍后的 narrow-annotate.jpeg 在 599 页面 vp 同屏显示查找输入文字（纵向 284–313 px）和 Aa（285–314 px），两者同行。该附图缺配对窗口表，不能据此推导原生查找控件的完整几何或 Qt 的实际切换宽度。标注文件晚于超时；本轮没有上一个、下一个或关闭的实点记录，也没有 601 vp 回执。
- GPU 包 extra/gpu/find 的 narrow-trial-0.jpeg 仅识别到窗口外时钟和日期；窗口表仍指向 PID 18573、窗口 141。查找流程在读取 VIEW56 时退出，末次窗口表显示原矩形已恢复。单张原图不足以定位 GPU 绘制故障。
- 此处为早轮记录。采集器在同一窗口保存连续等帧原件，确认 VIEW56 及可见查找控件后再接收本轮标注。真实窄侧若仍表现为同行，保留原图与失败回执。主机离线回放命令为 python3 scripts/responsive-56/find.py find-replay 本轮目录。
