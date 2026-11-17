# 阶段 2：鸿蒙安装资源

更新：2026-10-05。

## 签名资源与沙箱访问

原版 Qt 的资源复制目标生成 46 个文件，共 2,258,890 字节，包括字体、图标、主题和内置页面。逐文件 SHA-256 清单保存在 `build/stage1/resource-catalog.json`。

首次将文件放入 HAP 的 `resources/rawfile/Lagom`，包内内容校验通过，但 UI 和 ISOLATED ImageDecoder 的四个候选文件路径全部返回 ENOENT。此包的资源运行检查为 FAIL，记录保存在 `resource-first-runtime`，没有标记为成功。

按照当前 Qt OHOS 的安装资源布局，改为 `resources/resfile/Lagom`。真机实际可读取的目录为：

```text
/data/storage/el1/bundle/entry/resources/resfile/Lagom
```

UI 和三个正式 ImageDecoder 子进程逐文件读取全部内容、核对长度与 SHA-256；46 个文件全部匹配。三个子进程使用不同的独立 UID。四个进程的 `fstat` 均成功，46 个文件的 `O_WRONLY` 打开均被拒绝；探针没有写入或截断资源。

全套检查两次各 **32 项 PASS**，包含冷启动复核及既有 LibWeb CPU 页面、正式 ImageDecoder IPC、错误拒绝和生命周期检查。

## 保存的构建产物

- HAP：`build/stage1/artifacts/resource-resfile-signed.hap`
- 大小：236,394,790 字节
- SHA-256：`8c8b73d843d4c90e422ba2275c56ca34641fea055e76332f9fe9f1f10a484e46`
- 92 个 ARM64 ELF：静态依赖闭包、无 RPATH、签名验证 PASS。
- 打包后的 92 个库与实际构建原件比较关键 ELF sections，全部匹配。
- 包内 46 个资源文件与上游资源复制清单逐文件比较，全部匹配。
- 构建与资源记录：`resource-resfile-artifact.json`、`resource-resfile-native-libraries.json`、`resource-resfile-packaged-resources.json`。
- 真机记录：`resource-resfile-runtime` 和 `resource-resfile-runtime-repeat`。

以上路径均相对于 `build/stage1/`，HAP 已保存，后续构建使用独立名称。

## 后续接入

正式浏览器导航、服务拓扑、系统 CA 和完整输入闭环仍待完成。

## 原版资源接口

已将安装目录接入 `WebView::platform_init` 与原版 `Core::Resource`。UI 与三个独立 UID 的正式 ImageDecoder 均通过：

- 全部 46 个 `resource://` URI 经实际 `MappedFile` 映射，长度和 SHA-256 匹配。
- 原始 URI、实际 filesystem path 与 file URL 对应正确。
- 缺失资源被拒绝；超出文件范围的映射返回 EINVAL，拥有的 FD 被关闭。
- 资源目录查询返回上游资源清单中的两个字体文件。

隔离进程的实际目录迭代返回 EACCES，不能直接枚举该目录。安装资源的目录名称查询因此使用构建时生成的签名资源索引，范围限定在本应用已知的安装资源树；文件打开、stat 与映射继续执行实际系统调用。记录中的 `resourceDirectorySource` 明确标注 `signed build resource catalog`，没有把系统目录枚举标记为成功。

资源接口 HAP：`build/stage1/artifacts/resource-index-signed.hap`，236,410,685 字节，SHA-256 `bad1ebf9f3a957a1b678aef85eb3dc331ae1b5dd6cdd5bfb7eaf60d752b3d5a3`。92 个库、签名、资源打包内容和 92 份实际原件的 ELF sections 比较通过。真机两次全套检查均 **34 项 PASS**；证据保存在 `resource-index-artifact.json`、`resource-index-runtime` 与冷启动复核目录 `resource-index-runtime-repeat`。

## 密封共享内存映射

正式字体服务通过带写入密封的 memfd 传递目录和字体。真机对此类 FD 的 `fstat` 返回 EACCES；只读 `MAP_SHARED` 返回 EPERM。OHOS 的 MappedFile 适配在元数据被拒绝时，通过真实 `lseek` 查询长度并恢复文件偏移；只读共享映射返回 EPERM 时，先实际查询并确认 `F_SEAL_WRITE`，再尝试只读 `MAP_PRIVATE`。其他错误继续返回，范围和溢出检查保留。

UI 与三个独立 UID 的 ImageDecoder 验证了密封 memfd 的 64 字节全量映射、非页对齐切片、原始文件偏移保持、越界 EINVAL 与 FD 关闭，以及不可 seek 的 pipe 拒绝。两次全套检查各 **36 项 PASS**，第二次包含冷启动。冷启动首次采集读到旧 PID 的记录另存于 `resource-sealed-mapping-runtime-repeat-startup-race`，没有计为通过。

保存的 HAP：`build/stage1/artifacts/resource-sealed-mapping-signed.hap`，236,423,389 字节，SHA-256 `2fa283837eb2f6b38cc393bace42c7a804cb70683d0b6a58f7160865f5224958`。92 个库、46 个资源、签名和实际原件 ELF sections 比较通过；完整指纹见 `resource-sealed-mapping-artifact.json`，运行报告见 `resource-sealed-mapping-runtime` 与 `resource-sealed-mapping-runtime-repeat`。这项结果尚不能代表原版浏览器字体和页面集成通过。
