# 第 47 批主机回归 · 2026-11-26

当前工作区注册的 7 个不同 CTest 全部通过。计入 OpenSSL 3 和 4 的双配置后共执行 13 次，失败 0、跳过 0。输入、音频渲染守卫和台账的 87 次单测执行全部通过。另有 4 个媒体集成回放失败，整批仍有未通过项。全程只使用主机测试、假传输和已有记录，未连接设备或启动 Mac 浏览器性能对比。

## 源码与构建范围

回归起始提交为 `03bc8bba8192329feb320815b0f397516543656e`，包含 #45 离线候选；结束时为 `b61e993`，两者之间只新增第 47 批清理文档。直接从工作区新建三个 Debug/Ninja 目录。CMake 4.5.1、Darwin arm64、Qt 6.12.0，三个缓存均为主机配置，执行文件均为 arm64 Mach-O。源文件清单记录了 323 项 SHA-256 和与起始 Git 对象的比对结果，复核时内容一致。媒体扩展回放用到了未提交的 `measure.py`、`verify-flow.py` 和 `verify-browserbench.py`，结论对应清单所列的工作区字节。

| 本轮新树 | 源目录和配置 | 通过 / 执行 |
| --- | --- | ---: |
| process | probes/process-host，OpenSSL 3.5.9、Qt Widgets 离屏 | 6 / 6 |
| process-ssl4 | 同源，OpenSSL 4.1.0、Qt Widgets 离屏 | 6 / 6 |
| memory | scripts/memory-pressure-0051，Qt Core，memory-pressure-dispatch | 1 / 1 |

两个 process 树均完整运行 system-proxy、process-regression、certificate-binding、touch-gestures、jit-settings、settings-geometry。编译数据库确认 process-regression 使用工作区的 ChildProcessManager、NativeCompositorIpc 和 ServicePolicy，并启用 OHOS_WEBGL_COMPOSITOR_SHARED_SANDBOX；测试实际断言 WebGL 和 compositor IPC 策略。这些主机用例使用 SDK 声明和替身。补充的 `scripts/libjs-jit-0052/test-host.sh` 也通过，覆盖安全模式、ACL、设备类型、分配及权限转换回退。它使用冻结上游 `d8ecca134` 的已打补丁源码；0052/0056 补丁与冻结项目一致，0056 在该源码上通过反向 apply 检查。设备上的授权正例仍须独立验收。

仓库受版本控制的 CMake 源码仅上述两处注册 CTest。另盘点到 23 棵已有根目录同时含 CMakeCache 和 CTestTestfile：11 棵是同项目历史构建，部分清单仅有 1、4 或 5 项，部分引用冻结源码或旧适配器；本轮按当前源码重建对应套件。3 棵 Qt 主机工具树的生成测试文件递归合计注册 0 项。其余 9 棵为交叉构建，不能作为 Mac 主机 CTest 执行。逐树路径、交叉标志、适配器来源及注册情况保存在 tree-classification.json。

## 输入、音频和台账

| 主机测试入口 | 通过 / 执行 |
| --- | ---: |
| test-input-guard.py 正式输入规则 | 23 / 23 |
| test-input-guard-runner.py 实际守卫入口及假 HDC | 13 / 13 |
| test-input-guard-45.py 离线候选规则 | 25 / 25 |
| test-renderer-guard.py 音频渲染守卫 | 20 / 20 |
| test-host-input-ledger.py 主机台账 | 6 / 6 |

#45 候选入口按自身定义复跑了部分正式用例并排除两条旧合成正例；正式入口的 23 项全部单独执行。外围 unittest 另通过 22/22，覆盖命令计时 2、镜像重试 8、审计后 Speedometer 门控回放 4、窗口退出 3、滚动条件 4、滑动配对 1。滚动条件文件直接执行没有发现用例，计数来自随后 unittest discovery 的实际 4 项。以上共 109 次 unittest 执行，失败 0、跳过 0。

## 扩展媒体回放

以下 5 个入口按脚本退出状态计数，1 个通过、4 个失败。未完成的后续场景没有计作通过。原始异常及运行参数随报告保存。

| 入口 | 结果及停止位置 |
| --- | --- |
| verify-returned-routes.py | 通过。回放既有路由交还记录，保留播放未获放行的结果。 |
| verify.py、verify-flow.py | 两个均失败。进入播放前检查时，夹具未同时证实 MUSIC 静音位和有效音量为零，抛出 PlaybackBlocked。 |
| verify-browserbench.py | 失败。静音步骤的 silentState 未通过同一检查，尚未进入成绩采集。 |
| verify-service.py | 失败。模拟的 suite 静音入口报告 HAD-W32，缺少 run-input-guard 会话，在 require_measurement_guard 处中止。 |

## 原件与复跑

三个新构建和未压缩原件位于 `build/host-regression-47.az7Q6kpI/`。提交的压缩包包含 116 个已核验文件及 SHA256SUMS，包括逐命令 argv、退出码、起止时间、原始日志、CTest JSON 清单和 JUnit、CMake 缓存、实际编译命令和源码指纹。包的 SHA-256 为 `075cf861dbbf700819f66cf520d642f5f38db6eb1f9f22b840f21819524d3689`。[下载主机回归原件](evidence/host-regression-47.tar.gz)

可在本机对任一新树执行 `ctest --test-dir build/host-regression-47.az7Q6kpI/process --no-tests=error --output-on-failure`，将目录末段换成 `process-ssl4` 或 `memory` 即切换配置。跨机器重建所需的源码目录、Qt/OpenSSL 参数及每个脚本的实际命令见压缩包同名 JSON 回执。
