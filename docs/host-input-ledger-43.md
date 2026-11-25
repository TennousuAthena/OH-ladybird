# 主机输入台账（#43）

窗 676 的 23:27:28 事件落在两份 guard 回执之间。新台账只能证明启用之后、经过项目入口的命令。那次输入的操作者仍未知。

## 持机者入口

在首次准备和浏览器启动之前，用同一个外层驱动串起准备、两轮之间的等待、采样和交还。驱动须等自己启动的后台工作及恢复动作结束才退出。以下三个变量分别指定实际 HDC 的绝对路径、新证据目录和持机者的驱动脚本。主机 Python 需能导入 psutil，受控 Python 子进程需支持 sys.orig_argv（Python 3.10 起）。

~~~sh
python3 scripts/host_input_ledger.py run --output "$EVIDENCE" --hdc "$HDC" -- python3 "$HOLDER_DRIVER"
python3 scripts/host_input_ledger.py verify "$EVIDENCE" --require-before-start
~~~

直接运行原有的 run-input-guard.py 也会在第一次 HDC 校时之前启用台账，保存到与 guard 输出同级的「输出名-host-input」目录。嵌套 guard 复用外层台账。每轮分别启动的 guard 只覆盖各自运行期，轮间、首次准备和最终交还需由同一外层驱动覆盖。

## 首次启动与回放

首次执行项目常用的 HDC shell aa start（含分开的 argv、单字符串，以及 date +%s%3N && aa start）前，工具先核验前序快照及至少一次工具派发，将事务一致的前缀写入 before-first-start.jsonl 并同步落盘，然后登记这次启动并 exec。前序流水为空就阻止启动。其他启动方式由驱动在其前执行下列命令，检查退出码为零才继续。已经打开的页面或既有进程不能据此取得启动前覆盖。

~~~sh
python3 scripts/host_input_ledger.py verify "$OH_LADYBIRD_HOST_LEDGER" --save-before-start
~~~

ledger.sqlite 保存开始和结束快照、Python 进程记录和派发原件。每条进程记录保留主机墙钟、单调钟纳秒、PID、PPID 及 argv 数组。快照另含系统报告的进程创建时间。派发另含 cwd 和实际工具路径，在同一 PID 替换成工具前提交事务。工具执行结果和设备侧输入投递仍须核对原命令回执与设备日志。可用以下只读命令逐行查看原件。

~~~sh
sqlite3 -readonly "$EVIDENCE/ledger.sqlite" 'SELECT seq, kind, evidence FROM events ORDER BY seq;'
~~~

## 覆盖边界

- 项目的 Python subprocess 入口（含 run、Popen、check_output、call）支持 PATH 和绝对路径的 hdc、uitest，并保存 argv 参数边界。设备侧 uitest 的命令原样保存在 HDC argv 内。Shell 的 PATH 和安装脚本的 $HDC 入口使用同一记录流程，shell 代理记录自身收到的工具路径及全部参数。
- 快照列出采集者、可见的 hdc/uitest，以及同一用户以 Python、sh、bash、zsh 直接运行的本仓 .py/.sh 文件。快照期间已退出的进程可能采不到。开始和结束之间的短命工具依靠派发流水；继承环境的 Python 在启动时另记进程行。进程快照不等于全机持续 exec 审计。
- 未纳入外层驱动的终端、IDE、已运行的 watch/broker、原生程序直接 exec、shell 硬编码真实工具绝对路径、清除环境或关闭 site 初始化的解释器，以及物理输入，均在持续流水覆盖范围外。遇到这些并行来源，输入归属保留未知。主机守卫不会接管既有进程。
- verify 默认要求完整的开始和结束快照及非空工具流水，现场查看用 --live。最终验收须带 --require-before-start，逐行比对封存长度和原始事务前缀。缺行、缺快照、缺参数或封存件不符均拒收。外层 run 收到中断会向持机驱动发送 SIGINT 并等待清理，退出码 130 作废该轮，完整的清理流水仍可回放。所有原件存于新建的私有目录，包含完整命令参数，交接时保留本地访问权限。
