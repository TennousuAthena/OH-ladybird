# 公共目标另存与同名碰撞实测

旧普通包两次收到 rename 的 EACCES。修订普通包和 GPU 包均已通过首次另存、公共文件回读及暂存清理检查。普通包最终复测中，用户确认 Replace，选择器返回同一非空 URI，浏览器提示保存失败，原文件内容和 inode 均保留。GPU 包对同一非空 URI 的处理仍缺实测。两包均有另一种实测结果：显式点选已有列表行后，选择器返回无扩展名的新路径，原 .txt 保留，新文件保存成功。

## #54 旧普通包

在 API 26 二合一模拟器用旧普通 HAP（SHA-256 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`）两次长按附件链接、选择 Save Link As 并在系统选择器确认。两次 about:downloads 都显示完整错误 `Unable to save downloaded file: rename: Permission denied (errno=13)`。HTTP 附件返回 200，公共文件预期 22 字节，两次实读均为 0。

首轮 picker 实际返回 `file://docs/storage/Users/currentUser/Download/ladybird-3e9e6e9cf038.txt`。应用目标路径就是该 URI 的路径部分。暂停 HTTP 响应尾部后，宿主在对应的公共下载目录同时读到空目标及已写入 1 字节的临时源 `ladybird-3e9e6e9cf038.txt.1.a845f72d-54ed-4bfb-943d-57784f9452f3.download`。通过 DevEco 应用调试入口在该轮实际 RequestServer（getpid=5852）打开同一目标，先 O_WRONLY 后 O_RDONLY，均取得 fd 35，均成功 close。两次均未使用创建、截断或写数据操作。额外 errno 符号查询无法解析，两次成功返回和下载页失败 errno 分别有原件。保存瞬间的 rename 调用 PID 未做系统调用追踪。

第二轮目标为 `ladybird-1e9dbad9d5bc.txt`；同目录源是 `ladybird-1e9dbad9d5bc.txt.1.35616f57-170c-4b60-8721-4d35885bd1b9.download`。在目标和源同时存在时，shell 从公共别名 `/storage/media/100/local/files/Docs/Download/` 对两个文件分别取 stat/statfs，st_dev 同为 0，fsid 同为 `275c2e88d442186c`，inode 分别为 2305843009214109416 和 2305843009214109446。进程 mountinfo 中两条应用路径都位于 /storage/Users/currentUser 的 sharefs 挂载（0:42）。文件操作证据支持同目录替换遭拒，且允许持有该授权的进程直接打开公共目标。

两次空文件均已按本轮 token 和哈希核对后移除，调试服务文件和自建转发已清除。02:01:05（香港时间）模拟器已关闭。[独立原件包](evidence/emulator-functional-54.tar.gz) 共 475,974 字节，SHA-256 为 `4885a520062578e55bdbb5343498acab2c95c0770d7e5b2d035a291db60388ec`。共享工作区交接副本位于 `build/files-49-handoff/gauss-54.md`。

在仓库根目录执行以下命令，最后一步应报告旧包预期 22 字节、实读 0 字节并以状态 1 返回。修订双包须逐包重新安装、记录 HAP 摘要和 picker 回执；只有从授权公共目标回读的文件逐字节等于本轮附件才可通过。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-functional-54.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 scripts/verify-public-save.py "$d/save4"
~~~

## #57 修订双包的同名另存

Avicenna 在 API 26 二合一模拟器执行，主机离线核对。修订为 `056f8c70091180f27384f4160f5351a4b7f10069`。原件根为 `build/verified-57-run`，签名包摘要见各版 `identity.json`。#54 旧包两次使用不同文件名，均未覆盖同名碰撞。

| 签名包 SHA-256 | 首轮实际结果 |
| --- | --- |
| 普通 `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520` | 轮次 `9ab12479c70c` 的采集报 `[E005101] Invalid bundle name: moe.kiwi.ladybird`。动作列表为空，缺选择器回调和公共文件，产品保存未得到验证。原件为 `2in1/normal/save.log`、`normal/save/summary.json`。 |
| GPU `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` | 轮次 `b0f8dc2752e3` 的回调指向同名 .txt，附件请求 HTTP 200。公共目标从 0 变为 22 字节，inode 始终为 2305843009214109436。设备和主机回读的 SHA-256 均为 `dd4dc435b84f0f60590a2b0b7681c13e340561dabf2301eec21a87572e5c482e`，与附件逐字节一致。 |

GPU 首轮的公共保存已通过 `python3 scripts/verify-public-save.py build/verified-57-run/gpu/save`。公共目录完成清单仅有本轮目标。扩展检查在私有目录清单处返回 1：传输中看到了本轮 .download，但递归 find 还碰到权限拒绝，完成清单也没有 LBDONE。此轮无法凭该清单确认全部私有残件已清除。原件分别为 `gpu/save/{both-pending,stat-final,pending-private,completed-private,completed-public}.txt` 和 `2in1/gpu/verify-save.log`。

### 独立重试

普通包在 `extra/normal/save` 重试，轮次 `eb25d1bec2aa`，UI PID 3026。所选目标从 0 增至 22 字节，inode 2305843009214109448。公共回读与附件一致，SHA-256 为 `e16715ffe8c0bbe5f19113e3e5da61d8b47da2318e8b1f8a3b6f73660830642d`。传输中，应用 temp 顶层有一个本轮 .download；完成后，私有顶层清单仅含成功哨兵，公共顶层仅含本轮目标与成功哨兵。这两次顶层枚举均成功。

普通包第一组同名实验 `extra/normal/duplicate` 使用独立 token `c192c0bd4162`，UI PID 3477。A 的独立回调返回建议名，暂停时 0 字节，完成时同一 inode 2305843009214109473 的 24 字节与 A 相同，SHA-256 为 `9bd10fa6cf2c33e52b08a6b268dde993f40f8a4d1c30c0de8d7c3b78cd74d24b`。B 开始前已复读 A 的原值。窗 81 登记了 B 的长按；此后 menu.jpeg 仍显示 Get sample，未出现 Save Link As，动作记录也没有第二个 menu。此次 B 未进入选择器，无保存错误或 errno 可归因，C 未执行。

GPU 包在 `extra/gpu/save` 重试，轮次 `08b367c70866`，UI PID 12045。公共目标从 0 增至 22 字节，inode 2305843009214110299，附件与公共回读 SHA-256 均为 `630793946df5b7c4eee5943f368c86c26efb1eb7e8efd661f8cad18b7366b528`。和普通包一样，私有顶层传输中有且仅有一份本轮暂存，完成后没有本轮条目，公共顶层仅有授权目标。

### GPU 同名实验

原件为 `extra/gpu/duplicate`，token `b0a023a92b41`。下表两个文件名共享此前缀 `ladybird-b0a023a92b41`。

| 操作 | 窗口与选择器回执 | 公共文件回读 |
| --- | --- | --- |
| A 首存 | UI PID 12579，03:13:51 返回带 .txt 的路径 | inode 2305843009214110354 从 0 增至 24 字节，与 A 逐字节相同。 |
| B 连续同名 | 窗 114 的截图和动作记录有第二次菜单点击。随后的 b-save 与 b-error-ui 仍聚焦浏览器窗 114，没有系统保存按钮的点击或该阶段的回调。b-error.txt 为采集器 AssertionError()。 | B 前及 C 前都回读到同一份 A。此次没有来自产品的保存 errno。 |
| C 显式点选 A | B 后重新校验 UI PID 13756。窗 125 的文件列表行实点 (1046,736)，随后点击保存。03:14:55 的独立回调返回无扩展名路径。 | 暂停时新 inode 2305843009214110355 为空，完成后 24 字节与 C 一致。带 .txt 的 A 在这两次回读中内容及 inode 均保持。下载详情显示 Completed 24 bytes。 |

A 的 SHA-256 为 `a4804ce0bcaecbda43a124850285692f594073abef7d900487f5cf3d32387318`，C 为 `3f0e1a9813a37516e350ddb816fd66568d44630d413b6afb312e6d61ad5a41f2`。GPU 的 duplicate 采集进程退出 0，但中间 B 的错误已经写入原件，不能据此将三步全部计为通过。再次检验同一非空目标时，可由唯一操作者先创建无扩展名的 A，或在点选 A 后显式补全 .txt 并留存输入框和确认窗。只有实际回调与 A 的完整 URI 相同，才能判断浏览器如何处理该非空目标。

[主机复核原件](evidence/emulator-public-save-57.tar.gz) 包含两包身份、日志、回调、公共与私有顶层清单、二进制回读和碰撞界面。归档 SHA-256 为 `a967612b67fc8cc6b26359e705c749773776912666ac3e911df28954ca14cde1`。在仓库根执行以下命令可独立复算双包公共保存及 GPU C 的新旧文件：

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-public-save-57.tar.gz -C "$d" &&
python3 scripts/verify-public-save.py "$d/extra/normal/save" &&
python3 scripts/verify-public-save.py "$d/extra/gpu/save" &&
(cd "$d/extra/gpu/duplicate" && cmp a-expected.bin c-pending-1.bin &&
 cmp a-expected.bin c-after-1.bin && cmp c-expected.bin c-after-0.bin)
~~~

### 最后一轮碰撞复测

原件根为 `build/verified-57-run/last`，两版安装回执和包摘要与前述修订一致。普通包使用同一 token `259a7add8dfb`、同一 HTTP 附件地址，A、B、C 各返回 HTTP 200，三次操作分别使用重新核验的 UI 进程。每份载荷都是 24 字节，末尾轮次字母不同。公共目录的本轮基线为空。

| 普通包操作 | 系统选择器与产品结果（香港时间） | 主机逐字节复核 |
| --- | --- | --- |
| A 首存 | 03:20:41，PID 3024，回调为 `file://docs/storage/Users/currentUser/Download/ladybird-259a7add8dfb.txt`。 | inode `2305843009214109449` 从 0 增至 24 字节，内容等于 A。 |
| B 再次接受同名建议 | PID 3515。系统提示文件已存在，操作者在窗 82 点击 Replace。03:21:35 的独立回调与 A 的完整 URI 相同。下载面板显示 `Failed`，错误可见至 `Unable to save downloaded file: copy to picke…`。 | 进入选择器前、确认 Replace 前、回调后传输暂停时、最终回读，四份均与 A 相同，inode 始终为 `2305843009214109449`。终态仅有原 .txt，没有写入 B 或另增本轮公共文件。 |
| C 显式点选原文件 | PID 4365。在系统窗 89 的列表坐标 (1044,736) 点选 A，再点保存。03:22:29 返回 `file://docs/storage/Users/currentUser/Download/ladybird-259a7add8dfb`，无 .txt；下载详情显示 Completed 24 bytes。 | 新 inode `2305843009214109773` 从 0 增至 24 字节，内容等于 C。原 .txt 在 C 开始前、暂停时及结束后均保持 A 的内容和 inode。 |

B 证明选择器确认替换后仍可返回保有原内容的非空目标，普通包拒绝了这次写入。错误末尾已被面板截断；最后的下载详情属于后续 C 会话，故 B 的设备端 errno 未取得。GPU 最后一轮在主机解析 `duplicate.py` 第 5 行时即遇到 `SyntaxError`，退出码 1，未执行碰撞动作或产生该轮回调。GPU 首存和点选后另存无扩展名目标的证据见前一轮。

Avicenna 的 `pre-stop.json` 记录应用 PID 为空、转发列表为空。2026-11-26 03:24:13（香港时间）的 `release.json` 记录清单中 8 个实例全部停止，手机、平板和二合一的监听列表以及启动器列表均为空。释放回执不包含公共文件清理明细。

[最后一轮证据小包](evidence/emulator-public-save-57-last.tar.gz) 含 49 份原件，417,979 字节，SHA-256 为 `9d3d430279687c42d6947d6ad2730ecd3a653704be1e9dc3a955a41f85c9817e`。可在仓库根离线复核：

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-public-save-57-last.tar.gz -C "$d" &&
(cd "$d/normal/duplicate" &&
 for sample in a-after-0 b-before-0 b-before-confirm-0 b-pending-0 b-after-0 c-before-0 c-pending-1 c-after-1; do
   cmp a-expected.bin "$sample.bin" || exit 1
 done && cmp c-expected.bin c-after-0.bin && test ! -s c-pending-0.bin)
~~~

### 同名操作与判据

每包单独生成一个随机文件名。先回读公共 Download 目录，确认没有带该轮标记的条目。三次响应都建议同一个附件名，正文分别包含轮次 A、B、C，预先保存三份附件和 SHA-256。

| 操作 | 选择器中的实际动作 | 判定所需的原件 |
| --- | --- | --- |
| A 首次另存 | 接受建议文件名 | 记录完整返回 URI。在 HTTP 响应尾部仍暂停时读取公共路径的存在性、大小和 inode；完成后回读文件并与 A 逐字节比较。 |
| B 连续同名另存 | 再次打开同一建议名，直接保存，记录重名提示和所点选项 | 独立记录第二次回调，即使 URI 与 A 相同。对照 A 原路径和 B 实际授权路径的前后哈希、inode 与目录新增项，区分自动改名、沿用原路径及拒绝。 |
| C 显式选择已有文件 | 在列表中实点 A 创建的非空文件，保留含完整文件名的控件树、点击位置、选择结果和确认框 | 比较选择前、回调后暂停传输时、完成或报错后三次回读，判别选择器是否先截断或重建，以及浏览器最终写入了哪份内容。若拒绝，保存下载详情截图和完整错误原文，errno 按实际暴露值记录。 |

每步绑定 HAP SHA-256、当前 UI PID、附件哈希和单次 picker 回调。若系统在确认前拦截而没有返回 URI，记录拦截界面。若回调时目标已为空，记录当时的大小与 inode，保留进入选择器之前的非空原件。公共路径按本轮回调定位，自动改名由 URI 和目录实读共同确认。每步结束都检查本轮公共及应用临时残片，三步完成后才核对并移除本轮自建目标。若 A 未产生非空文件，C 使用另行记录内容和哈希的本轮自建非空文件，或列为未测。

## #58 冻结源码边界（待最终包实测）

核对对象为正式构建的隔离检出 `build/release58.WJ3dbzYU/checkout`，修订 `4d7ca76` 纳入主线 `4cc48ef` 的 0058。以下行号取自该检出的 `.local/src/ladybird-release.0dnkH6`。已与上游基线 `d8ecca134` 和 0004、0049、0057 的改动对照。本节是源码核对；前文普通包点 Replace 后拒写的实测属于 0057。

| 边界及来源 | 冻结版实际执行路径 | 对 #58 的影响 |
| --- | --- | --- |
| 私有暂存写描述符关闭失败，上游下载器共用 | `FileDownloader.cpp:1233` 在选择提交分支前执行 `active->file = nullptr`。拥有描述符的 `LibCore/File.h:109` 析构时调用 `File.cpp:64` 的 close；EINTR 会重试，其他错误会触发 VERIFY。暂停和丢弃也使用同一关闭机制。 | 若完成时**这里**晚报错，下载进程可因断言终止，暂存可能残留，也无法经正常失败分支展示中文原因。此时尚未备份或写入所选非空文件。另有一个不同的关闭点：非空分支用 Core::File 重新只读打开私有暂存，读描述符在离开作用域时也会析构；若此时断言，公共写入或恢复可能已完成，界面状态可能尚未更新。 |
| 选择时已存在的空文件，沿用 0057 | `OhosPickerReplace.h:90` 的 capture 对零长度目标直接返回，保留的 original fd 为空。完成时走 `FileDownloader.cpp:1199` 的 `copy_to_picker_file`；0057 到这时才打开、锁定并复核当前路径的单链接空普通文件。 | 选择后、完成前若换入另一个合格的空 inode，写入可能落在替入文件；若此时路径已缺失，可能独占新建。这里没有从选择瞬间延续的 inode 保证。选择时**非空且成功取得授权**的目标持有原读 fd，0058 在备份前、写入前核对路径与所选版本，并核对写 fd 身份（`OhosPickerReplace.h:203、238、240`）。两条路径的保护范围不同。 |
| 私有暂存写错后的 Paused，沿用上游可续传行为 | `FileDownloader.cpp:1077、1398` 对可续传任务先暂停，再保存完整错误正文并通知界面；不可续传则进入 Failed。Qt 工具栏对 Paused 继续使用右侧省略的标签，并设有完整 tooltip（`WindowToolbar.cpp:991、1006`）。下载详情保留正文，但仅 Failed 的样式允许换行（`downloads.html:66、88、265`）。 | 可续传的暂存写错仍可能在窄窗口被截显，发生在公共提交之前。0058 非空替换中的备份、写入或恢复错误直接走 `fail_download`，进入 Failed；恢复失败的备份位置走该状态的完整正文路径。实际界面显示仍待最终包验证。 |
| StandardPaths 查询失败，断言来自 OHOS 0004 | `LibCore/StandardPaths.cpp:31` 对 API 返回码、路径长度范围和绝对路径首字符使用 VERIFY。0049 已使用 TempDir，0057 将 picker 暂存固定在私有目录；冻结版入口在 `FileDownloader.cpp:993`。0058 为非空原件新增一次 FilesDir 查询（`FileDownloader.cpp:1246`）。 | TempDir 异常可在选择目标身份采集前终止进程；FilesDir 异常可在私有暂存目录项已移除、尚未备份和写入公共目标时终止进程。两者都会中断保存，并绕过 0058 的中文失败提示。FilesDir 正常返回后，打开目录、创建或同步备份失败才进入可报告错误的路径。 |

**验证范围。** 主机 `test-picker-replace-58.py` 的 late-close 只对所选公共 inode 的只写描述符注入 EIO，另有非空目标变更、换名及备份和恢复失败用例。上述测试未覆盖 Core::File 暂存析构、picker 选中空文件后换入另一空 inode、可续传暂存错误的实际 Paused 界面，或 OHOS 目录 API 失败。现有模拟器回执也没有注入这四种情形。最终普通/GPU 包的同 URI 非空替换、公共回读、实际失败正文与 hilog 均待实测；未触发的故障项继续保留为源码边界。
## #62 最终包首轮采集（2026-11-26）

主机对两个签名 HAP 执行 `shasum -a 256`，结果均与 `build/verified-59-035018/{normal,gpu}/identity.json` 对应。冻结修订为 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。普通包安装回执指向同一 HAP。

| 最终签名包 SHA-256 | A 新建 | B 同名 Replace | C 选中原件 |
| --- | --- | --- | --- |
| normal `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 未取得 A 回读 | 入场目录为空，未取得 Replace 点击 | 入场原件为空，未执行文件行选择 |
| GPU `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 待原件 | 待原件 | 待原件，须与本包 A/B 回调同 URI |

普通包原件在 `build/verified-59-035018/normal/duplicate`，run 为 `feda0e1b4283`。A 的 `ready3.json` 有 Get sample，关闭弹窗后 `context-a-0.json` 只识别到系统时钟与日期，动作表没有 A 长按。B 的 `b-before.json` 为空；唯一附件响应属于 B（24 字节），Save 后焦点回到窗口 75，采样时公共原名为零字节。C 的 `c-before.json` 仍为同一空 inode `2305843009214109469`，未达到选择非空原件的前提。此轮三阶段均无独立 URI 闭环，无法判定另名或暂存与备份清理；尚无产品 Replace 成败结论。

## #63 最终签名包的公共文件逐次读回

普通包使用 normal/retry61/duplicate，GPU 使用 gpu/duplicate，均在 build/verified-59-035018 下。每个包用独立测试名。A 新建，B 保留同名并确认覆盖，C 在选择器列表中点选已有文件并确认覆盖。两包均写回各自 A 创建的 inode。

**normal**　签名 HAP SHA-256 `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc`

| 载荷 | picker 回调 URI | inode | 字节 | 公共文件 SHA-256 |
| --- | --- | --- | ---: | --- |
| A | `file://docs/storage/Users/currentUser/Download/ladybird-a51157cdd311` | 2305843009214110562 | 24 | `14049fd4f6be0cd0139f4801fef3717bd3ca7cf4cbd401577d71973dc60e961f` |
| B | `file://docs/storage/Users/currentUser/Download/ladybird-a51157cdd311` | 2305843009214110562 | 24 | `e2800eb47ce82409cc3dee19ad3fd5d4e954db4f97551294d860f8a334a990f4` |
| C | `file://docs/storage/Users/currentUser/Download/ladybird-a51157cdd311` | 2305843009214110562 | 24 | `712c5073ca3afc321a091c5b2313e12181cde57958636b59dbde00763ad40bfc` |

B 的系统弹窗显示 “ladybird-a51157cdd311” already exists. / Replace it?，窗口 159 实点按钮 **Replace** [1740, 1036]。C 在窗口 166 点选文件行 **ladybird-a51157cdd311** [1045, 736]，随后点 Save、Replace [1740, 1036]，回调见 C 行。

**gpu**　签名 HAP SHA-256 `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81`

| 载荷 | picker 回调 URI | inode | 字节 | 公共文件 SHA-256 |
| --- | --- | --- | ---: | --- |
| A | `file://docs/storage/Users/currentUser/Download/ladybird-3d67dbc8f915` | 2305843009214110479 | 24 | `ec71091a9224af532d9ef960d25a71894cb2bdb90aeedb08c9e2801d7b0a5039` |
| B | `file://docs/storage/Users/currentUser/Download/ladybird-3d67dbc8f915` | 2305843009214110479 | 24 | `db85fb64a0e9971400e2f91ef5936b60362e3807898cf0d2519e882e526470d4` |
| C | `file://docs/storage/Users/currentUser/Download/ladybird-3d67dbc8f915` | 2305843009214110479 | 24 | `447f1ad219ff376da3bfae9b607c784e4a381b6b2f5c07810df7791991e5a9aa` |

B 的系统弹窗显示 “ladybird-3d67dbc8f915” already exists. / Replace it?，窗口 119 实点按钮 **Replace** [1740, 1036]。C 在窗口 126 点选文件行 **ladybird-3d67dbc8f915** [1043, 736]，随后点 Save、Replace [1740, 1036]，回调见 C 行。

**原件与复算。** 每个阶段的 HTTP 记录见 attachment-responses.jsonl。主机逐字节比较阶段 expected.bin 与 after 快照引用的公共文件，再将 SHA-256 与 HTTP 记录和设备采集值核对。两目录分别执行 python3 build/emulator-functional-55/duplicate.py --replay <原件目录> 均通过；每包三个阶段的启动标识和 URL 各自不同。B/C 入场字节分别等于上一阶段 A/B。确认层见 b-confirm.jpeg、b-confirm-tree.json，文件行见 select-existing.jpeg、select-existing-tree.json，动作见 summary.json。

**清理范围。** 两包每阶段完成时，公共 Download 的同 token 条目都只有表中一个 24 字节文件，未见同 token 的另名、.download 或空文件。duplicate-restored.json 另记录两份 C 目标按表中 SHA 核对后移除。公共快照仅登记含 token 的名字，不能据此排除目录内全部无关或无 token 的条目。普通 retry61 三阶段各有 before-private.json 和 after-private.json，应用 temp 与 files 的六次采样均 RC=0、匹配集为空（筛选 token 或 Ladybird-Recovery-），覆盖成功路径的备份与同 token 暂存清理。GPU 本次 duplicate 缺同阶段的私有目录采样，app files/Ladybird-Recovery-* 与私有暂存清理在该轮未采；同包独立重跑结果见下节。独立 save 用例的不同 token 仅作该用例证据。

**错误界面。** 六次成功保存没有触发中文下载错误面板。最终两包缺少失败正文截图，中文原因、恢复失败时的备份位置仅有源码及主机离线故障用例支持。

### #63 离线证据包

[最终双包公共保存原件](evidence/emulator-public-save-63.tar.gz) 共 1,355,282 字节，含 109 份原件、逐文件校验清单及复算脚本。归档保留普通 retry61 和 GPU 各自的安装身份、三阶段期望及读回字节、HTTP 响应记录、picker 回调，以及 B 确认、C 选取与确认的原图、窗口和控件树。另含公共测试文件移除回执及普通包六次私有目录采样。GPU 独立补采与交还见下一节。

在仓库根目录执行以下命令。归档 SHA-256、解包文件逐项校验均通过后，脚本会输出六行包型、载荷编号、实际 URI、inode、字节数及公共文件 SHA-256，并复核点击坐标、公共文件移除回执和普通包私有目录记录。全部断言通过时退出码为 0。

```sh
archive=docs/evidence/emulator-public-save-63.tar.gz
printf '%s  %s\n' bdf95793cde60c3f714e80439c6a9cc7ddbeef9675867350ba35662fc13dc954 "$archive" | shasum -a 256 -c - &&
d=$(mktemp -d) && tar -xzf "$archive" -C "$d" &&
(cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null && python3 verify.py)
```

### #63 GPU 清理补采与交还

最终 GPU 签名包沿用上表 SHA-256。补采 token 为 `9e76acefe527`，三阶段均回调 `file://docs/storage/Users/currentUser/Download/ladybird-9e76acefe527`。每次公共回读均为 inode 2305843009214109409 的 24 字节文件，且与各阶段 HTTP 载荷逐字节或按摘要核对相符。

| 完成阶段 | 公共文件 SHA-256 | 相对入场时的公共目录变化 |
| --- | --- | --- |
| A | `3fc0acacc74931240af0617fcc11f63f22e3b8c7957bb94686166b74c044f234` | 仅新增本轮目标 |
| B | `f787865ba26bae6c3873d9b63565dd5fe905fdab649130eac7cc460c96d94ed6` | 同一目标更新为 B 载荷 |
| C | `258da9dde9518bfd896dcc0211222761b77dd8b8f810a173b940f148de6a5313` | 同一目标更新为 C 载荷 |

三份 after-scan 均保留入场时公共空文件 `ladybird-feda0e1b4283`（0 字节，inode 2305843009214109469）和私有 temp 中的旧 `ladybird-feda0e1b4283.1.773138c3-9150-4967-90a2-226e6b969aaa.download`（1 字节，inode 416341）。二者的名称、类型、大小及 inode 均与入场一致；扫描未读取旧暂存内容。A/B/C 的 pending-scan 各见一个当轮 .download，完成后三次 temp 清单均恢复到入场状态。公共目录只多出表中目标，无新增空文件、另名或 .download。应用 files 顶层三次均无 Ladybird-Recovery-*；目录项集合保持一致，browser-loader-report.json 的元数据有更新。

cleanup.json 记录按 C 的 SHA-256 核对并移除本轮目标，随后回读为 absent。批次交还回执时间为 2026-11-26 04:53:36，补采交还回执为同日 04:59:00（香港时间）；补采时的八个实例全部停止，平板、手机及 2in1 监听和启动器清单均为空，转发清单为空。本项成功保存及清理验证已结案，错误面板的证据范围仍见前节。

[GPU 补采原件与复算脚本](evidence/emulator-public-save-63-gpu-supplement.tar.gz) 共 715,948 字节，与前一归档合计 2,071,230 字节。在仓库根执行：

```sh
archive=docs/evidence/emulator-public-save-63-gpu-supplement.tar.gz
printf '%s  %s\n' e714b7ec443345f10304eb4d5b2cd19ff448c1a5f98327895390ac8e2ca86986 "$archive" | shasum -a 256 -c - &&
d=$(mktemp -d) && tar -xzf "$archive" -C "$d" &&
(cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null && python3 verify.py)
```
