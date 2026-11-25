# 旧普通签名包的公共目标另存诊断

在 API 26 二合一模拟器用旧普通 HAP（SHA-256 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`）两次长按附件链接、选择 Save Link As 并在系统选择器确认。两次 about:downloads 都显示完整错误 `Unable to save downloaded file: rename: Permission denied (errno=13)`。HTTP 附件返回 200，公共文件预期 22 字节，两次实读均为 0。

首轮 picker 实际返回 `file://docs/storage/Users/currentUser/Download/ladybird-3e9e6e9cf038.txt`。应用目标路径就是该 URI 的路径部分。暂停 HTTP 响应尾部后，宿主在对应的公共下载目录同时读到空目标及已写入 1 字节的临时源 `ladybird-3e9e6e9cf038.txt.1.a845f72d-54ed-4bfb-943d-57784f9452f3.download`。通过 DevEco 应用调试入口在该轮实际 RequestServer（getpid=5852）打开同一目标，先 O_WRONLY 后 O_RDONLY，均取得 fd 35，均成功 close。两次均未使用创建、截断或写数据操作。额外 errno 符号查询无法解析，两次成功返回和下载页失败 errno 分别有原件。保存瞬间的 rename 调用 PID 未做系统调用追踪。

第二轮目标为 `ladybird-1e9dbad9d5bc.txt`；同目录源是 `ladybird-1e9dbad9d5bc.txt.1.35616f57-170c-4b60-8721-4d35885bd1b9.download`。在目标和源同时存在时，shell 从公共别名 `/storage/media/100/local/files/Docs/Download/` 对两个文件分别取 stat/statfs，st_dev 同为 0，fsid 同为 `275c2e88d442186c`，inode 分别为 2305843009214109416 和 2305843009214109446。进程 mountinfo 中两条应用路径都位于 /storage/Users/currentUser 的 sharefs 挂载（0:42）。文件操作证据支持同目录替换遭拒，且允许持有该授权的进程直接打开公共目标。

两次空文件均已按本轮 token 和哈希核对后移除，调试服务文件和自建转发已清除。02:01:05（香港时间）模拟器已关闭。[独立原件包](evidence/emulator-functional-54.tar.gz) 共 475,974 字节，SHA-256 为 `4885a520062578e55bdbb5343498acab2c95c0770d7e5b2d035a291db60388ec`。共享工作区交接副本位于 `build/files-49-handoff/gauss-54.md`。

在仓库根目录执行以下命令，最后一步应报告旧包预期 22 字节、实读 0 字节并以状态 1 返回。修订双包须逐包重新安装、记录 HAP 摘要和 picker 回执；只有从授权公共目标回读的文件逐字节等于本轮附件才可通过。

~~~sh
d=$(mktemp -d) && tar -xzf docs/evidence/emulator-functional-54.tar.gz -C "$d" && (cd "$d" && shasum -a 256 -c SHA256SUMS >/dev/null) && python3 scripts/verify-public-save.py "$d/save4"
~~~
