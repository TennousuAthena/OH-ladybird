# 0051 内存告警的主机复验

在移植仓库根目录运行。需要带 QtCore 的主机 Qt 6.12、CMake 和 C++20 编译器。

    cmake -S scripts/memory-pressure-0051 -B build/0051-host -DCMAKE_PREFIX_PATH="$PWD/.local/qt-host-6.12.0"
    cmake --build build/0051-host
    ctest --test-dir build/0051-host --output-on-failure

测试编译实际的 OhosMemoryPressureObserver，以桩提供应用环境回调，用另一个线程发送通知，由真实 Qt 事件循环执行缓存释放回调。覆盖 0、1、2、4、5、6 六档告警，验证同批重复通知合并，隐藏或未知级别跳过，析构时注销并丢弃排队和迟到通知。该检查覆盖线程和生命周期；鸿蒙系统投递、缓存释放量及恢复重绘需要另取设备证据。
