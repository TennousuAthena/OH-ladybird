# 旧普通签名包的公共目标另存诊断

在 API 26 二合一模拟器用旧普通 HAP（SHA-256 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`）两次长按附件链接、选择 Save Link As 并在系统选择器确认。两次 about:downloads 都显示完整错误 `Unable to save downloaded file: rename: Permission denied (errno=13)`。HTTP 附件返回 200，公共文件预期 22 字节，两次实读均为 0。

首轮 picker 实际返回 `file://docs/storage/Users/currentUser/Download/ladybird-3e9e6e9cf038.txt`。应用目标路径就是该 URI 的路径部分。暂停 HTTP 响应尾部后，宿主在对应的公共下载目录同时读到空目标及已写入 1 字节的临时源 `ladybird-3e9e6e9cf038.txt.1.a845f72d-54ed-4bfb-943d-57784f9452f3.download`。通过 DevEco 应用调试入口在该轮实际 RequestServer（getpid=5852）打开同一目标，先 O_WRONLY 后 O_RDONLY，均取得 fd 35，均成功 close。两次均未使用创建、截断或写数据操作。额外 errno 符号查询无法解析，两次成功返回和下载页失败 errno 分别有原件。保存瞬间的 rename 调用 PID 未做系统调用追踪。

第二轮目标为 `ladybird-1e9dbad9d5bc.txt`；同目录源是 `ladybird-1e9dbad9d5bc.txt.1.35616f57-170c-4b60-8721-4d35885bd1b9.download`。在目标和源同时存在时，shell 从公共别名 `/storage/media/100/local/files/Docs/Download/` 对两个文件分别取 stat/statfs，st_dev 同为 0，fsid 同为 `275c2e88d442186c`，inode 分别为 2305843009214109416 和 2305843009214109446。进程 mountinfo 中两条应用路径都位于 /storage/Users/currentUser 的 sharefs 挂载（0:42）。文件操作证据支持同目录替换遭拒，且允许持有该授权的进程直接打开公共目标。

两次空文件均已按本轮 token 和哈希核对后移除，调试服务文件和自建转发已清除。02:01:05（香港时间）模拟器已关闭。[独立原件包](evidence/emulator-functional-54.tar.gz) 共 475,974 字节，SHA-256 为 `4885a520062578e55bdbb5343498acab2c95c0770d7e5b2d035a291db60388ec`。共享工作区交接副本位于 `build/files-49-handoff/gauss-54.md`。

在仓库根目录执行以下命令，最后一步应报告旧包预期 22 字节、实读 0 字节并以状态 1 返回。修订双包须逐包重新安装、记录 HAP 摘要和 picker 回执；只有从授权公共目标回读的文件逐字节等于本轮附件才可通过。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-functional-54.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 scripts/verify-public-save.py "$d/save4"
~~~

## #57 修订双包的同名另存

普通包和 GPU 包均待签名产物与模拟器实测。#54 的两次操作使用了不同的文件名，errno=13 只属于旧普通包的 rename 失败。

每包单独生成一个随机文件名。先回读公共 Download 目录，确认没有带该轮标记的条目。三次响应都建议同一个附件名，正文分别包含轮次 A、B、C，预先保存三份附件和 SHA-256。

| 操作 | 选择器中的实际动作 | 判定所需的原件 |
| --- | --- | --- |
| A 首次另存 | 接受建议文件名 | 记录完整返回 URI。在 HTTP 响应尾部仍暂停时读取公共路径的存在性、大小和 inode；完成后回读文件并与 A 逐字节比较。 |
| B 连续同名另存 | 再次打开同一建议名，直接保存，记录重名提示和所点选项 | 独立记录第二次回调，即使 URI 与 A 相同。对照 A 原路径和 B 实际授权路径的前后哈希、inode 与目录新增项，区分自动改名、沿用原路径及拒绝。 |
| C 显式选择已有文件 | 在列表中实点 A 创建的非空文件，保留含完整文件名的控件树、点击位置、选择结果和确认框 | 比较选择前、回调后暂停传输时、完成或报错后三次回读，判别选择器是否先截断或重建，以及浏览器最终写入了哪份内容。若拒绝，保存下载详情截图和完整错误原文，errno 按实际暴露值记录。 |

每步绑定 HAP SHA-256、当前 UI PID、附件哈希和单次 picker 回调。若系统在确认前拦截而没有返回 URI，记录拦截界面。若回调时目标已为空，记录当时的大小与 inode，保留进入选择器之前的非空原件。公共路径按本轮回调定位，自动改名由 URI 和目录实读共同确认。每步结束都检查本轮公共及应用临时残片，三步完成后才核对并移除本轮自建目标。若 A 未产生非空文件，C 使用另行记录内容和哈希的本轮自建非空文件，或列为未测。
