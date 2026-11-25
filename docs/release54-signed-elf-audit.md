# 新签名双包的 Qt 原生接口与 ELF 身份

普通版和 GPU 版均已消除屏幕密度、窗口亮屏锁这两条业务路径对 Qt 空指针桩的调用。两版的 4 个 Qt 运行库与 9 个 Qt 插件分别和各自旧签名包逐字节一致。变化位于调用方。这里核验的是签名交付物中的指令；密度读数与系统亮屏结果仍需运行回执。

## 包身份

2026-11-26 02:57:40 香港时间，主机等到 `build/release54.ROdAiDe4/pair/verified-pair.json` 后开始提取。清单 SHA-256 为 `6aea655de121a1cb4d182573c9e5bafdbbf6c7a9abd508fef7b251995d582110`，冻结提交为 `056f8c70091180f27384f4160f5351a4b7f10069`。逐一核实清单中的路径属于对应配置目录，重算整个签名 HAP 的 SHA-256，再从该 HAP 唯一的同名 ZIP 成员读取 ELF。旧版对照按 `build/final-release-24.GJOwYW/pair/verified-pair.json` 同法校验。

| 配置 | 新签名 HAP SHA-256 | 旧签名 HAP SHA-256（对照） |
| --- | --- | --- |
| 普通 | `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520` | `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92` |
| GPU | `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` | `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27` |

以整包 SHA-256 标识 HAP，以 GNU Build ID 和成员 SHA-256 标识 ELF。普通版 98 个、GPU 版 100 个 arm64 动态库均已计算 SHA-256，分别读得 83、85 个 GNU Build ID。每版各有 15 个第三方库未读得 GNU Build ID，清单以 `unavailable` 标记。SDK llvm-readelf 对 tablet 输入插件和 JPEG 插件的 Qt 元数据 note 发出长度警告，两者独立的 GNU Build ID note 均可读取。[198 行逐成员清单](evidence/release54-signed-elf.tsv)

## 两条调用路径

分别比对新旧包内调用方的动态符号与重定位，并反汇编新签名成员的实际调用指令。旧 libLadybird 导入 QScreen::resolveInterface，旧 liblagom-wakelock 导入 QWindow::resolveInterface。两份新 HAP 的这两个调用方均无上述两个符号的导入和重定位。以下地址为新包相应 ELF 的虚拟地址。

| 路径 | 普通版 | GPU 版 |
| --- | --- | --- |
| libLadybird：页内查找栏、工具栏依次调用密度函数 | `0x3d73cc`、`0x506918` → `0x3d748c` | `0x3d9768`、`0x508cb4` → `0x3d9828` |
| 同一密度函数调用 QScreen::handle，动态识别 QOhosScreen，读取并释放显示信息 | handle `0x3d74ec`，CreateDisplayById / DestroyDisplay `0x3d762c / 0x3d7648` | handle `0x3d9888`，CreateDisplayById / DestroyDisplay `0x3d99c8 / 0x3d99e4` |
| liblagom-wakelock：取得平台窗口、动态转型、读取并设置窗口属性 | 两包地址相同：QWindow::handle `0x2e74`，__dynamic_cast `0x2e90`，GetWindowProperties `0x3000`，设置 / 释放 `0x3074 / 0x47fc` | 同普通版 |

两个 libLadybird 局部密度函数的名称取自各自 Build ID 匹配的分离符号，表中指令地址均回查包内 ELF。两条路径仍有平台对象缺失、转型或系统调用失败的分支。运行时成功需分别看实际密度日志与目标窗口的系统亮屏回执。

| 新包成员 | 普通 GNU Build ID | GPU GNU Build ID |
| --- | --- | --- |
| libLadybird.so | `39b9b17b1815c2f4b297185261aa772b7ee9a249` | `a339b4155e12b9fca61efeb0f4e713522c522a92` |
| liblagom-wakelock.so | `8d7a878a85e660f656077bf83e6d671d3579b500` | `000f37658b2cfff665d12c41f780480663b18d29` |

## Qt 与插件

逐配置核对同名成员集合并比较完整解压字节。4 个运行库为 Core、Gui、OpenGL、Widgets；9 个插件为 evdev 键盘、鼠标、数位板、触摸，GIF、ICO、JPEG，以及 qohos、qohosstyle。13 项在普通/GPU 和对应旧版间均一致。项目自己的 `libqt_widgets_probe.so` 在两种配置中均有变化，逐库清单另列其新旧哈希。

| 两版共用的成员 | SHA-256 | GNU Build ID |
| --- | --- | --- |
| libQt6Gui.so | `4b81ce60d29368d14a4886c993e87b623aab4e3d428e5568223ffb8feb364b6f` | `61b2523793eb9d566ab76e74c10c2829ddfdde2a` |
| libqohos.so | `f060d924333498d1b520fdc0972eb1cf54f832f80893fa9b2ef0eb57b07a7e74` | `ced2fac51f4b99419a85be38055ce4dac5ff53ee` |

两份新 QtGui 仍导出 QScreen 和 QWindow 的 resolveInterface，分别在 `0x35e1c0` 与 `0x374038`。两者仍为返回空指针的两条指令。调用方绕开这两个桩的证据来自新包自身。主机提取件、动态符号表、关键调用地址和复核脚本保存在 `build/elf-audit-release54/`。
