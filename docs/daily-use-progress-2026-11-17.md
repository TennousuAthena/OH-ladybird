# 七星浏览器日常流畅度推进：2026-11-17

执行日期：2026-11-17（Asia/Hong_Kong）；以下保留 00:42 起至 01:11 汇总的主机阶段快照，10 月真机结果仍为历史记录。

**02:06 后 PC 续接的最新状态见 [实测与收尾报告](unattended/2026-11-17-status.md)**：已顺序取得并归还 USB PC，旧安装 5/5 次见欢迎页，固定日常页已实测；中文失焦重入和真实网站画面滞留未通过。新增采集器设置快照完整性修正及 3 项回归，先前运行代码和局部库未变、未打包安装。下文“尚未取得／未使用设备”仅指较早主机阶段，后续待办以 PC 报告为准。

已修正原生绘图进程退出检查中的锁等待和释放顺序，并完成主机回归、OHOS 原生库链接及鸿蒙入口编译。**普通冷启动的系统错误 `16000050` 尚未修复，真机冷启动成功率、首屏可操作时间和日常性能基线尚未取得。** 没有新 HAP，没有安装、切换用户设置或使用其他项目的设备。

## 实际起点与设备边界

- 根目录没有 Git 仓库；未初始化、重置、提交或推送。`.local/src/ladybird` 与 `.local/src/qtbase` 有既有补丁改动，完整保留。适用父目录与本次涉及目录未找到 `AGENTS.md`。
- `build/` 起初只有 `.DS_Store`；文档引用的 `build/stage1`、v10 冻结 HAP、PID `42826` 的失败产物当前均不存在。对工程完整搜索未找到任何 HAP，不能复核历史哈希或失败日志。没有以旧 PID、旧检查数作为本轮通过证据。
- 00:42 只读 `hdc list targets -v`：`3BT0226106000273`（USB）与 `192.168.2.220:43789`（TCP）在线。主机仍有针对前者的 `Horizon,HorizonJSON`、`HorizonHistory` 和 PID 日志采集；DevEco 打开 Horizon 工程。没有确认给本项目的空闲 PC，平板也未确认用途。未连接旧无线地址，未对任何设备执行 shell、安装、停止应用或电源设置。
- 因未占用设备，本次没有读取／覆盖／恢复屏幕休眠值，也没有声称完成保活验收。后续必须先确认空闲 PC，再记录原熄屏、休眠值和充电状态；构建等待也应处于临时保活覆盖内。
- 磁盘可用空间约 13–14 GiB。没有清理既有源码、依赖、设备数据或产物；本次独立编译目录没有恢复完整引擎构建缓存。

起点记录：[initial-state.json](../build/maintenance-20261117/initial-state.json)、[设备列表](../build/maintenance-20261117/hdc-targets.txt)。原源码差异及改前文件保存在同目录的 `*-initial.diff` 和 `before/`。

## 启动错误定位

现有 `BrowserProcessBridge.cpp` 的 `Native Child Process initialization failed: 16000050` 来自 `ChildProcessManager::initialize()`。对当前代码逐个返回点核对，该错误码来自 **`OH_Ability_RegisterNativeChildProcessExitCallback` 注册失败**，发生在创建第一个 helper 前。它与“创建 helper 后等待就绪超时”属于不同阶段。

查阅本地官方文档 `capi-nativechildprocess-exit-info.md`、`capi-nativechildprocess-development-guideline.md` 和当前 API 26 SDK 头文件。公共 OpenHarmony 参考实现会将底层服务未连接、调用者记录异常等失败合并成 `NCP_ERR_INTERNAL`；没有设备当时的系统日志，不能据此断言真实设备的具体根因，也不能把开源系统实现等同于该设备固件。参考源码及来源哈希保存在 [system-source/provenance.json](../build/maintenance-20261117/system-source/provenance.json)。

本次添加仅在失败时输出的有界 `OHLadybird.NativeInit` 记录：当前 PID、失败阶段、返回码、耗时。记录不含启动令牌、URL 或设置内容。保持注册失败即停止的行为，没有重试、跳过退出监控或放宽 UID／证书／权限检查。下一次真实失败可直接按 `registerExitCallback` 关联同一 PID 的系统错误。

## 已实现的阻塞修正

改动均在自有适配层，涉及 `ChildProcessManager.cpp`、`NativeCompositorIpc.cpp`；鸿蒙入口 `probes/browser/main.cpp` 另加诊断标识。没有新增或修改 Ladybird／Qt 补丁；既有 38 个 Ladybird、4 个 Qt 补丁与源码逐字节匹配，原差异保持。

1. `NativeCompositorIpc::process_gone()` 仅对 manager 记录的所属 PID 做存活查询，不再获取同步窗口 IPC 的互斥锁，也不在轮询中销毁 Binder proxy／death recipient。它被 GUI 线程的 `ProcessMonitor` 调用，零超时查询应避免这类等待。
2. `forget_exited()` 先在锁内移除退出记录，离开注册表锁后释放连接，避免释放系统对象时阻塞需要同一注册表的回调。
3. 带正超时的 IPC 子进程等待使用实际截止时间，不再把小于 50 ms 的请求固定延长到下一轮 50 ms。

这是已有图像共享／原生绘图 IPC 路径的正确性修正。其独立开关仍默认关闭，重启生效；关闭后保留原 CPU 路径。普通启动仅增加失败诊断，未将未测量的优化默认开启。没有更改通用脚本执行或布局算法，也没有新增媒体、账号或扩展功能。运行路径三文件合计 +45／−22 行；上游新增补丁为 0 文件、+0／−0 行。

主机测试使用真实适配代码、当前 SDK 的公开声明、假的系统函数及测试自身创建的主机子进程；不连接 HDC。对改前源码和改后源码采用同一测试：

| 检查 | 改前 | 改后 | 限定范围 |
| --- | --- | --- | --- |
| 5 ms 退出等待 | 55.080 ms | 7.147 ms | 主机线程调度下的等待墙钟时间 |
| 同步 IPC 被人为阻塞时的存活检查 | 未在 40 ms 内返回，42.701 ms 后随 IPC 释放返回 | 0.007 ms | 合成锁竞争；不是网页输入延迟 |
| 释放连接时重入注册表 | 3 秒外部超时，判失败 | 完成 | 主机系统函数替身；不是已复现的设备系统死锁 |

数据来自 [host-before-after.json](../build/maintenance-20261117/host-before-after.json)。正常回归同时覆盖初始化错误不触发 helper、初始化幂等、非法参数／隔离拒绝、FD 复制及关闭、早到退出通知、仅检测所属主机子进程的退出。主机时序数据不换算为屏幕 FPS，也不能证明普通 CPU 启动问题已解决。

## 新增的验证入口

[启动采集器](../scripts/collect-browser-startup.py) 默认做 5 次独立冷启动，每次只调用一次 `aa start`。新入口参数 `--diagnostic-run-id=<32位小写十六进制>` 不持久化，报告带该标识及毫秒时间戳。采集器要求停止旧 PID、匹配本轮标识／当前 PID／预期标题／真实窗口／helper 就绪与身份，并将每次失败目录保留后才开始下一轮；传输或停止错误会结束采集。不会把 `aa start` 成功或单独出现 PID 当作通过。

记录保存／请求／实际性能选项、WebGL 状态及可读取设置文件的前后 SHA256；读取失败记为未知，不冒充“原文件不存在”。本地提供的 HAP 哈希仅为来源记录，`installedHapVerified` 保持 `false`，必须另有安装回执核对。采集器未在真机运行过，不能代替签名／安装／系统输入法验收。

`windowReadyUpperBoundMs` 是通过轮询首次观察到窗口及 helper 就绪的上界（目前窗口报告每 5 秒刷新），不是精确首屏时间。`firstInteractiveMs` 明确保留为空，后续用真实输入及显示证据补测。

[固定日常页面](../probes/browser/daily-use.html) 包含 300 段中英文、输入框及有界页面记录，可在原生 Ladybird 中通过“打开文件”加载。页面用于人工滚动、输入、双标签切换、缩放对照。页面侧事件数和事件处理后到下一次 rAF 的间隔不叫屏幕 FPS，标签可见性事件也不等于切换显示延迟。脚本仅做语法检查，未在 Ladybird 真机执行。

启动证据的 5 个单元测试通过，包括旧 PID、PID 重用但标识过期、只有 `aa start` 成功、缺少窗口、错误／损坏的 helper 记录及错误标题。

## 本轮构建与产物

- `ohos_native_process` 在默认 CPU 能力配置及带 WebGL／普通网页 GPU／共享 Compositor 能力配置下均完成 API 26 AArch64 编译链接。
- `probes/browser` 的独立编译检查通过，覆盖 GLES／共享 Compositor 宏下的实际入口，使用现有 Qt 6.12 工具包。此目标只生成对象文件。
- ELF 头、依赖及无 RPATH 检查通过；这不是完整浏览器链接、HAP 打包、签名或安装。
- 没有产生新冻结 HAP；当前安装版本未读取。10 月最后记录的 v10 哈希仍是历史值，不能作为本轮产物。

默认能力原生库：[libohos_native_process.so](../build/maintenance-20261117/native/libohos_native_process.so)，1,679,344 字节，SHA256 `18e3c01dbc3beb4791e5861c4f907a2a3cc7eac5361d6e9ac3f457a224de4d44`。各配置及新增文件的最终哈希以 [本轮清单](../build/maintenance-20261117/result.json) 为准。单个 `.so` 不可当成完整更新包安装。

可重现主机检查（工程根目录）：

```sh
cmake -S probes/process-host -B build/maintenance-20261117/host -G Ninja
cmake --build build/maintenance-20261117/host --parallel 4
ctest --test-dir build/maintenance-20261117/host --output-on-failure
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s probes/process-host -p 'test_*.py' -v
```

原生库可重现构建：

```sh
export OHOS_SDK_ROOT=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
cmake -S probes/core -B build/maintenance-20261117/native -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/cmake/ohos-arm64.cmake" \
  -DCMAKE_BUILD_TYPE=RelWithDebInfo -DOH_LADYBIRD_NATIVE_API=26 \
  -DOH_LADYBIRD_MODERN_CLANG_ROOT=/Applications/Xcode.app/Contents/Developer/Toolchains/XcodeDefault.xctoolchain/usr/bin
cmake --build build/maintenance-20261117/native --target ohos_native_process --parallel 4
```

GLES 能力原生库位于 `native-gpu/libohos_native_process.so`，SHA256 `acb05325d968f4dbd26ad47e47fddaea03bf5af38ea7be0f2054f786a03df844`。复现其配置时，在上述原生配置命令中改用 `-B build/maintenance-20261117/native-gpu`，并加 `-DOH_LADYBIRD_ENABLE_WEBGL=ON -DOH_LADYBIRD_WEBGL_COMPOSITOR_SHARED_SANDBOX=ON -DOH_LADYBIRD_ENABLE_PAGE_GPU=ON`，再构建该目录的 `ohos_native_process` 目标。

入口编译检查可重现为：

```sh
cmake -S probes/browser -B build/maintenance-20261117/loader -G Ninja \
  -DCMAKE_TOOLCHAIN_FILE="$PWD/.local/qt-ohos-6.12.0/lib/cmake/Qt6/qt.toolchain.cmake" \
  -DQT_HOST_PATH="$PWD/.local/qt-host-6.12.0" \
  -DOHOS_ARCH=arm64-v8a -DOHOS_COMPATIBLE_SDK_VERSION=26.0.0
cmake --build build/maintenance-20261117/loader --parallel 4
```

完整打包继续使用 `bash scripts/build-browser.sh ohos-browser-webgl-shared-gpu`，需先恢复完整 core 构建及足够磁盘空间；本次没有将局部库编译宣称为打包通过。所有编译、审计、失败对照及检查日志位于 `build/maintenance-20261117/`，没有覆盖历史目录。

## 最小待办与验收顺序

1. 确认一台给本项目使用的空闲鸿蒙 PC／二合一。不要停止当前 Horizon 采集，不用平板替代 PC 验收。
2. 记录原熄屏／休眠值和充电、温度、电源模式；查目标实际支持的 `power-shell help`。官方公开的临时覆盖命令为 `power-shell timeout -o <毫秒>`，结束用 `power-shell timeout -r` 恢复系统设置。必须回读有效状态，并在超过原超时时间的闲置等待后确认 HDC 仍在线；若 PC 的独立睡眠策略仍使连接断开，先解决保活再开始构建安装，不把应用前台亮屏算作保活。已有其他调试覆盖时不能盲目覆盖／恢复。
3. 找回 v10 冻结 HAP／原失败产物，或重新完整构建、签名、冻结候选并记录哈希。覆盖安装保留数据，保留安装回执。原设置文件和 WebGL 确认记录按字节核对；没有本轮真机设置恢复结果。
4. 准备 `conditions.json`，记录上述实测条件；采集器要求 `device` 与目标一致、`deviceClass` 为 `pc`／`2in1`、`idleForProject` 和 `keepAwakeVerified` 为 `true`。这些值需来自实际核对，不能为了运行脚本填假值。旧 v10 不支持新启动标识，本采集器仅用于重建并核对安装的候选。随后运行：

```sh
python3 scripts/collect-browser-startup.py \
  --device '<已确认的空闲 PC>' --hap '<本轮冻结 HAP>' \
  --conditions '<本轮实测 conditions.json>' --runs 5 \
  --expected-title '<固定页面的完整窗口标题>' \
  --output-dir 'build/startup-<新的唯一目录>'
```

5. 对 `16000050` 同一 PID 采集注册失败前后的系统服务日志，区分服务连接、调用者记录与其他错误，再决定修复；不以整应用自动重试代替定位。
6. 同一冻结 HAP、同一设备／页面／尺寸／温度／电源条件，先跑全部优化关闭的基线，再单项开关交替对照。固定长页滚动往返、中英文输入各 5 次、两标签切换 5 次、缩放恢复 5 次；另测 `https://debug.kiwi.moe/` 和 `https://zhuoyuan.li/`，逐项保留成功／加载停滞／兼容性结果。下载、JS／布局、绘制、IPC、搬运、提交／显示和内存目前尚无本轮实测数据，不能指定其中某项为最大热点。
7. 补标签释放、CPU 回退和受影响共享路径组合；物理 DPI、真实 GPU 失效与长期压力仍待验收。测试结束恢复原临时电源覆盖，回读并记录结果。

本轮不新增视频集成。后续依实测热点选择下一项修正，保留原生 Ladybird 引擎和各独立默认关闭开关。
