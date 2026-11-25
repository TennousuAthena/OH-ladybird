# 0049 剪贴板、文件和权限拒绝

基线为 Ladybird `d8ecca134` 和 Qt OHOS 6.12。0049 只改 Ladybird。无需新增 HAP 权限。普通与 GPU 包共用这些入口。

| 项目 | 正常调用路径和行为 |
| --- | --- |
| 剪贴板 | 进程内 Hub 经 UI IPC 到 Qt Application 的 clipboard_text、set_clipboard_text 和 MIME 接口。QClipboard 经 OHOS QPA 和 UDMF 访问 OH_Pasteboard_GetData / SetData。沿用现有桥接。 |
| 文件选择 | Tab 的文件回调打开 QFileDialog，OHOS helper 通过 DocumentViewPicker.select 取得 URI，QtCore 用 OH_FileUri_GetPathFromUri 转换。只把绝对本地 URL 交给 create_selected_file。取消和无法映射的选择都返回空列表。 |
| 自动下载 | 网页附件和 Download Linked File 使用 LibWebView 默认路径。首次下载时创建应用 filesDir 下的 Downloads，权限 0700。继续使用上游文件名清洗、独占临时文件和编号冲突处理。 |
| 链接另存为 | 上下文菜单 Save Link As… 经 Hub、QFileDialog 和 DocumentViewPicker.save。取消时 Hub 拒绝路径 promise。冻结 0049 的同目录 rename 在模拟器上收到 EACCES；0057 改用应用私有暂存和所选文件描述符提交，拒绝覆盖非空文件。详见本文末的 #54 回归。 |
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

## #54 系统选择器另存为回归

**定位。** 冻结 Qt 025bdad 的 qohoswindowmanager.cpp:171 显式传 autoCreateEmptyFile=false。旧普通/GPU 的 save2/download-hilog.txt 第 7 行都记录该参数，回调收到 file://docs/ URI。API 26 SDK 的 @ohos.file.picker.d.ts:617 声明默认 true 会预建空文件，false 返回 URI。官方说明 false 额外授予所选 URI 临时创建、删除权限；其它目录项仍需各自的授权。[OpenHarmony 保存用户文件](https://github.com/openharmony/docs/blob/master/en/application-dev/file-management/save-user-file.md)

在主机只读解析 7.0.0.107 的 pc_all_arm/system.img，/system/lib64/module/file/libpicker.z.so（SHA-256 e378c81bc4df31abf764d392680fd14bea4b9828d86a42545ffbfbf30f928385）的 parseDocumentPickerSaveOption 先设 true，随后以调用方显式传入的值覆盖，再将整个 config 传给 modalPicker。镜像代码与 Qt 日志吻合。此处没有追踪返回 URI 之前由哪个服务创建了目标 inode。

Avicenna 的 build/emulator-functional-54/save3 原件给出了实际失败分支：all.jpeg 的完整错误是 rename: Permission denied (errno=13)；stat-pending.txt 同时列出 1 字节的同目录 .download 和 0 字节的所选目标；stat-final.txt 和 public.bin 对应最终空文件。open-native.txt 中当轮 RequestServer 对同一应用路径单独 O_WRONLY、O_RDONLY 均取得 fd 35，close 均返回 0。该探测没有调用 write、fsync 或 unlink。旧 0049 仅在创建同目录暂存被拒时才切换到私有目录；此次暂存已成功创建，完成时走到了 FileSystem::move_file 的 rename，EACCES 未触发它的 EXDEV 回退。

**修复。** 0057 将显式选择路径直接传入另存为流程，即使选择时路径尚不存在也保留选择语义。按系统的 OH_AbilityRuntime_ApplicationContextGetTempDir 在应用私有目录独占创建暂存，网络下载完成后才打开授权目标。目标存在时用无 O_TRUNC、无 O_CREAT 的描述符；目标缺失时用 O_CREAT|O_EXCL 创建。只接纳单链接的空普通文件，拒绝非空文件、符号链接及目录，检查排他锁后 read/write 循环复制并 fsync。自动下载沿用原来的编号冲突策略。

私有暂存先只读打开并移除目录项，然后才打开公共目标。私有清理失败会先行返回。复制错误经原写描述符回退到空。只有本次 O_EXCL 创建的目标才进入删除分支。首次 fstat 失败时，OHOS 通过 fstatat(fd, "", AT_EMPTY_PATH) 独立取身份，再以 lstat 复核设备号和 inode。既有空文件保留原 inode，既有非空文件在写入前即被拒绝。

写入前另取 O_PATH 身份描述符（Mac 主机测试用 O_EVTONLY），核实同一 inode 并持有至写端 close 结束。写端晚报错时，新建目标复核身份后删除，原空文件重新打开、加锁并核对身份和链接数后才清零和 fsync。原写描述符只关闭一次。最后释放的身份描述符没有承担写入。若系统拒绝两条取身份路径或拒绝删除，返回错误并保留无法安全删除的项。lstat 与 unlink 之间没有原子条件删除接口，保留身份描述符可防 inode 重用，但跨进程并发换名仍有竞态，flock 也无法约束绕过锁的写入方。

**离线验证。** 在仓库根以普通用户执行 `python3 scripts/test-picker-save-54.py`。测试从产品补丁提取同一实现并实际编译，覆盖新文件、多次缓冲复制、只读目录里已有的可写空文件、已有数据/软硬链接保护、锁冲突、只读文件和不可创建目录。限制文件大小模拟写入 70000 字节后失败，分别核对新目标清除、原空文件 inode 和内容保持；写入中换名也核对替入文件内容。204800 字节载荷 SHA-256 为 8c6627e25bfbdef2bba5abc03123ea8e9b60d892f7f180a8b9b5079fb3233c54。按冻结双构建的 native/compile_commands.json，各自交叉编译 FileDownloader.cpp、ViewImplementation.cpp 都成功。候选 HAP 经真实选择器保存、回读相同 payload 和检查清理，仍须由持机者独立验证。 注入首次 fstat 错误、实际关闭写 fd 后返回 EIO，并在关闭与回滚之间替换目录项。分别核对新建失败无残件、原空 inode 保留、替入文件的 11 字节完整。系统参数实际调用见 `build/emulator-functional-54/save3/hilog.txt:7`；旧包 `save4/both-pending.txt` 另记录同一文件系统的两个不同 inode。
