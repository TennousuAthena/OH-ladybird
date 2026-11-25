# 二合一模拟器原生窗口亮屏正对照

2026-11-26 在 API 26 的 Ladybird_2in1_26（127.0.0.1:15285）实测。已安装的独立无权限探针 moe.kiwi.wakecontrol53 从自身主窗取得 ID 85，PID 10512。ArkUI 按钮进入 N-API 后，使用与浏览器相同的 OH_WindowManager_GetWindowProperties 和 OH_WindowManager_SetWindowKeepScreenOn。每次点击均核对系统焦点窗口属于该 PID。探针 HAP 为模拟器可安装的无签名包，SHA-256 为 `1ee0ab2bc4e57608840b1321e3b9881556d4aa208b32c6bab6b324b758a2f244`。

| 真实按钮操作 | 属性前 → 后 | setter 返回 | 系统 SCREEN 总数 | 本窗活动锁 |
|---|---|---|---:|---|
| 初值读取 | false → false | 未调用 | 0 | 无 |
| 申请 | false → true | 0 | 1 | windowLock_85_644891，state=1 |
| 独立复读 | true → true | 未调用 | 1 | 同名，state=1 |
| 归还 | true → false | 0 | 0 | 同名，state=0 |
| 恢复复读 | false → false | 未调用 | 0 | 同名，state=0 |

全部 getter 返回 0。只读操作在原始 JSON 中以 setResult=-1 表示跳过 setter。系统服务代持锁，表中 PID 为 1471。旧脚本精确匹配无后缀名字，原始 *-result.json 因此把活动字段记作 false。修订后的回放从原始锁表按完整窗口号、可选十进制后缀和活动状态重新计算。#51 双包四场景共 12 份原表按此判据重读，均无活动本窗锁。该正对照隔离了系统接口和锁表采集；旧包 Qt 窗口 ID 路径另见[产品侧审计](ohos-native-interface-audit-55.md)。

探针已卸载，卸载后包查询失败且无进程。02:01:05（香港时间）主机 8 个模拟器均停止，15285 无监听。[独立原件包](evidence/emulator-functional-53.tar.gz) 含实际 HAP、源码、构建日志、五组 API/系统转储、卸载和释放回执；582,255 字节，SHA-256 为 `e2e6157061bc532ade63cfe6cbc3ed4a1d3e5ba8490ceb4cf67855e43213447b`。仓库根目录离线复核：

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-functional-53.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 "$d/replay.py"
~~~
