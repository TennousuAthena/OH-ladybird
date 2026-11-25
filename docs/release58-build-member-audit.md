# #58 最终签名双包构建与逐成员来源复核

2026-11-26，主机。最终产品提交为 `4d7ca76bf0c29ec8fc38cb3beb26f91f90157064`，父提交为中间包 `056f8c70091180f27384f4160f5351a4b7f10069`。普通包和 GPU 包使用同一干净检出，按此顺序各构建一次，正式入口退出 0。下列数字仅描述交付字节及构建验证。

| 配置 | 中间签名 HAP SHA-256 | 最终签名 HAP SHA-256 | 最终字节数 |
| --- | --- | --- | ---: |
| 普通 | `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520` | `a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc` | 259625110 |
| GPU | `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` | `aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81` | 266548244 |

工作目录为 `build/release58.WJ3dbzYU/`。启动回执为 `start-receipt.json`，整对回执为 `pair/verified-pair.json`，其中逐版给出 HAP 及验签目录的绝对路径。相对该目录，HAP 位于 `pair/<配置>/hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap`，配置依次为 `ohos-browser`、`ohos-browser-webgl-shared-gpu`。

## 产品来源与签名

相对父提交仅新增 `patches/ladybird/0058-ohos-picker-replace.patch`，Git blob 为 `3971ae9d402be4684c966974402489ca83e39e57`，与 Gauss 提交 `4cc48ef318cbafdaf66ca7e4024b40e25acc6ee9` 一致。同提交的离线测试从独立副本运行，12 项中文诊断及 8 个文件场景通过，原件为 `offline.log`。根 CMakeLists.txt、docs/build-and-package.md 和 assets/harmonyos/launcher/ 的产品树均与父提交一致。50 个补丁在冻结上游 `d8ecca1344ade9afc29c14992333cc32b5cabc9d` 匹配。

两份最终 HAP 的实算 SHA-256、验签归档、分离符号索引及包内 Qt 回执一致。普通、GPU 的 ThinLTO 单元分别为 2486/2738、2488/2742，各有 16 条 Cargo release 规则。两包 SDK verify-app 成功。两代对应配置导出的证书链与 profile 字节相同，两份 HAP 签名块均改变。主机验签工具 hap-sign-tool.jar 的构建前后 SHA-256 均为 `a434b6747e6c5d0b14e73837a46b39f4816ab25b42d1833d6f767bf867cf616d`；两代双包均无 .jar 成员。

## 签名 HAP 逐成员结果

按配置、完整成员路径及解压字节的 SHA-256 一一比较。普通包 264 个成员、GPU 包 266 个成员均一一对应，新增和移除均为零。

| 成员分类 | 普通 | GPU |
| --- | ---: | ---: |
| SHA-256 相同，可沿用该成员字节身份 | 196 | 197 |
| 其中 ELF 相同 / 改变 | 32 / 66 | 33 / 67 |
| 非 ELF 相同 / 改变 | 164 / 2 | 164 / 2 |
| 改变的 ELF 中 .text 字节也改变 | 60 | 61 |
| 改变的 ELF 中 .text 相同 | 6 | 6 |

两版改变的非 ELF 成员都是下载页与 `.pages.info`。两代实际打入包的下载页分别与各自已应用补丁的上游源码 `Base/res/ladybird/about-pages/downloads.html` 逐字节相同，SHA-256 从 `cae697c921591b2eebb49921da92e1cd007e9323d9723c42f2347b87d5a6f389` 变为 `a7c597f94147af4bc3fc195f6e9835e2a5638ee296e3c5463574ce2d2e4ced3a`。`.pages.info` 的具体变化原因未证实。

两版各有 6 个整库哈希不同的 ELF，在按名称比较的文件支持节中仅 GNU Build ID note 变化。其余改变的 ELF 均有 .text 差异。节清单保留每个库的两份完整 SHA-256。链接布局、生成标识或编译路径的影响，单凭两轮产物不能逐项确定；只沿用整成员哈希相同的字节身份。运行时验收仍按最终 HAP 身份取证。

签名块、ZIP 中央目录、结束记录和本地头各自计算摘要。普通包 195 个、GPU 包 196 个本地头的全部差异仅在 DOS 时间日期四字节。该结论只覆盖相应本地头；不能据此将 ELF、签名块或整个 HAP 的差异归为时间戳。

## 可离线复核的原件

- [签名及未签名 HAP 逐项 SHA-256](evidence/release58-hap-member-diff.tsv.gz)，4,250 行数据，压缩件 SHA-256 为 `008744e0cf15f6acc51cbca0a1247a4f0a3275b72167448562ac78d8e72a656f`。按 archive=signed 和 class=ELF、member 筛选即可复算成员计数。封装、压缩载荷和签名块单列。
- [198 个原生库的节差异](evidence/release58-native-sections.tsv.gz)，压缩件 SHA-256 为 `46ef371f3a755ed123c812db85fb21fff3424dd49a51e4039dbf25ae188f984e`。最后一列列出文件中实际占有字节且摘要不同的 ELF 节；整库身份始终取完整成员的 SHA-256。
