# 0049 剪贴板、文件和权限拒绝

基线为 Ladybird `d8ecca134` 和 Qt OHOS 6.12。0049 只改 Ladybird。无需新增 HAP 权限。普通与 GPU 包共用这些入口。

| 项目 | 正常调用路径和行为 |
| --- | --- |
| 剪贴板 | 进程内 Hub 经 UI IPC 到 Qt Application 的 clipboard_text、set_clipboard_text 和 MIME 接口。QClipboard 经 OHOS QPA 和 UDMF 访问 OH_Pasteboard_GetData / SetData。沿用现有桥接。 |
| 文件选择 | Tab 的文件回调打开 QFileDialog，OHOS helper 通过 DocumentViewPicker.select 取得 URI，QtCore 用 OH_FileUri_GetPathFromUri 转换。只把绝对本地 URL 交给 create_selected_file。取消和无法映射的选择都返回空列表。 |
| 自动下载 | 网页附件和 Download Linked File 使用 LibWebView 默认路径。首次下载时创建应用 filesDir 下的 Downloads，权限 0700。继续使用上游文件名清洗、独占临时文件和编号冲突处理。 |
| 链接另存为 | 上下文菜单 Save Link As… 经 Hub、QFileDialog 和 DocumentViewPicker.save。用户取消时 Hub 拒绝路径 promise。若授权只覆盖所选文件且同目录创建临时文件被系统拒绝，下载暂存到应用临时目录，完成时锁定并写入所选的空普通文件。此回退拒绝符号链接和非空文件；请选择新文件名。正常同目录分支沿用上游原子移动策略。 |
| 权限 | 进程内 Hub 的麦克风授权器和 PermissionManager 的有效默认值查询 OH_AT_CheckSelfPermission；应用无权时，普通、私密会话及已有站点允许都受系统拒绝约束。没有定位提供器时，上游返回定位错误码 1。当前视频采集接口可以返回 NotSupportedError；音频设备为空可以先返回 NotFoundError。验收分别记录权限查询和媒体调用结果。 |

## 主机验证

```sh
uv run --isolated --with PySide6-Essentials==6.10.2 python scripts/test-platform-io-0049.py
```

该测试强制 Qt offscreen，先写入随机测试标记，再从进程内剪贴板读取。选择、取消和保存使用临时目录，覆盖中文、空格、井号和百分号。OHOS 插件的系统剪贴板导入、DocumentViewPicker 入口及 QtCore 的 URI 转换需结合目标 ELF 检查。主机 Qt 测试不调用 OHOS 系统 UI。

## 设备验收

### #49 隔离模拟器文件复测

#47 的普通与 GPU 原件分别位于 `build/emulator-functional-47/normal/files.json` 与 `build/emulator-functional-47/gpu/files.json`，旁边的 files.log 保留首次失败。两轮 actions、page、downloads 均为空，采集器在准备公共目录时退出。旧日志只记了目录名，无法追溯当时的 errno；其中的 sha256 是服务端期望值。产品下载、DocumentViewPicker 保存和选择在这两轮均无回执。

由模拟器独占者关闭宿主剪贴板同步、核实安装包身份，按普通、GPU 顺序在各自已安装时分别执行。参数中的版本名仅用于归档，安装回执和 HAP SHA 由持机者关联；脚本会检查目标为本地回环、型号 emulator、类型 2in1。

~~~sh
bash scripts/platform-io-emulator-files.sh normal 127.0.0.1:15285
# 在 GPU 包独立安装并核实之后
bash scripts/platform-io-emulator-files.sh gpu 127.0.0.1:15285
~~~

每轮输出一个新的 build/files-49-handoff 子目录。mkdir.stdout、mkdir.stderr、mkdir-hdc-status 分别保存 shell 输出和 HDC 状态，LB_MKDIR_RC 表示远端命令退出状态。SDK 探针在同一模拟器、同一路径另作一次 mkdir 系统调用，把返回值、数值 errno、strerror 写到 errno.stdout；执行失败另见 errno.stderr。探针对自己创建的空目录立即调用 rmdir。诊断使用 shell 身份，系统选择器的授权需以 GUI 操作验证。

在同一回环页面点两次下载，随后对该链接执行 Save Link As…，在系统保存器的「下载」或其本轮专用子目录保留随机原名。打开文件输入并取消一次，再选回刚保存的文件。在保存器、选择器与页面状态分别截图，完成需要的页面操作后提交。files.json 的 selected=match 证明所选文件名、大小及全部字节匹配，cancel=cancel 单列；两份编号下载还须文件原件、downloads.sha256 和 JSON 中的 downloadSha256 均符合该轮 payload。若另存或选取失败，提交已有回执并记录具体阶段。仅测试文件时查看单项，保留整套退出状态。

### HAD-W32 自动采集

HAD-W32 的下载、选文件和权限拒绝可由持有设备独占权的主代理一键采集。使用包含 0049 的可调试包和已编译的主机 OCR 程序。

~~~sh
python3 scripts/check-platform-io-0049.py --collect --device "$DEVICE" --output "$RUN/files-permissions.json"
~~~

采集器检查包权限，连续下载两份同名附件并核对内容，取消一次系统选择器，再选中专用目录内的随机样本并由网页逐字节核对。传感器与通知按各自回执判定。只点击焦点窗口内唯一匹配的控件，找不到控件时将失败步骤写入 JSON。主机 OCR 默认使用 build/read-device-screenshot，可用 --ocr 覆盖。选取样本默认放在 /storage/Users/currentUser/Download 下的本轮子目录，--picker-directory 可指定系统选择器中可见的另一下载目录。目录创建或摘要检查失败会终止。退出时清理本轮选择样本和转发，应用私有 Downloads 中保留两个验收下载；通知拒绝限于本轮回环来源。此模式不读取或写入剪贴板。主机回放命令为 python3 scripts/test-platform-io-collect.py。

使用支持原生子进程的一次性测试设备环境，安装包含 0049 的可调试 HAP。模拟器应关闭宿主剪贴板同步，只保留合成数据。脚本只在给出目标 ID 和隔离确认时调用 HDC。启动前读取指定包的权限声明，若声明相机、麦克风、定位或模糊定位则退出。

```sh
python3 scripts/check-platform-io-0049.py --device "$EMULATOR_ID" --isolated --output /tmp/0049-result.json
```

脚本启动独立回环服务，临时转发一个端口，然后打开本轮页面。按页面提示复制和粘贴，点两次下载，使用“Save Link As…”保存到全新文件，取消选择一次，然后只选刚保存的样本。定位、麦克风、相机及手动拒绝通知分别有回执。最后点击“提交本轮结果”。脚本校对两份应用私有下载及编号副本，只接收随机样本名对应的文件。网页核对所选文件的全部字节，仅回传枚举状态。结果文件包含样本 SHA-256，退出时移除本轮转发。模拟器数据随一次性实例销毁。

退出码 0 表示本轮检查齐全。已有通知拒绝、相机接口缺失、无音频输入设备与明确的系统拒绝在 JSON 中分别保留；音频设备缺失只在权限查询同时为 denied 时满足拒绝检查。脚本不申请系统授权，不采集剪贴板快照、屏幕、音视频或坐标。可用 `--host-only` 替换设备参数以单独试运行验收页，使用隔离浏览器环境。

## 集成证据

在独立目录重放 0046、0046b、0047、0048、0049 所在的完整 Ladybird 补丁栈。按 ARM64 OHOS API 26 编译 LibWebView 的 Application、FileDownloader、PermissionManager 以及 UI/Qt 的 Application 和 Tab。用这些 LibWebView 对象重新链接目标库，ELF 的 NEEDED 包含 libability_access_control.so，导入 OH_AT_CheckSelfPermission。主机 offscreen 测试通过。桩 HDC 验证了显式隔离前置条件、页面与附件服务、结构化回执、重名下载核对和转发回收。上述记录未包含目标设备 UI 回执。移动端 Qt 0005 和刷新率补丁（原 0050，最终编号 0006）须随统一构建重新生成并打包 libqohos.so。
