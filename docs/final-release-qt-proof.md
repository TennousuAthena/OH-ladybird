# 最终两包的主机准备与 Qt 平台插件核查

正式入口为 `build-browser-release-pair.sh`，普通包与 GPU 包共用本轮新建的 Qt 工具包。原入口会从共享 Qt 构建目录增量构建插件，包检查将 HAP 与当时的安装前缀比较。本机旧前缀的凭据只列出四份补丁，缺少 e64516a 的 stride copy 和提前 VSync。

## 空目录实测

2026-11-25 在主机对 e64516af5ce25907c4971c405e5f80873af99ae5 执行下列两项独立准备。命令最后一个参数指定要检出的项目提交，每次使用新输出目录。第一条核查补丁重放和主机回归，第二条只交叉构建 Qt。

    bash scripts/prepare-release-pair-host.sh build/rehearsal-e64516a e64516a
    bash scripts/bootstrap-release-qt.sh build/qt-kit-e64516a e64516a

两套空源树各应用 Ladybird 的 46 份补丁和 Qt 的 8 份补丁。对每棵树再次运行 bootstrap，与首次的 Git tree 一致。两次独立准备之间也逐项相同。Ladybird 结果树为 `55f4bc63a4573f01a1aaa2ecb00fb0ee18cdd0a1`，Qt 为 `1a2d0b00f3eb9c10f7cc30620b14b7ee7a31160f`。主机 Chromium 普通分支七项、GPU 分支八项全部通过，涵盖中文与缺字回退、四种图像格式、WebGL2 禁用或实例化与纹理采样。窗口证据五项通过，0052 功能回放指定既有手工证据目录后八项通过。现场记录在 `build/final-pair-host/e64516a-01/`。

Qt 工具包从固定 qtbase 提交 025bdad181de241e81bf853c8a2d7bf3d19261a9 开始，在空的源码、主机工具、目标构建和安装目录内生成。允许读取本机 Git 对象及有固定摘要的依赖压缩包。构建日志在工具包的 `build/stage0/`，编译命令、对象 SHA-256、七个补丁源文件摘要、补丁 SHA-256 和最终链接哈希在 `plugin-proof.json`。实测目录为 `build/final-pair-host/qt-e64516a-01/`。OHOS 目标共完成 1174 个步骤，Ninja 记录含五个实际编译的 C++ 文件和两个头文件依赖。

| 本次 e64516a 产物 | SHA-256 |
|---|---|
| 链接及安装后的 libqohos.so | `5517a5234f9a9a9e440b135b34e595455dee31d04686719d942a5dfcb3fc398c` |
| SDK llvm-strip --strip-all 后的同一插件 | `f060d924333498d1b520fdc0972eb1cf54f832f80893fa9b2ef0eb57b07a7e74` |
| 本轮 plugin-proof.json | `46ac9518749e9f15b7be13ff29f37da7a09b1c2723058e4e6bd408991567bef2` |

## 正式入口的通过条件

1. 从指定项目提交导出 Qt 补丁与 bootstrap 脚本，并核对当前补丁集。在新目录内完成 Qt 主机与 OHOS 两次配置、编译和安装。
2. 每个包开始之前，核对 CMake 实际源目录、主机及目标前缀。按冻结基线重建补丁预期内容并只读比对源码。核对补丁涉及的 C++ 编译命令、对应 Ninja 执行记录和对象、头文件依赖、插件链接记录及安装文件。两包显式使用该前缀和主机工具。
3. 每个签名包通过已有 SDK 验签后，核对本次链接产物、安装文件和打包工程 `entry/libs/arm64-v8a/libqohos.so` 的原始哈希。在最终 ZIP 中要求对应成员唯一，计算解压后的完整 SHA-256，仅接受原文件或 SDK 对本次插件执行 `--strip-all` 后的完整字节。每包各自的 `qt-plugin.json` 记录签名 HAP 总哈希、包内插件哈希、输入哈希、转换方式和构建凭据哈希。

用历史普通签名 HAP 及当时的打包输入实际复现了 strip 后完整哈希。另用本次插件的独立 ZIP 成员样本验证保留原字节与 strip 两条分支。旧前缀、旧打包输入、旧包替换和修改一个成员四种反例均被拒绝。从仓库根目录可只读复验：

    python3 scripts/test-release-qt-proof.py build/final-pair-host/qt-e64516a-01 build/jit15-loader.SnlqoGQF/0052-menu-ordinary-signed.hap build/jit15-loader.SnlqoGQF/stage/entry

上例使用项目提交 `3face39` 的校验脚本与同名补丁集。Qt 的两份滚动补丁在 `e942d5f` 改名为 0007、0008，当前校验器会拒绝旧工具包的补丁清单。复验历史证据时，在 3face39 的独立检出中调用该脚本，三个参数均使用历史产物的绝对路径。2026-11-25 的主机复跑核对了旧签名包成员、两种有效成员形式和四个反例，输出在 `build/qt-proof-replay.RIKuTWna/replay.log`。

此处的空目录试构建仅覆盖 Qt。随后从 `3778770` 生成了最终双包，`build/final-release-24.GJOwYW/pair/verified-pair.json` 绑定两包 SHA-256 和同一 Qt 凭据。HAD-W32 上两包各 10/10 次进入欢迎页。[签名哈希与功能回归](delivery-d8ecca134.md)
