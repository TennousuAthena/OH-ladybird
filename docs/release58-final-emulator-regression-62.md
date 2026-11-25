# #62 最终签名双包模拟器回归复盘

最终两包均核成 JIT 请求与 ACL 拒绝、真正最小化后同页恢复、文件保存和权限返回。GPU 中文输入已由页面原始事件核成。两种模拟器的冷启外观、显示密度和标题栏操作均有本包回执，标题栏操作采用独立重试，首轮失败另列。

2026-11-26。包来自 `build/release58.WJ3dbzYU/pair/verified-pair.json`，源码版本 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`。下表原件路径均相对于 `build/verified-59-035018/`。花括号列出同一目录下的原件。主机逐包重新计算签名 HAP 的 SHA-256，对照发布清单、安装身份 `<包>/identity.json`、安装日志及 `signature.log` 的验签成功记录。功能专项在 2in1 模拟器执行。

## 功能回执

| 包与测项 | 签名 HAP SHA-256 | 原件读数 | 回执 |
|---|---|---|---|
| normal · JIT | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | WebContent 8786 默认关闭。确认后重启，9198 收到请求，acl-denied，实际关闭。设置恢复。 | `normal/jit/{acceptance.json,confirmed.json,off/browser-loader-report.json,on/browser-loader-report.json}` |
| normal · 内存（最小化） | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | PID 27687、窗 182，level 0、trim、同文档隐藏和恢复、像素与滚动 120 通过。PSS 相对基线 -4528/-1398 KiB（通知后/返回后）。 | `normal/memory/{summary.json,4b79c4a7d7ca46399d6c52c2753070f2.json,pss-*/summary.json}` |
| normal · 文件与权限 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | run 652a24d20f36，原名及 (1) 两个文件逐字节匹配。选择器 cancel/match。麦克风查询 denied、请求 NotFoundError，相机 NotSupportedError、定位 denied、通知 default-denied。 | `normal/files/{summary.json,ladybird-652a24d20f36*.txt}`、`normal/files.log` |
| gpu · JIT | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | WebContent 17603 默认关闭。确认后重启，18019 收到请求，acl-denied，实际关闭。设置恢复。 | `gpu/jit/{acceptance.json,confirmed.json,off/browser-loader-report.json,on/browser-loader-report.json}` |
| gpu · 内存（最小化） | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | PID 31472、窗 198，level 0、trim、同文档隐藏和恢复、像素与滚动 120 通过。PSS 相对基线 -6892/-3647 KiB（通知后/返回后）。 | `gpu/memory/{summary.json,cf55bd3c20d24fc483060a4f46ec41e0.json,pss-*/summary.json}` |
| gpu · 文件与权限 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | run 6448d6b76045，原名及 (1) 两个文件逐字节匹配。选择器 cancel/match。麦克风查询 denied、请求 NotFoundError，相机 NotSupportedError、定位 denied、通知 default-denied。 | `gpu/files/{summary.json,ladybird-6448d6b76045*.txt}`、`gpu/files.log` |
| gpu · GPU 中文输入 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | run 27f488cc18af4a178cd610c5a69af9be，第一/第二/第一框提交 我、你好、我。最终 我我、你。 | `gpu/ime/{ime-results/27f488cc18af4a178cd610c5a69af9be.json,screens/events.json}` |
| normal · 公共文件保存 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | Download/ladybird-326edb353eca.txt，公共文件与预期附件 22 字节相同。下载中有私有临时文件，完成后本轮残片清空。 | `normal/verify-save.log`、`normal/save/{expected.bin,public.bin,pending-private.txt,completed-private.txt,completed-public.txt}` |
| gpu · 公共文件保存 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | Download/ladybird-03c5a019f700.txt，公共文件与预期附件 22 字节相同。下载中有私有临时文件，完成后本轮残片清空。 | `gpu/verify-save.log`、`gpu/save/{expected.bin,public.bin,pending-private.txt,completed-private.txt,completed-public.txt}` |
| normal · 同 URI 保存 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 三次选择同一公共 URI，逐阶段载荷及上一步原字节匹配。首轮失败，独立重试通过。 | `normal/retry61/duplicate/{abc-verified.json,?-callback.txt,?-after-0.bin}`、`normal/duplicate.log` |
| gpu · 同 URI 保存 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 三次选择同一公共 URI，逐阶段载荷及上一步原字节匹配。首轮通过。 | `gpu/duplicate/{abc-verified.json,?-callback.txt,?-after-0.bin}` |

- JIT 两份回放都区分用户请求和运行时状态。确认对话框、重新启动、设置文件恢复至入场的缺失状态均有原件。两包重启后均为 `requested=true, active=false, reason=acl-denied`，当前签名条件只验证了拒绝路径。
- 内存专项实际执行最小化，后台焦点均转至 PID 1443、窗 7。两次页面回执的文档 ID、浏览器 PID 和窗口分别一致，页面记录了 hidden → visible，返回后像素匹配。level 0 为定向注入。PSS 是单次进程组观测值，不能据此量化稳定收益。
- 文件权限保留页面实际 API 返回值。两包的结果 POST 都返回 204。两份签名 HAP 内的 module.json 都只声明 ohos.permission.INTERNET、ohos.permission.PREPARE_APP_TERMINATE。相机与麦克风的异常名描述此次 API 调用，没有硬件探测回执。GPU IME 提交的 JSON 与原始事件一致，第二框在提交“你好”后收到 Backspace 和 deleteContentBackward，回到第一框再次提交“我”。同 runId 的 POST 201 见 `gpu/ime.log`。

## 冷启、标题栏与显示密度

冷启要求安装成功、启动前 PID 为空、启动请求与 Qt loader 的 runId 相同、焦点窗口归属新 PID、初始截图可读。密度同时核对系统显示、对应 PID 的 hilog、Qt DPR 和 displayId。标题栏操作另列。一次冷启外观回执没有首帧呈现耗时。

| 设备、包与测项 | 签名 HAP SHA-256 | 原件读数 | 回执 |
|---|---|---|---|
| normal · 2in1 冷启/标题与密度 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | run bde8944965594b4683890cb060a8df74，PID 3141，焦点窗 56，Qt 标题 Welcome - Ladybird，1200×900。density=1.9、DPR=1.9、reason=ok。 | `2in1/normal/{cold-before.json,launch*.json,cold-windows.txt,initial.jpeg,density/{display,hilog}.txt}` |
| gpu · 2in1 冷启/标题与密度 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | run c2f855906a6547639f51399b3845f0f0，PID 10898，焦点窗 108，Qt 标题 Welcome - Ladybird，1200×900。density=1.9、DPR=1.9、reason=ok。 | `2in1/gpu/{cold-before.json,launch*.json,cold-windows.txt,initial.jpeg,density/{display,hilog}.txt}` |
| normal · tablet 冷启/标题与密度 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | run 0d178bea8ca54a7dbdeaf6f1be3a9412，PID 3175，焦点窗 34，Qt 标题 Welcome - Ladybird，1440×893。density=2.0、DPR=2、reason=ok。 | `tablet/normal/{cold-before.json,launch*.json,cold-windows.txt,initial.jpeg,density/{display,hilog}.txt}` |
| gpu · tablet 冷启/标题与密度 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | run b7f8312a23554b559d093f5abd8b02c7，PID 4132，焦点窗 43，Qt 标题 Welcome - Ladybird，1440×893。density=2.0、DPR=2、reason=ok。 | `tablet/gpu/{cold-before.json,launch*.json,cold-windows.txt,initial.jpeg,density/{display,hilog}.txt}` |
| normal · 2in1 第二密度 | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | run 7dbaf6c7e912442f91dce0d4bfeb6eb8，PID 3004，焦点窗 71，Qt 标题 Welcome - Ladybird，1200×900。density=2.0、DPR=2、reason=ok。 | `2in1-density320/normal/{identity.json,launch.json,launch-loader.json,density/{display,hilog}.txt}` |
| gpu · 2in1 第二密度 | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | run a499939637754ef6b5e4cb4dfc11c8f4，PID 5013，焦点窗 77，Qt 标题 Welcome - Ladybird，1200×900。density=2.0、DPR=2、reason=ok。 | `2in1-density320/gpu/{identity.json,launch.json,launch-loader.json,density/{display,hilog}.txt}` |

两种设备的初始截图均可辨认 Welcome 页及恢复标签提示。四份 `cold-native-ready.log` 的内容为空，冷启身份由同轮启动前进程、loader、窗口表与原图交叉核对。窗口宽高为 Qt 逻辑像素。

### 标题栏实际操作

| 设备与包 | 签名 HAP SHA-256 | 首轮及原密度首轮重试 | 回执 |
|---|---|---|---|
| 2in1 · normal | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 首轮 final 超时，PID 29330、窗 190 仍为 [0,0,2280,1710]。重试窗 211 未达到自由窗准备条件。 | `2in1/normal/{titlebar.log,titlebar-exit.json,titlebar-retry.log,titlebar-retry-exit.json}` |
| tablet · normal | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 首轮 PID 3175、窗 34 从全屏 [0,0,2880,1920] 切至浮窗 [2026,243,1008,1792]。采集器未识别树中的 floatingButtonMaximize，未核成该轮全屏还原。 | `tablet/normal/{titlebar.log,titlebar/{before.windows,floating.windows,floating-tree.json}}` |
| 2in1 · gpu | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 首轮窗 209、重试窗 210 均保持 [0,0,2280,1710]，未达到自由窗准备条件。 | `2in1/gpu/{titlebar.log,titlebar-exit.json,titlebar-retry.log,titlebar-retry-exit.json}` |
| tablet · gpu | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 首轮 PID 4132、窗 43 从全屏 [0,0,2880,1920] 切至浮窗 [2026,243,1008,1792]。采集器未识别树中的 floatingButtonMaximize，未核成该轮全屏还原。 | `tablet/gpu/{titlebar.log,titlebar/{before.windows,floating.windows,floating-tree.json}}` |

| 设备与包 | 签名 HAP SHA-256 | 独立重试的实际操作 | 回执 |
|---|---|---|---|
| tablet · normal | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 重试通过。PID 3053、窗 34 全屏 → 浮窗 → 全屏，回到原矩形和焦点。另一次外观专项 PID 4186、窗 42 的工具栏 RGB 中位数 (234,234,234) → (62,62,64) → (234,234,234)，页面和系统同步亮 → 暗 → 亮。 | `tablet/retry62/normal/titlebar/{result.json,before.windows,floating.windows,returned.windows,*.jpeg}`、`tablet/retry62/normal/appearance/{result.json,settings-final.json,*.jpeg}` |
| tablet · gpu | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 重试通过。PID 4988、窗 48 全屏 → 浮窗 → 全屏，回到原矩形和焦点。另一次外观专项 PID 5893、窗 54 的工具栏 RGB 中位数 (234,234,234) → (62,62,64) → (234,234,234)，页面和系统同步亮 → 暗 → 亮。 | `tablet/retry62/gpu/titlebar/{result.json,before.windows,floating.windows,returned.windows,*.jpeg}`、`tablet/retry62/gpu/appearance/{result.json,settings-final.json,*.jpeg}` |
| 2in1 · normal | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 恢复 1.9 后通过。PID 3035、窗 43 从 2280×1710 最大化至 3120×1955，随后还原。最小化时焦点转窗 7、Z=-1，定向唤回后原矩形与焦点均恢复。 | `2in1-density320/restored/normal/{titlebar-exit.json,titlebar/window/{summary.json,*.txt,*.jpeg}}` |
| 2in1 · gpu | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 恢复 1.9 后通过。PID 3688、窗 73 从 2280×1710 最大化至 3120×1955，随后还原。最小化时焦点转窗 7、Z=-1，定向唤回后原矩形与焦点均恢复。 | `2in1-density320/restored/gpu/{titlebar-exit.json,titlebar/window/{summary.json,*.txt,*.jpeg}}` |

2in1 恢复后系统实读 1.9。归档原配置的 SHA-256 与 `2in1-density320/restored/config.json` 中恢复前后摘要均为 `8bbdf2e7927d4d7c24d88deefb75d32c693e5e1d64735dd96874fabef2bc41f0`。`release.json` 记录 04:53:36（UTC+8）交还，8 个实例均停止，三个目标端口监听及启动器列表均为空。本次复盘仅使用主机文件。

## 主机复核入口

从仓库根目录运行。命令只读取归档与签名产物。

```bash
R=build/verified-59-035018
for arm in normal gpu; do
  shasum -a 256 "$(jq -r .hap "$R/$arm/identity.json")"
  python3 scripts/libjs-jit-0052/accept.py replay --output "$R/$arm/jit"
  python3 build/emulator-functional-55/replay-save.py "$R/$arm/save"
done
python3 build/emulator-functional-55/duplicate.py --replay "$R/normal/retry61/duplicate"
python3 build/emulator-functional-55/duplicate.py --replay "$R/gpu/duplicate"
for sample in "$R"/2in1/{normal,gpu} "$R"/tablet/{normal,gpu} "$R"/2in1-density320/{normal,gpu}; do
  pid=$(jq -r .pid "$sample/launch-loader.json")
  echo "$sample PID=$pid"
  awk -v pid="$pid" '$3 == pid && /reason=ok/' "$sample/density/hilog.txt"
  awk '/DensityInCurResolution/ { print; exit }' "$sample/density/display.txt"
done
```
