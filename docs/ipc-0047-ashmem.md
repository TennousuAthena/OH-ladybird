# 0047 鸿蒙大消息传输

冻结 0045 的 Speedometer 结果页会发送 76,125 字节的负载。0047 仅替换鸿蒙 LibIPC 大消息的底层存储。超过 65,536 字节时，发送端打开系统 ashmem 设备，设置长度，通过共享映射写入，解除映射后将映射权限收紧到只读，再用原套接字发送 FD。

C++ 与 Rust 调用同一份区域创建和校验代码。接收端通过字符设备类型和设备号确认 FD 来自系统 ashmem，通过驱动查询精确长度和只读保护，再用带偏移的读操作复制到进程私有缓冲。长度查询保留内核返回的长整数，以覆盖无符号 32 位消息长度。接收端拒绝错误 FD、提前到达的文件尾和长度不符的区域。消息仍可携带 16,000 个应用附件，区域 FD 单独占最后一个位置，未解析字节仍受 128 MiB 限制。连接鉴权和帧解析沿用冻结实现。

## 主机复测

在 Apple Silicon 上运行以下命令。它从候选原生构建的 C++ 对象链接测试对端，并交叉编译 Rust 的鸿蒙测试二进制。每次复测指定新的输出目录。

    python3 scripts/test-ohos-ipc-ashmem.py --native build/ipc-0047/native --kernel build/ipc-0047/host/Image --busybox build/ipc-0047/host/root/bin/busybox --output build/ipc-0047/retest-01

虚拟机只使用串口，使用 Android Common Kernel 5.4 arm64 的内置 ashmem 驱动与 Alpine 3.22 aarch64 静态 BusyBox。内核 Image 的 SHA-256 为 641cec0c33280e58f8a2db43f94974262855be9e6bbb9c5d3b7d7981613cabae，BusyBox 为 a6bb1e6e349cbdfa690a78cd0017413c5446bdae02ee003ceb682d4ae1a004ff。

常规测试覆盖收发限额、错误 FD、短区域、顺序与队列清理。互通测试另外启动 UID 21001 的 C++ 进程与 UID 21002 的 Rust 进程。C++ 连续发送 65,535、65,536、65,537、76,125、1,048,576、1 字节的消息，各附一个带序号的管道 FD。Rust 修改所有负载字节并回传附件。C++ 逐字节校验回复，并读取管道验证附件归属。

## 普通包候选

本次候选基于冻结 0045 普通包和对应的依赖、对象及资源，源码位于 `.local/src/ladybird-ipc-0047`。交叉构建覆盖 LibIPC 和四个依赖 Rust IPC 的静态库，并重新链接对应的 Gfx、Compositing、Web 和 Compositor 产物。Hvigor 在 `build/ipc-0047/hap` 下独立打包签名。

候选文件为 `build/ipc-0047/hap/entry/build/default/outputs/default/entry-default-signed.hap`，SHA-256 为 3e612f90652811fd11f4e61c7031a7e990bd9bddf13eb67d25631cf39f4afb62。签名、原生库和资源校验记录保存在 `build/ipc-0047/verification`。实机验收由设备操作者在同一冻结条件下打开 Speedometer 结果页，确认分数显示、相关进程存活，并核对本轮大消息接收日志。
