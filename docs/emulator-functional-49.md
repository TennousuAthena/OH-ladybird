# 最终签名双包在 API 26 二合一模拟器的功能回归

2026-11-26 在项目实例 `Ladybird_2in1_26` 实测。安装目标为回环序列号 `127.0.0.1:15285`。原件根目录 `build/emulator-functional-47/`，下文用相对路径引用。安装前重新计算完整 HAP SHA-256，与最终交付清单一致。

| 版本 | HAP SHA-256 |
| --- | --- |
| 普通 | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` |
| GPU | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` |

| 项目 | 2in1 模拟器 | HAD-W32 已归档结果 |
| --- | --- | --- |
| JIT 勾选、确认、重启、拒绝原因与设置恢复 | 双包通过。普通版 WebContent PID 4656 → 5120，GPU 版 31794 → 32304。两次重启均从 disabled 转为请求开启、实际关闭，READY 与设置页的权限原因一致。 | 最终双包首轮只证实默认关闭。普通版停于控件识别，GPU 版停于焦点校验。 |
| 自由窗口标题栏 | 双包通过。同一 PID、窗口完成最大化、还原、最小化、唤回。普通版 PID 4363／窗口 77，GPU 版 7147／窗口 82。 | 双包标题栏通过。媒体窗口是另一项，真机主回归两包均失败。 |
| 媒体窗口 | 本轮禁止播放，含真实播放的 window 全链未执行。 | 沿用持机者原件。 |
| 网页保持亮屏 | 双包均取得网页 sentinel，网页回报释放一次；申请时窗口的系统 SCREEN 锁仍为零。Home 后焦点转移，缺可见性回调及返回后重新申请。完整链失败。 | 最终双包 web-wake-lock 均失败。 |
| 内存告警后同文档、滚动与像素 | 双包通过这三项。普通 PID 6366／窗 145，GPU PID 7948／窗 147。投递 level 0 后均有新 cache trim 日志。两版返回原窗后文档随机 ID 不变、scrollY 均为 120 → 120，两种状态的屏幕像素均匹配。 | 双包有告警、起始像素和 scrollY=120。缺返回后的文档、位置与像素回执。 |
| 页面可见性 | 系统 Home 将焦点转给 PID 3422／窗 75。两版页面从头到尾均只报 visible，因此原 memory 专项的完整判定为失败。 | 原专项也缺 returned 回执。 |
| 同名下载、取消与选择 | 双包通过。每版两份实际下载的字节与本轮附件一致。系统选择器先取消，再打开应用 Downloads，选中本轮原件。两次页面 POST 均有 cancel=cancel、selected=match。 | 原轮建目录失败，缺网页和下载字节回执。 |
| 链接另存为 | 双包失败。实点上下文菜单 Save Link As 和系统 Save 后，浏览器下载列表显示 rename 错误，公共 Downloads 下两份指定文件实读均为 0 字节。 | 缺最终包另存为成功的字节回执。 |
| 定位、麦克风、相机、通知 | 双包定位回报 denied，麦克风查询为 denied，调用异常为 NotFoundError，相机为 NotSupportedError；均在网页通知提示上实点拒绝，回报 default-denied。包清单未声明相机、麦克风和两项定位权限。 | 原轮只取得四项未声明权限。 |
| GPU 中文输入 | 基础模式通过。三次 compositionend 依次为「哦」「你好」「我」，分属第一、第二、第一框；删除和重新切焦后值为「哦我」「你」。 | 最终普通版通过。最终 GPU 版首轮止于页面定位，缺组合事件回执。 |

## JIT 证据与恢复基线

设置截图 `49/settings.jpeg` 中有一行 JIT 控件。系统控件树 `49/settings-tree.json` 能读到弹窗标题，未暴露该复选框文字。窗口转储 `49/settings-windows.txt` 记录主窗口 97、焦点 Qt 弹窗 99，同属 PID 12217。采集器原先按主窗名称过滤，弹窗得到焦点后跳过截图。修复后同时校验焦点窗口 ID、所属 PID、模态类型与范围。OCR 还将标签中的“译”读成“單”；现用唯一的 JavaScript 编译行、同窗 JIT 状态和进程信息定位。风险确认仍须读出风险、可执行内存、签名权限、取消和唯一的确认按钮。

普通版原件在 `normal/jit5/`，GPU 版在 `gpu/jit4/`。各目录的 `off-clicks.json` 记录实点顺序、坐标及窗口，`jit-consent.jpeg` 为确认前画面，`confirmed.json` 为确认后保存及重启提示，`on/` 保留新 PID 的网页与 WebContent READY，`settings-requested.jpeg` 显示拒绝原因。两版原本都没有性能设置与实验设置文件。JIT 请求期间性能文件出现，恢复后报告确认执行重置、文件已不存在。实验设置文件在基线、覆盖安装后和恢复后三次读取均返回该路径不存在。因此本轮覆盖的是恢复“缺失”原态；有原文件的样本才适用逐字节比较。

主机可独立回放两份 JIT 原件：

~~~sh
for d in normal/jit5 gpu/jit4; do python3 scripts/libjs-jit-0052/accept.py replay --output "build/emulator-functional-47/$d" || exit 1; done
~~~

模拟器安装回执见 `identity.json` 与各版本 `install.log`。真机栏仅引用 [最终包交付记录](delivery-d8ecca134.md) 和 `build/acceptance-24-holder/live/functional/summary.json`。本轮操作全部定向模拟器。

## 返回后如何取样

后续在相同签名双包、同一二合一模拟器上分别验证了三种操作。每次最小化窗口和切换到另一标签，原文档均从 visible 变为 hidden，旧 sentinel 在清理前自动释放。唤回窗口或切回标签时，同一文档回到 visible，页面重新申请并取得新的 sentinel。Home 仅转移焦点的原轮始终报告 visible，缺返回后重新申请的回执。四轮补测在申请、离开、返回时都没有观测到归属该窗口的系统 SCREEN 锁，系统亮屏效果仍待真机验收。[逐轮事件与电源转储](emulator-functional-51.md)

两包各自的 `wake2/` 留有网页回执、窗口和电源锁表。按 readyKey 汇总生命周期事件，每轮各有一个 document-start 和一个 pageshow，均为 visible。Home 后能确认系统切换焦点，但这些事件不足以证明网页收到了隐藏和恢复通知。原生手柄计数探针还遇到动态库加载错误，不能据此判定手柄数为零。

两包的 `memory2/` 中，系统恢复原 PID 和窗口后，再由测试者点击页面中央。页面据此重新读出本页生成的文档 ID 与滚动位置，并切换测试色块。真实点击只驱动补充取样，没有伪造 visibilitychange。两份 `summary.json` 都保留完整专项的 `samePageRepaint=false` 与退出码 1。逐项复核可对照 `ready.jpeg`、`returned.jpeg`、两个阶段的随机 ID 页面回执、三级 PSS 和 cache trim 日志。窗口几何与标题按钮原件沿用各版 `window/`。

## 文件、权限与基础输入

原采集器使用的 `/storage/Users/currentUser/Download` 在此镜像不存在。宿主留存 `49/picker-paths.txt`，当轮 shell UID 为 2000。使用现有公共映射目录的单独试验取得 mkdir 成功回执，见 `gpu/files-alias.json`。最终选取的是用户通过网页两次下载后实际出现在系统选择器应用 Downloads 中的原件。选择器以宿主包名创建 1001 子窗，树中列表项隐藏扩展名，网页仍验证完整文件名、长度和逐字节内容。

两版的 `files-v6/` 各保留真实附件、编号副本、选择器原图与控件树、页面提交截图及 `summary.json`。普通版两个文件的 SHA-256 均为 `6b0d7fde81d19d6e10c026b9735340919a9486db2235a7d75337f7e234b8fd1d`，GPU 版均为 `770b84efc427a66c29d77d1b191fb6cb8be04b4d8671c258fd86c611494eb6ca`。传感器调用的异常名按实记录。通知项另有拒绝前后的窗口及网页回执。

GPU 中文输入的首轮截图能看到页面，完整 runId 被 OCR 误读。采集器可结合窗口内唯一回环地址、启动报告的完整 URL、runId 和 PID 校验页面。首次点击输入框后系统键盘取得焦点；窗口转储和首启树见 `gpu/ime3/screens/focus-lost-windows.txt`、`49/ime-setup-tree.json`。在系统页点击 Cancel 后，选择 Use Basic mode。普通键盘路径不需授权麦克风、联系人或账号。选择前后截图、拼音候选、网页原始事件和结果均在 `gpu/ime-basic/`。

另存为的独立原件位于各版 `save2/`。菜单截图、保存器控件树均可复核，附件 GET 返回 200。`after-save.jpeg` 可见错误前缀 `Unable to save downloaded file: rename: Per…`，`final-readback.txt` 和 `public-result.bin` 记录空文件；现有原件足以把故障定位在选择器确认后的文件落盘阶段，无法判定具体被拒绝的系统调用参数。

## 释放与主机回放

香港时间 01:26:03，宿主清单 8 个实例全部停止，15285 无监听，模拟器启动进程为空。关机前项目应用已停止，转发列表为空，两份浏览器设置均回到原来的缺失状态。本轮确认归属的两个公共空文件已移除；项目模拟器保留普通包、私有下载样本及键盘基础模式。见 `49/pre-stop.json`、`after.json`、`release.json`。

[精简回归证据包](evidence/emulator-functional-49.tar.gz) 含 498 份原件，包括全部结构化回执、文本日志和六张关键截图。包大小 1,759,210 字节，SHA-256 为 `80e53226a70a7cabe224d9eb0a5b67c4e119c20d57e4242deef3cd68bc455d97`，解压后可用 `shasum -a 256 -c SHA256SUMS` 逐项复核。

完整截图和全部 613 份原件保存在 `build/emulator-functional-47/emulator-functional-49-full.tar.gz`，SHA-256 为 `651bd7d7c9bd93f759e6c7c85dc371c2b6d0312defafde5d3a025e5960230feb`。逐帧复核和下面的双版 JIT 截图回放请使用完整包，需要本机 Python 依赖及 Swift OCR 工具链。

~~~sh
d=$(mktemp -d) && tar -xzf build/emulator-functional-47/emulator-functional-49-full.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 scripts/libjs-jit-0052/accept.py replay --output "$d/normal/jit5" && python3 scripts/libjs-jit-0052/accept.py replay --output "$d/gpu/jit4"
~~~
