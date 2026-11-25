# JIT 签名变体

普通版和 GPU 版共用同一签名变体选择方式。常规构建不设置 `OH_LADYBIRD_JIT_SIGNING_PROFILE`，清单省略 `ohos.permission.kernel.ALLOW_EXECUTABLE_FORT_MEMORY`。性能设置中的 JIT 开关只表达用户意愿，不能授予系统权限。

## 申请前核实适用范围

华为《JSVM-API 申请 JIT 权限指导》面向 JSVM。Ladybird 使用自带的 LibJS。应用持有人应先向 AGC 核实该引擎及隔离 WebContent 进程的内存分配方式是否在可授权范围内。申请材料应写明应用标识、使用自有引擎的具体场景、为何需要该权限、默认关闭和用户确认流程、坚盾守护下的解释器回退，并为审核准备场景演示视频。正式材料以 AGC 对此应用的要求为准。

## 使用获批的签名配置

获批后由应用持有人更新对应类型的 profile，在 DevEco 为同一应用配置匹配的证书与签名材料。将构建配置保存在版本控制之外。默认产品的签名配置应使用绝对路径引用 profile，避免模板复制后改变相对路径含义。签名配置内含私密材料，无需贴入报告。

从仓库根目录运行。参数为 DevEco 的构建配置路径，配置中的 profile 才是 AGC 签发的 p7b。

    export OH_LADYBIRD_JIT_SIGNING_PROFILE=/absolute/path/to/browser-acl-build-profile.json5
    node scripts/verify-jit-signing.cjs configure "$OH_LADYBIRD_JIT_SIGNING_PROFILE"
    bash scripts/build-browser-release-pair.sh build/jit-authorized-pair

脚本先按默认产品选择 profile，用 SDK 验签并检查包名和 ACL。验证通过后才生成带权限声明的 HAP 配置。签包校验从实际 HAP 取清单和内嵌 profile，生成 `release-evidence.*/package/jit-signing.json`。授权变体应同时报告 `granted=true` 和 `declared=true`。还原常规变体时先运行 `unset OH_LADYBIRD_JIT_SIGNING_PROFILE`，并使用新的输出目录。

要确认实际生效，开启性能设置中的 JIT，重启后核对本次 WebContent 启动记录里的 `libJsJit.requested`、`active` 和 `reason`。获批 profile 仅证明签名侧授权；若进程报告不可用，按其原因记录解释器回退。现有无 ACL 的调试签名可验证默认包和拒绝路径，授权正例须有匹配的签名材料才能验收。
