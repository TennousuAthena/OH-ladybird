# JIT 签名变体

普通版和 GPU 版共用同一签名变体选择方式。常规构建不设置 `OH_LADYBIRD_JIT_SIGNING_PROFILE`，支持 2in1、平板和手机，清单省略 JIT 受限权限。性能设置里的开关保存用户意愿，实际状态由本次 WebContent 回报。

## 申请前核实适用范围

华为《受限开放权限列表》（本机文档 `restricted-permissions.md` 第 455–490 行）把应用自带 JavaScript 引擎列为 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY` 的适用场景，设备范围为 PC/2in1 和平板。授权变体因此只面向 2in1 和平板。应用已有手机分发时需拆分包体，并在权限申请中注明。第 492–510 行描述系统 JS 引擎的 FORT 权限，第 742 行起描述更新 FORT 内存的另一项权限。本项目授权变体只申请自带引擎所需的一项。早期候选 9c1009cd 验证的是未授权时的用户界面和解释器回退。

应用持有人可按以下清单准备 AGC 申请。

1. 使用已完成实名认证的个人或企业开发者账号，选择与待签名 HAP 一致的应用和包名。
2. 权限选择 `ohos.permission.kernel.ALLOW_WRITABLE_CODE_MEMORY`，支持设备只勾选 PC/2in1 和平板。已有手机分发的应用在备注中说明分包方式。
3. 在业务说明中写明网页进程使用自带 LibJS 执行网页脚本，JIT 默认关闭，用户确认风险后手动开启，重启时重新检查授权与安全模式。坚盾守护模式或代码安装失败时使用解释器。
4. 华为权限目录给出的预计审核时间为三个工作日内反馈。获批后下载与应用及设备分发范围匹配的 profile，再按下节重签。

尚未在有权限的签名下验证。用户可在实际生效后自行评估鸿蒙设备上的性能。[华为受限开放权限列表](https://developer.huawei.com/consumer/cn/doc/harmonyos-guides/restricted-permissions)

## 使用获批的签名配置

获批后由应用持有人更新对应类型的 profile，在 DevEco 为同一应用配置匹配的证书与签名材料。将构建配置保存在版本控制之外。默认产品的签名配置应使用绝对路径引用 profile，避免模板复制后改变相对路径含义。签名配置内含私密材料，无需贴入报告。

从仓库根目录运行。参数为 DevEco 的构建配置路径，配置中的 profile 才是 AGC 签发的 p7b。

    export OH_LADYBIRD_JIT_SIGNING_PROFILE=/absolute/path/to/browser-acl-build-profile.json5
    node scripts/verify-jit-signing.cjs configure "$OH_LADYBIRD_JIT_SIGNING_PROFILE"
    bash scripts/build-browser-release-pair.sh build/jit-authorized-pair

脚本先按默认产品选择 profile，用 SDK 验签并检查包名和 ACL。验证通过后才生成带权限声明的 HAP 配置。签包校验从实际 HAP 取清单和内嵌 profile，生成 `release-evidence.*/package/jit-signing.json`。授权变体应同时报告 `granted=true` 和 `declared=true`。还原常规变体时先运行 `unset OH_LADYBIRD_JIT_SIGNING_PROFILE`，并使用新的输出目录。

要确认实际生效，开启性能设置中的 JIT，重启后核对本次 WebContent 启动记录里的 `libJsJit.requested`、`active` 和 `reason`。获批 profile 仅证明签名侧授权；若进程报告不可用，按其原因记录解释器回退。现有无 ACL 的调试签名可验证默认包和拒绝路径，授权正例须有匹配的签名材料才能验收。
