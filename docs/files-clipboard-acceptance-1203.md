# 文件管理与剪贴板验收报告（2026-12-03）

> 模板：每轮验收复制本文件为 `build/files-clipboard-1203/<设备形态>/report.md` 并填写。
> 证据目录约定：`build/files-clipboard-1203/`；脚本：`scripts/fc1203/`。

## 背景与问题

用户报告（平板与 PC/2in1 鸿蒙移植版 Ladybird）：

1. 下载内容管理异常：点击「打开下载目录」到不了对应目录；下载好的文件点「在文件夹中打开」无反应。
2. 剪贴板异常：读不到系统剪贴板，PC 标签页里 Ctrl+V 无法粘贴。

## 根因结论（代码审计 + HarmonyOS 官方文档 + 模拟器实测）

### 下载

- 自动下载落在应用私有沙箱 `/data/storage/el2/base/files/Downloads`（LibCore `StandardPaths` 的 OHOS 分支以 filesDir 为 home）。
  系统文件管理器按沙箱规则**天然不可见、不可进入**——即使 Want 完全正确也无解。
- Qt `QDesktopServices::openUrl()` 对目录硬编码 `com.huawei.hmos.filemanager/MainAbility` + `fileUri` 参数。
  实测（Mate 90 Pro / 平板 API 26 模拟器）：fileUri 指向目录时，文件管理器只对 canonical
  `file://docs/storage/Users/currentUser/Download` 这种白名单虚拟路径正确导航；指向任意子目录会退化到首页；
  指向物理路径转换的 URI 会弹「No options to open with」。**HarmonyOS 未向三方开放“文件管理器定位文件/目录”的正式 API**
  （`core-file-kit-intro.md` 明确 FileManager 应用能力不开放；`filemanager` scheme 由系统占用）。
- 合规且用户可见的落点：声明 `ohos.permission.READ_WRITE_DOWNLOAD_DIRECTORY`（normal user_grant，
  无需 ACL），运行时申请授权后直接 POSIX 写公共 `Download/` 根目录
  （`/storage/media/100/local/files/Docs/Download/`），文件在系统文件管理器「下载」中可见。
  （原 picker `DOWNLOAD` 模式方案已废弃：每次启动需重新授权、路径为 `Download/<bundleName>/` 子目录，体验差。）

### 剪贴板

- Qt OHOS 平台插件 `getPasteboardDataWithLazyFetch()` 读剪贴板前先查 `ohos.permission.READ_PASTEBOARD`，
  未授权直接返回空——而打包时该权限被根 `CMakeLists.txt` 过滤掉，最终 HAP `requestPermissions` 为空，
  因此**永远读不到系统剪贴板**（写入侧 `OH_Pasteboard_SetData` 不需要权限，所以复制看起来正常）。
- `READ_PASTEBOARD` 是受限 user_grant 权限：必须声明 + 运行时 `requestPermissionsFromUser` 申请。
  Qt 插件已有完整 ArkTS 申请桥（`QOhosAppPermissions`），只是剪贴板路径只查不申请。
  官方文档明确“使用开源框架、无法使用粘贴控件的应用允许申请剪贴板权限”，Ladybird/Qt 符合该场景。

## 修复内容（由 /root 代理实施，此处记录验收对象）

- [ ] Qt 补丁：剪贴板读取前运行时申请 `READ_PASTEBOARD`（拒绝缓存、防重复弹窗）
- [ ] Qt 补丁：`openUrl` 目录场景——公共 Download 根用 canonical URI 定位，其余退化无参拉起文件管理器
- [ ] Ladybird 补丁：自动下载直写公共 `Download/` 根目录（声明 `READ_WRITE_DOWNLOAD_DIRECTORY` + 启动时申请）
- [ ] 根 CMakeLists：`READ_WRITE_DOWNLOAD_DIRECTORY` 声明 + 8 语言区 reason 字符串

注意：调试签名 HAP **未声明** `READ_PASTEBOARD`（该权限为 restricted user_grant，
调试证书 allowed-acls 为空，声明后 HAP 将拒绝安装）。剪贴板修复代码在仓库中，
但本签名体系下 GRANTED 读取路径无端到端验证手段，见 C1/A-clip 说明。

## 验收环境

| 项 | 值 |
|---|---|
| 平板实例 | MatePad Pro 13 API 26（tablet, arm64, OpenHarmony 7.0.0.107） |
| 2in1 实例 | MateBook Pro API 26（2in1, arm64, pc_all_arm） |
| HAP | （填 SHA-256 与路径） |
| 注意 | phone 模拟器系统不支持 native child processes，无法渲染网页，不能用于验收；多模拟器并发需 `-noWindow` |

## 验收用例与结果

### A. 下载落点

| 用例 | 预期 | 平板 | 2in1 |
|---|---|---|---|
| A1 点击夹具「自动下载」 | 文件出现在公共 `Download/` 根目录（`/storage/media/100/local/files/Docs/Download/`），内容 SHA 匹配，私有沙箱无残留 | | |
| A2 重复下载同名文件 | 自动生成编号文件名，均可见 | | |
| A3 启动时下载目录权限申请 | `bm dump` reqPermissionStates 显示 `READ_WRITE_DOWNLOAD_DIRECTORY` 已授权（PERMISSION_GRANTED=0） | | |
| A4 系统文件管理器「下载」中肉眼可见该文件 | 截图证据 | | |

### B. 打开目录/文件管理器

| 用例 | 预期 | 平板 | 2in1 |
|---|---|---|---|
| B1 下载完成后「打开下载目录」 | 前台变为文件管理器，且不出现「No options to open with」错误框 | | |
| B2 「在文件夹中显示」 | 同上（系统无定位 API，退化为打开文件管理器为可接受行为） | | |
| B3 下载页内「打开文件」 | 系统按类型打开或提示无应用（行为合理即可） | | |

### C. 剪贴板

| 用例 | 预期 | 平板 | 2in1 |
|---|---|---|---|
| C1 首次粘贴触发权限申请弹窗 | 调试签名构建**预期不弹窗**（未声明 READ_PASTEBOARD）；正式/ACL 签名构建专项验收时预期弹窗且可授权、拒绝后不反复弹 | | |
| C2 授权后粘贴板内容进入输入框 | `pasteInput=match`（inputType=insertFromPaste） | | |
| C3 复制后跨上下文粘贴（另一输入框/标签页） | 粘贴内容一致（应用内回环） | | |
| C4 hilog 无 `error reading pasteboard data` / 无 201 权限错误 | 日志证据 | | |
| C5（2in1）Ctrl+V 按键粘贴 | `pasteKey=ctrlV` 且 `pasteInput=match` | — | |
| C6 跨应用粘贴（浏览器复制 → 系统应用粘贴，或反向） | **手动验证项**：atm 无法授予未声明权限，自动化无端到端验证手段 | | |

### D. 回归

| 用例 | 预期 | 平板 | 2in1 |
|---|---|---|---|
| D1 链接另存为（系统 picker 交互式）仍可用 | picker 弹出、保存成功 | | |
| D2 冷启动、欢迎页、基本网页渲染正常 | 截图证据 | | |

## 证据清单

- `probe.json` / `acceptance.json` / `steps.json`
- 截图：`*.png`；布局：`*.layout.json`；hilog：`hilog.txt`
- 下载文件 SHA-256 对照：`downloads.sha256`

## 结论

（验收后填写）
