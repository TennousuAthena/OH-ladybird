# #58 签名双包的逐成员证据

## 对照口径

中间包取自 `build/release54.ROdAiDe4/pair/verified-pair.json`。普通、GPU 的包路径和 SHA-256 分别对应 `build/verified-57-run/{normal,gpu}/identity.json`，因此可定位 #57 二合一模拟器回执的安装对象。最终包取自 `build/release58.WJ3dbzYU/pair/verified-pair.json`。两端均按普通对普通、GPU 对 GPU 比较。文中成员同字节均指签名 HAP 内同路径解压内容的 SHA-256 相同。压缩、ZIP 元数据与签名块单列。

## 旧回执的实际覆盖范围

| 场景 | 中间包现场原件（相对 `build/verified-57-run/`） | 跨成员边界 |
| --- | --- | --- |
| JIT | `extra/{normal,gpu}/jit/` 内的 `confirmed.json`、`off/` 和 `on/browser-loader-report.json`、`acceptance.json`。两包均实点同意并重启。普通 WebContent 7623 → 8148，GPU 17521 → 18014。默认 disabled，请求后 acl-denied 且 active=false。两份设置都恢复为原先缺失。 | 宿主负责控件、存储、重启与请求传递。WebContent 的 `NativeServiceEntry.cpp` 生成实际状态，`libWebContent.so` 导入 `LadybirdConfigureJsJit`，`liblagom-web.so` 导出它与 `js_ohos_prepare_jit`。最终权限事实另取本轮签名和声明。 |
| 内存 | `extra/{normal,gpu}/memory-min/summary.json`、同轮网页事件、三级 PSS 和截图。最小化回原窗曾取得 level 0、trim、同文档 visible → hidden → visible。旧 Home 场景缺 hidden。 | `UI/Qt/Application.cpp` 在宿主安装 `OhosMemoryPressureObserver`，回调清 QPixmapCache，经 `WebView::ViewImplementation` 向各视图发 clear-cache。前后台调度、日志、像素、PID 和 PSS 都属于实际运行。 |
| GPU 中文输入 | `gpu/ime/screens/summary.json`、`events.json` 与 `gpu/ime/ime-results/`，run `502733973ea34bc5872615b2ca9e8eb3`。三次组合提交「我」「你好」「我」，退格与重新切焦后为「我我」「你」。 | Qt/OHOS 插件投递输入，宿主 `UI/Qt/WebContentView.cpp` 的 `inputMethodEvent` 转换 commit/preedit，经 WebView 送至页面。合成服务与输入法插件各自只能证明其成员身份。 |

中间包运行条件、首轮失败与后续补采见 [#57 JIT、内存和 GPU 输入原件说明](release57-offline-functional.md)。

## 最终判定

**旧包的 JIT 设置与重启、内存通知与回前台、GPU 中文输入，均只作历史端到端回执。** 三条路径经过的宿主、WebView 和渲染服务在两种配置下均有成员变化。可直接沿用的是同字节成员的静态证据，最终包签名权限已有本轮独立回执。

| 配置 | 中间签名 HAP SHA-256 | #58 签名 HAP SHA-256 | 同路径成员相同 / 总数 | 同字节 ELF / 总数 |
| --- | --- | --- | ---: | ---: |
| 普通 | `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520` | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 196 / 264 | 32 / 98 |
| GPU | `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 197 / 266 | 33 / 100 |

两版各自无新增、缺失或重名成员。变化的非 ELF 均只有 `.pages.info` 和 `resources/resfile/Lagom/ladybird/about-pages/downloads.html`。两种签名包的签名块、ZIP 中央目录和结尾分别有变化。最终冻结提交 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`，双包回执 SHA-256 `d399b8a0fa676679a3ed391079a29f62781887563fa08c711bbc19875025272b`。

| 可引用的证据 | #58 的边界与依据 |
| --- | --- |
| JIT 权限和引擎入口 | 新普通、新 GPU 各自 `signature.log` 均有 verify-app success；`jit-signing.json` 对 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY` 的 declared、granted 均为 false。四包的 `profile.p7b`、`chain.cer` 分别同字节。直接从四份签名 HAP 提取 ELF，用 SDK llvm-nm -D 复核上表导入/导出关系仍存在。宿主、WebContent、liblagom-web 的 .text 均变；点击确认、WebContent 的实际 reason 与 active、重启后设置恢复仍属旧轮。 |
| 内存与生命周期 | Qt Core、Gui、Widgets、OHOS 平台插件同字节，可引用其静态实现。注册通知的 libLadybird、转发的 liblagom-webview、执行网页路径的 WebContent 与 liblagom-web 均有 .text 差异。旧 PSS 差值、原 PID 裁剪和像素恢复只对应 #57 的那一轮。 |
| GPU 中文输入与合成 | 四个 Qt 运行库及九个插件逐成员相同，包括 libqohos（SHA-256 `f060d924333498d1b520fdc0972eb1cf54f832f80893fa9b2ef0eb57b07a7e74`）；GPU 的 libohangle-egl 也相同。libohangle-gles、GPU Compositor、宿主输入事件处理所在库与 WebView 的 .text 均有差异。仅可复用相同插件或 EGL 库的成员证据。旧的三次组合、退格和重新切焦仍关联旧 GPU HAP。 |
| 文件、布局、亮屏及媒体 | 保存路径由 0058 直接改动，宿主、WebView、下载页均变；旧的公共文件内容、恢复和错误正文不能作为本轮包验收。最终构建根 `offline.log` 可独立支持主机夹具覆盖。布局/密度的调用方 libLadybird、亮屏的 liblagom-wakelock 以及四份 FFmpeg 库均有成员差异；旧的窗口截图、系统锁、解码和播放成绩保留原包归属。 |
| 其他可沿用成员 | 两版共同的 32 个相同 ELF 含四个 Qt 库、九个 Qt 插件、五个 Skia 库、OpenSSL、ICU 等。GPU 多一个相同 EGL 库。两版 `module.json`、`ets/modules.abc` 等 164 个非 ELF 成员相同，可沿用相应声明、资源或字节码的静态证据。 |

**逐成员复核。** 在最终 `verified-pair.json` 生成后，按两份回执中的绝对 HAP 路径重算整包和全部解压成员哈希，再逐行核对最终构建的 `pair/member-diff.tsv` 中 archive=signed 的 530 行 ELF/member 记录。普通与 GPU 验签原件分别在最终 `pair/ohos-browser/hap/release-evidence.wJorP6/package/`、`pair/ohos-browser-webgl-shared-gpu/hap/release-evidence.nN7p9u/package/`。全量 TSV SHA-256 为 `fffa38c5bd4125d15190d76c01eacf6e069b684103fc47839560043fa7d16dc2`，`pair/native-section-diff.tsv` 为 `79225413c8a7e05154b085b3f1f7bf492e04683b8c7838a7a3e776e9c55f8f0e`。后者记录 198 个 ELF；其中每版有六个成员仅发现文件支持的节内容在 Build ID note 有差异（含 libentry），均未计为同字节 ELF。独立按 ELF 节名比较 JIT、WebView、Compositor、亮屏与宿主的 .text 后得到上述判定。

在仓库根目录可离线重建全量对照，输出指向一个尚不存在的文件：

~~~sh
root=build/release58.WJ3dbzYU
out=$(mktemp -d)
python3 "$root/compare-pair.py" build/release54.ROdAiDe4/pair/verified-pair.json "$root/pair/verified-pair.json" "$out/member-diff.tsv" &&
  cmp "$out/member-diff.tsv" "$root/pair/member-diff.tsv"
~~~
