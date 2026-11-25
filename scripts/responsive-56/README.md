# #56 模拟器响应式采集（Avicenna）

每个签名包单独运行一轮。沿用持有者已独占的 Ladybird_2in1_26（127.0.0.1:15285），由持有者安装、核验 HAP、启动应用和管理实例。将安装身份回执、包 SHA-256、实例名与本轮输出放入同一新目录。手机能力提示、平板全屏和无法拖动的窗口应单列缺测。

在主仓根目录运行。示例使用空闲的 18656 端口，在已有转发表中确认该端口空闲。将浏览器项目窗口置于可容纳五档的工作区，保留足够高度。下面的服务只提供本目录的测试页。若需诊断快照，请在专用实例的冷启动入口传入所示参数。

~~~bash
HDC=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc
T=127.0.0.1:15285
RUN=$(mktemp -d build/emu56.XXXXXXXX)
python3 -m http.server 18656 --bind 127.0.0.1 --directory scripts/responsive-56 >"$RUN/http.log" 2>&1 &
server=$!
# 在持有者的 shell 中保存并核对转发表、建立本轮转发
"$HDC" -t "$T" fport ls >"$RUN/forward-before.txt"
if grep -qw tcp:18656 "$RUN/forward-before.txt"; then kill "$server"; exit 1; fi
"$HDC" -t "$T" rport tcp:18656 tcp:18656 || { kill "$server"; exit 1; }
trap '"$HDC" -t "$T" fport rm tcp:18656 tcp:18656; kill "$server"' EXIT
"$HDC" -t "$T" shell 'aa start -a QAbility -b moe.kiwi.ladybird -m entry --ps io.qt.appArgsJson '\''["--diagnostic-snapshots","http://127.0.0.1:18656/page.html"]'\'''
python3 scripts/responsive-56/find.py matrix "$RUN/matrix"
python3 scripts/responsive-56/find.py find "$RUN/find"
~~~

窗口须已展示页面的 VIEW56、BOX56、WAIT56。若已有应用实例忽略启动参数，在该项目窗口打开上面的本地 URL。五档沿用原 collect-responsive-window.py，另有 780×360 横屏；每档保存全屏原图、窗口裁图、loader、窗口表和恢复记录。工作区夹紧导致尺寸未达到时保留全部原件；在矩阵未达标时仍可独立运行 find。

查找专项在 页面实测 592 和 608 vp（各允许 ±2 vp） 两侧采集。每侧会输出 mark.jpeg 并等待一行 JSON。读取该轮全屏原图，量出可编辑文字区及上一个、下一个、关闭按钮的可见边界，按 field、previous、next、close 四个键分别填 [左,上,右,下]，单位为原始屏幕像素。可经持有者的标准输入管道交回。原图读不清或控件被遮挡时中止并保存阶段原件。标注描述可见范围；页面输入元素另外由 DOM 直接测量。脚本在每次操作前核对窗口 ID、PID、矩形与焦点。使用同一测试页的三处数字 74063 和逐阶段截图验证下一个、上一个、关闭，以及一次保持查询的跨断点拖动。

主机可独立回放，重新由原始 JPEG 识别文字。find 回放核对页面实际 CSS 输入矩形及可信点击位置、全屏物理点击、实际内容宽度、按钮状态和原窗口恢复。OCR 或窗口证据不足时保留失败，不计通过。申请宽度和系统报出的整窗宽度不能代替页面内容实宽。

~~~bash
python3 scripts/responsive-56/find.py matrix-replay "$RUN/matrix"
python3 scripts/responsive-56/find.py find-replay "$RUN/find"
~~~
