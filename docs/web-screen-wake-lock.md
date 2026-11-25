# 网页 Screen Wake Lock

基线为 Ladybird `d8ecca134`。安全上下文的 Window 可通过 `navigator.wakeLock.request()` 或 `request("screen")` 取得独立的 sentinel。重复读取 `navigator.wakeLock` 返回同一对象。接口由 WebIDL 生成器暴露给页面脚本。

首次检查时，文档非 fully active 或已隐藏会得到 `InvalidStateError`，Permissions Policy 禁用会得到 `NotAllowedError`。请求排队后失去活动状态会得到 `AbortError`。策略名为 `screen-wake-lock`，默认 allowlist 为 `self`，响应头与 iframe 的 `allow` 都走冻结版原有的策略解析器。本实现对通过安全上下文与策略检查的网页自动授权。权限查询使用同一条件。

一个文档的首个 sentinel 持有一个 `ScreenWakeLockHandle`，最后一个释放时归还。视频播放继续持有自己的 handle。WebContent 汇报页面引用计数从零变为一、从一归零的转换，Hub 汇总标签中各活动文档的宿主页。OHOS 窗口沿用 0041 的持有计数，首个持有者记录原值，最后一个释放时恢复；跨窗口移交标签时重新绑定窗口。窗口原本已常亮时无需写入系统。脚本收到的 sentinel 表示逻辑请求成功，系统是否实际点亮屏幕须另行观测。

显式 `release()`、隐藏、导航离开和关闭标签均释放相应的 sentinel，`released` 在派发可信的 `release` 事件前变为真。重复释放不会再次派发事件。页面重新可见后可重新申请。OHOS 应用隐藏或挂起时会向页面传播隐藏状态，恢复时采用各标签各自的可见状态。

在已重放补丁的冻结源码目录，从主机构建并运行回归：

```bash
ninja -C Build/release ladybird test-web
LADYBIRD_SOURCE_DIR="$PWD" Build/release/bin/test-web --test-path "$PWD/Tests/LibWeb" --temporary-profile -j 1 --per-test-timeout 90 -f 'Text/input/HTML/*screen-wake-lock*.html'
```

这个过滤器也包含冻结版的媒体回归。新增页面覆盖无媒体请求、同页双 sentinel、与视频重叠、导航和子帧移除、双标签隐藏与重新申请、关闭其中一个标签，以及跨源委托、响应头拒绝和非安全上下文。
