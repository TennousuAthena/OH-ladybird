# 第 53 批：最终双包网页亮屏锁取证

**两包都链接了 OH_WindowManager_SetWindowKeepScreenOn。但首次为窗口申请亮屏时，包内 Qt 的原生接口查询无条件返回空指针，在读取系统窗口属性之前即返回错误。** 网页 Promise 可以先行成功。它没有等待 UI 或窗口管理器的确认。

## 实包身份

按 build/final-release-24.GJOwYW/pair/verified-pair.json 定位签名 HAP，重新计算整个文件 SHA-256，再提取各自唯一的 libs/arm64-v8a/ 成员。项目冻结提交为 377877080f84ca646ef5b7943f4cd5ad3d2687df，上游为 d8ecca1344ade9afc29c14992333cc32b5cabc9d。两版 native/build.ninja 均指向冻结 checkout 下的 .local/src/ladybird-release.KAtw7W。下文 Ladybird 行号对应这份已打补丁源码，Qt 行号对应同批 qt-kit 的 qtbase。

| 签名包 | HAP SHA-256 | liblagom-wakelock.so SHA-256 |
| --- | --- | --- |
| 普通 | 8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92 | fdc6c4427eae335add6d0e7b72f614cf0391da8180c11b9b0cfa7c9cfa414fc9 |
| GPU | 2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27 | ef21430c560b83941fe91d075d140834ab615198c1f2f264a83c8b268d5c072c |

两包的 libQt6Gui.so 字节相同，SHA-256 为 4b81ce60d29368d14a4886c993e87b623aab4e3d428e5568223ffb8feb364b6f，Build ID 为 61b2523793eb9d566ab76e74c10c2829ddfdde2a。地址均为对应 ELF 的虚拟地址。网页 request 的局部符号来自与包内 ELF 的 Build ID 相符的分离符号文件，并已回读实包同地址的指令。依赖、重定位和原生调用分支直接从签名包成员提取。[逐包符号、指令和哈希原件](evidence/wakelock-53-elf.txt)

## 从网页到所属窗口

1. Libraries/LibWeb/HTML/WakeLock.cpp:51 检查文档是否 fully active、安全上下文、权限策略和可见性。排队任务在第 71–89 行复查文档身份和可见性，为首个活动请求创建页面 handle，随后 resolve sentinel。普通/GPU 包的 request 分别位于 liblagom-web.so 的 0x3981be0 和 0x398429c。最后一个 sentinel 释放时清除 handle，文档失活时释放全部。
2. Libraries/LibWeb/Page/ScreenWakeLockHandle.cpp:15 和 Page.cpp:105 按页面引用计数。首次 acquire 或最后一次 release 经 Services/WebContent/PageClient.cpp:2321 按 page ID 异步发送。Libraries/LibWebView/WebContentPage.cpp:2288 更新页面状态，ViewImplementation.cpp:3593 聚合 traversable 子树中打开页面的请求，状态变化才通知上层。
3. Services/Hub/View.cpp:606 有 UI 连接时按 view ID 转发。UI/Qt/HubConnection.cpp:1164 找到 RemoteView 和回调才继续。Tab.cpp:888 接收回调，第 1280–1298 行记录请求状态，用所属 BrowserWindow 的 windowHandle 调用 create_for_window，成功才保存 inhibitor。已有 inhibitor 时复用；迁移窗口或 show 时可重试（1079、1324 行），仍走同一路径。
4. platform/ohos/OhosDisplaySleepInhibitor.cpp:46 首先检查 QWindow 并按窗口查找 holder。新窗口需要从 Qt 原生接口取得可精确表示为正 int32 的窗口 ID，读取属性，原值关闭才调用 setter 开启。最后一个 holder 释放时只对原先关闭的窗口尝试关闭（30–40 行）。cmake/ohos-qt-frontend.cmake:26 将此实现和 native_window_manager 链入 LibWakeLock。

## 实包失败分支

| 位置 | 实际指令与结果 |
| --- | --- |
| libLadybird.so → liblagom-wakelock.so | DT_NEEDED 指向后者。普通/GPU 的 Tab 分别在 0x48e1d8 / 0x490594 调用导出的 create_for_window。错误标记在 0x48e1e4 / 0x4905a0 跳过保存，未把失败送回网页。 |
| liblagom-wakelock.so 0x2ccc、0x2cf4 | 空 QWindow 走单独的 Missing screen wake lock window 分支。非空且尚无 holder 时直接调用 Qt_6 版本的 QWindow::resolveInterface。两包都有该符号的 JUMP_SLOT（0x5b38）和 libQt6Gui.so 依赖。 |
| libQt6Gui.so 0x374038、0x37403c | 函数长 8 字节，全部指令为 mov x0, xzr 和 ret，返回空。冻结 Qt 的 src/gui/kernel/qwindow.cpp:3318–3347 没有 OHOS 接口分派。插件虽在 qohosplatformwindow.cpp:241 实现了内部窗口 ID 至 JS 窗口 ID 的查询，这条调用链在进入插件虚函数之前已返回。 |
| liblagom-wakelock.so 0x2cf8 → 0x2d3c | cbz x0 进入错误分支，引用偏移 0x158f 的 Missing OHOS window ID 并写入 ErrorOr 错误标记。ID 缺失或数值不合法也共用该分支；在这两个包按自身 Qt 库绑定的新建路径上，空接口先触发。Tab 丢弃申请错误，因此不能指望日志自动出现此字符串。 |
| liblagom-wakelock.so 0x2d9c、0x2de0、0x44f4 | 依次是 GetWindowProperties、SetWindowKeepScreenOn(id,true)、SetWindowKeepScreenOn(id,false) 的实际 PLT 调用。Get 和 Set 的 R_AARCH64_JUMP_SLOT 分别为 0x5ae0 和 0x5ae8，DT_NEEDED 含 libnative_window_manager.so，SDK 链接桩导出两符号。Get 非零返回读取错误；Set(true) 非零返回申请错误；Set(false) 非零才有释放警告。此处保留了这些分支，新的网页申请在它们之前已返回。 |

该阻断足以解释网页已取得 sentinel 而窗口未通过此路径置位。静态证据不能判定某次请求是否已到达 Tab，也没有设备侧 API 返回码。原生正对照由另一项验收独立记录；直接调用系统接口与网页经 Qt 取窗口 ID 是两个不同的检查点。[既有模拟器可见性与窗口锁回执](emulator-functional-51.md)

## 主机复核

分别解压两包的 libs/arm64-v8a/，在各自目录用 OHOS SDK 的 LLVM 工具复核。原件同时保存了两包的关键指令与 SDK 桩导出。

~~~sh
llvm-readelf -dW libLadybird.so liblagom-wakelock.so
llvm-readelf -Wr liblagom-wakelock.so | rg 'resolveInterface|OH_WindowManager'
llvm-objdump -d --start-address=0x374038 --stop-address=0x374040 libQt6Gui.so
llvm-objdump -dC --start-address=0x2c9c --stop-address=0x2e04 liblagom-wakelock.so
~~~
