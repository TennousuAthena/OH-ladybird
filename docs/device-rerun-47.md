# HAD-W32 真机续跑手册

**用户交机前的五步**

1. 解锁设备。
2. 接上交流电源。
3. 打开系统设置的「显示和亮度」，开启自动亮度。
4. 确认附近耳机已关机或已断开连接。
5. 在「设置 → 开发者选项 → 无线调试」确认开关已打开，且设备与主机在同一网络。也可以接 USB。已连接目标通过身份核对即可免输地址；仍不可达时，把此页显示的当前 IP:端口发给持机者。

**连接状态（2026-11-26，香港时间）。** 最后一份有效轮询于 00:22:32 完成。从 00:57:30 至 06:57:31 连续 13 轮返回 E001005（旧轮询 9 轮，五服务轮询 4 轮）。此时电源、亮度、焦点和空闲时长均未知。连续三轮 E001005（首尾约 60 分钟）提示检查连接。用户已解锁、接电并完成第五步后仍不可达，优先核对无线调试地址或端口是否已变；此前也可能因设备休眠、关机或网络中断而失联。用户只需把当前无线调试地址发给持机者。

轮询优先使用用户指定的 `192.168.2.121:40679`。每 30 分钟至多查一次已连接目标列表，列表不能发现尚未连接的新端口。仅当恰有一个目标、型号为 HAD-W32，且单机标识与可信归档一致时才允许自动换址；缺标识、目标不唯一或身份不符就继续等。换址应在回执留存新目标，并重新取得两轮完整准入回读。

**持机者接手新地址。** 轮询使用本机「关于本机」历史归档中序列号的 SHA-256 核对身份。用户无需提供序列号。新端口尚未出现在 HDC 已连接目标列表时，持机者仅对用户发来的当前地址建立连接，或使用已接好的 USB。随后等原定轮询核实唯一目标、型号和单机摘要，并重新取得两轮完整合格回读。无人值守时不会扫描网段或尝试陌生地址。[最后可达读数、失败原件与身份来源](evidence/holder69-host.md)

**#64 持机者准入。** 唯一持机轮询每 30 分钟按原定时刻读 BatteryService、PowerManagerService、DisplayPowerManagerService、WindowManagerService 和 AudioPolicyService（`-d`）。最后一项保存策略原表，提取唯一最高优先输出。连续两轮都须是 AC（两读至少相隔 5 分钟）、AWAKE、ScreenOffTime=-1ms、非锁屏焦点、自动亮度 ON，并用单调时钟证明 Last Refresh 至少 10 分钟不变、Last Screen Off 同值。实际取两轮完整原件，间隔约 30 分钟。任一读失败或不合格从下轮重新累计。

持机者可直接查看主机 `build/acceptance-24-holder/resume40/power64/status.json`。`phaseCode=E001005` 的连续轮数和首轮 Unix 时间分别在 `e001005Count` 和 `e001005First`，`phase` 同时显示香港时间。已取得五服务读数但尚未达到准入条件时显示 `NOT_ADMITTED`。只有 `--poll-only` 重新核验原件并返回 `ready=true` 才能开始第 1 步。

两轮都逐窗比对归档的用户窗 605–610（名称、显示器、PID、ID、模式和矩形），焦点必须是 605。允许留存归档的 `browser10 / PID 22533 / WinId 682`。它在第一步核标后单独关闭。新增陌生应用窗、换 PID 或焦点不符均继续等待。SPEAKER 和 BLUETOOTH_A2DP 分支沿用本手册的专项限制。

Cindy 条件心跳由原任务持有人管理，ID `466a9bb5-5f5e-49a2-b964-ee81111a882e`，Asia/Hong_Kong 每小时 28、58 分，首次 2026-11-26 05:28。它执行下列纯主机命令。只有退出 0 且 JSON 的 `ready` 为 true 才唤醒原任务进入第 1 步。命令回放两次原表，同时校验排他锁、当前会话占用、有效期和风险。新进程从既定时刻首次读取，不承接旧进程的双读作为准入。实际启动入口会再读现场，保持会话互斥；用户或项目窗口发生变化时，以新回执为准。

2026-11-26 05:16:48（香港时间）已将原锁从 PID 33790 交给 PID 74020。原进程已退出，新进程启动读取次数为 0，首读仍定在 05:27:31.034544，下次按此时刻加 1800 秒。主机交接回执为 `build/acceptance-24-holder/resume40/power64/handoff.json`，实时状态为同目录 `status.json`。旧 `power47/status.json` 仅供核对交接前状态。 [交接回执副本](evidence/had-w32-holder64-handoff.json)

2026-11-26 07:07:21，PID 47225 已接替并取得同一把排他锁，运行含历史序列号摘要的版本 `37add76`。回执保留连续 13 次失联记录，新进程的现场读取次数为 0，下一轮沿用 07:27:31。[#69 交接回执](../build/holder-deploy-69-final/handoff-after.json) · [21 项主机离线测试](holder-rebind-69-tests.md)

~~~bash
python3 scripts/holder_admission.py --poll-only
~~~

计分仍由每臂输入守卫核实项目输入与人工输入。非项目输入、断电、锁屏、熄屏或运行状态读回失败，守卫一经发现即走原中止及清理路径，保留失败臂和原件。停止标记阻止同会话启动下一臂。先交还，再等新一轮交机准入。30 分钟只用于等待持机，不用于运行中检测。 运行中每次状态回读完成后等待 0.5 秒再读，单次命令超时 4 秒即中止。守卫同时比对入场时 AWAKE 转换的原因和时间，已断开又接回的 PLUG_CHANGE 仍能在后一次原表中识别。人工输入沿用实时日志归属，端点快照不能证明采样间隙内所有瞬时变化。

主机离线复核依次运行 `python3 scripts/test-holder-admission.py -v`、`python3 scripts/test-input-guard-runner.py -v` 和 `python3 scripts/test-input-guard.py -v`。稳定版分别通过 3、17、23 项。[逐例结果与源码哈希](evidence/had-w32-holder64-offline.json)

顺序为普通包程序化滚动五对、普通包 Speedometer 五对、GPU 包、JetStream 子集、MotionMark 入口检查和交还。从仓库根目录按块运行；除首次采样外，非零退出即停止计分，保留原件。时间为排班估值。

| 步骤 | 持机者完成什么 | 时间依据 |
|---|---|---|
| 1 | 等连续两轮准入后，用户交回前台，核包，在同一主机台账下操作 | 新达到条件后约 30–60 分钟取得双读，放行后另留 5–10 分钟 |
| 2 | 接电双读，取得普通包安装身份，建立两个项目页 | 首次接电及每次重连各留至少 10 分钟无人输入，另留 4–10 分钟安装和建窗 |
| 3 | 普通包对系统浏览器，两项各收五对 | 滚动预留 10–25 分钟，Speedometer 预留 25–45 分钟 |
| 4 | 切 GPU、重建会话，再做专项并交还 | GPU Speedometer 预留 25–45 分钟；JetStream 两臂等待上限合计 3 小时；MotionMark 本场跳过 |

## 1. 用户交接、核包、进入外层主机台账

唯一持机者通过持机会话锁与现行轮询互斥，负责核窗和收尾，全程不操作蓝牙。按本次连接获取地址、端口、窗口身份和包身份。交接和主机核包预留 5–10 分钟。[上次交还待办](delivery-d8ecca134.md)

在主机 Bash 从已放行的回执取本轮目标 DEVICE。以下取包命令绑定 #58 正式双包；完整路径和 SHA-256 已逐项与 `build/release58.WJ3dbzYU/pair/verified-pair.json`、HAP 实物及 SDK 验签回执核对。

~~~bash
admission=$(python3 scripts/holder_admission.py --poll-only) || exit 1
DEVICE=$(python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["ready"] is True; print(r["sample"]["device"])' <<<"$admission") || exit 1
export DEVICE ROOT="$(pwd -P)" SDK=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
export REAL_HDC="$SDK/toolchains/hdc" PAIR="$ROOT/build/release58.WJ3dbzYU/pair"
HAP_FILE=hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
export NORMAL="$PAIR/ohos-browser/$HAP_FILE" GPU="$PAIR/ohos-browser-webgl-shared-gpu/$HAP_FILE"
export NORMAL_SHA=a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc
export GPU_SHA=aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81
export ENTRY_HAP="$ROOT/build/final-release-24.GJOwYW/pair/ohos-browser-webgl-shared-gpu/$HAP_FILE"
export ENTRY_SHA=2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27
echo "$ENTRY_SHA  $ENTRY_HAP" | shasum -a 256 -c - || exit 1
{ echo "$NORMAL_SHA  $NORMAL"; echo "$GPU_SHA  $GPU"; } | shasum -a 256 -c - || exit 1
python3 -c 'import psutil,hashlib; assert hasattr(hashlib,"file_digest")' || exit 1
export RUN=$(mktemp -d "$ROOT/build/holder-47.XXXXXXXX") OCR="$ROOT/build/read-device-screenshot"
if ! test -x "$OCR"; then export OCR="$RUN/read-device-screenshot"; xcrun swiftc scripts/read-device-screenshot.swift -o "$OCR" || exit 1; fi
python3 scripts/host_input_ledger.py run --output "$RUN/ledger" --hdc "$REAL_HDC" -- python3 scripts/holder_admission.py --output "$RUN/admission64"
~~~

刚打开的 Bash 是外层持机驱动。最近一次真机交还原件记录的是旧 GPU（2b89d444…），上面的 ENTRY_HAP 专供恢复。以下先只读核对本次 BMS updateTime 与该次交还的安装回执；若不匹配，保全当前安装，取得与当前入场包相符的回执和恢复 HAP 后再安排换包。新普通包和新 GPU 均为拟装测试包。准备、安装、逐臂守卫和交还都使用同一台账注入的 HDC。

~~~bash
set -o pipefail
raw() { "$HDC" -t "$DEVICE" "$@"; }
snapshot() {
  local d=$1
  mkdir "$d" && raw shell 'hidumper -s WindowManagerService -a -a' >"$d/windows" &&
  raw shell 'hidumper -s DisplayPowerManagerService -a -a' >"$d/display" && raw shell 'hidumper -s PowerManagerService -a -a' >"$d/power" &&
  raw shell 'hidumper -s BatteryService -a -i' >"$d/battery" && raw shell 'hidumper -s AudioPolicyService -a -d' >"$d/routes" &&
  raw shell 'hidumper -s AudioPolicyService -a -v' >"$d/volume" && raw shell 'hidumper -s AudioPolicyService -a -s' >"$d/streams" &&
  raw shell 'hidumper -s AudioPolicyService -a -d' >"$d/routes-confirm" && raw shell 'bm dump -n moe.kiwi.ladybird' >"$d/bundle" && raw fport ls >"$d/ports" &&
  raw shell 'param get hilog.flowctrl.proc.on' >"$d/flow-proc" && raw shell 'param get hilog.flowctrl.domain.on' >"$d/flow-domain" &&
  raw file recv -b moe.kiwi.ladybird /data/storage/el2/base/files/browser-experimental.json "$d/browser-experimental.json" &&
  raw file recv -b moe.kiwi.ladybird /data/storage/el2/base/files/browser-performance-options.json "$d/browser-performance-options.json"
}
snapshot "$RUN/entry" || exit 1
cp "$ROOT/build/acceptance-24-holder/resume40/return44/returned-app.json" "$RUN/entry/last-returned-app.json" || exit 1
python3 - "$RUN/entry" "$ENTRY_SHA" <<'PY' || exit 1
import json, sys
from pathlib import Path
d = Path(sys.argv[1]); previous = json.loads((d/'last-returned-app.json').read_bytes())
raw = (d/'bundle').read_text(); bundle = json.loads(raw[raw.index('{'):])
if not (bundle['name'] == 'moe.kiwi.ladybird' and previous['inputSha256'] == sys.argv[2]
        and bundle['updateTime'] == previous['updateTimeMs']
        and previous['installStartNs'] <= bundle['updateTime'] * 1_000_000 <= previous['installEndNs']):
    raise SystemExit('当前安装与上次交还身份不符，停止换包')
PY
priority() { awk '/^Highest priority output device:/ {n++; if (NF==5) route=$5} END {if (n!=1 || (route!="SPEAKER" && route!="BLUETOOTH_A2DP")) exit 1; print route}' "$1"; }
ENTRY_ROUTE=$(priority "$RUN/entry/routes") && CONFIRMED=$(priority "$RUN/entry/routes-confirm") && [[ "$ENTRY_ROUTE" == "$CONFIRMED" ]] || exit 1
~~~

持机者先核对入场窗口表。[上次交还](delivery-d8ecca134.md)记录原窗 605–610、原焦点 605，额外的 Mirror project 窗当时为 682。若只剩完整六窗，直接核对原焦点。若有第七窗，仅当六原窗完整、额外窗唯一，才从本次表取其 ID 为 WID。用以下命令留原件。核对 inspector 的 WinId、Pid 与该窗及浏览器进程相符，唯一标签为「Mirror project  第 1 项 共 1 项」。持机者置前该窗，复核焦点和标题后，仅点该窗自己的关闭按钮。关闭后再保存窗口表，确认六原窗 PID、ID、矩形均保全，焦点恢复 605。身份、数量或焦点无法核实时停在入场，不按历史坐标点窗，不强停浏览器。

~~~bash
# 仅在本次确有唯一额外窗、已填其 WID 时执行
raw shell 'pidof com.huawei.hmos.browser' >"$RUN/entry/browser-pid"
raw shell "hidumper -s WindowManagerService -a '-w $WID -inspector'" >"$RUN/entry/extra-inspector"
# 手动核实、关闭后保存
raw shell 'hidumper -s WindowManagerService -a -a' >"$RUN/entry/after-project-close-windows"
~~~

**按本次 AudioPolicy 原表分流。** 两次最高优先输出须唯一且一致。SPEAKER 可进入零命中测量；JetStream、视频、OHAudio 另须通过各自的全设备静音和流守卫，核对 MUSIC 有效静音及每个可用输出的独立静音凭证。JetStream 入口要求每路 MUSIC=0。全局 mute 或用户在场均不能放行两条 MUSIC=5 的蓝牙路由。BLUETOOTH_A2DP 只运行下文带零命中审计和运行时守卫的 Speedometer 及程序化滚动；跳过 JetStream、视频、OHAudio。未知或入场切换即停止。耳机确认及入场快照都不能代替每臂的实际校验。

## 2. 准入、安装普通包、建立本次独立窗口

第 1 步交机准入时须是自动亮度 ON。通过后，持机者才按滚动协议固定亮度并关闭自动亮度。首次接电及每次重连都执行下方的 `admit_ac`，在新目录保留两次交流供电、AWAKE、ScreenOffTime 为 Timeout=-1ms 的读数。两读之间保持无人输入，按回执时间核实至少 600 秒且 Last Refresh 同值，同时满足接电双读至少相隔 5 分钟。一般样本作废后的 5 分钟等待仅用于该样本。连续供电时，换包及逐臂用 `current` 核对当下条件；发现断电即停，即使两次采样之间已重新接上，也须停止本会话并从手册开头重新准入。无法由本次项目操作解释的 Last Refresh 变化须保留并中止。

~~~bash
read_power() { python3 scripts/check-device-resume.py --hdc "$HDC" --device "$DEVICE" --scroll --output-dir "$IDLE" "$@"; }
admit_ac() {
  unset IDLE CONDITIONS
  IDLE=$(mktemp -d "$RUN/ac-admission.XXXXXXXX") || return 1
  export IDLE
  local first_status=0
  read_power || first_status=$?
  [[ "$first_status" == 2 ]] || return 1
  sleep 602 && read_power || return 1
  python3 - "$IDLE" <<'PY' || return 1
import json, sys
from pathlib import Path
paths = sorted(Path(sys.argv[1]).glob('[0-9]*/result.json'), key=lambda p: int(p.parent.name))
first, second = (json.loads(p.read_bytes()) for p in paths)
if not (second['scrollReady'] and second['previousTime'] == first['time']
        and second['time'] - first['time'] >= 600 and first['refresh'] == second['refresh']
        and all(r['plugged'] == 1 and r['state'] == 'AWAKE' and r['timeout'] == 'Timeout=-1ms' for r in (first, second))):
    raise SystemExit('本次接电双读未通过；保留两次原件，停止采分')
PY
  touch "$IDLE/reconnect-passed"
}
admit_ac || exit 1
current() {
  unset CONDITIONS
  test -n "$OH_LADYBIRD_HOLDER_GATE" && test -f "$OH_LADYBIRD_HOLDER_GATE/admitted.json" && test ! -e "$OH_LADYBIRD_HOLDER_GATE/stopped.json" || return 1
  test -n "$IDLE" && test -f "$IDLE/reconnect-passed" || return 1
  read_power --current || { unset IDLE; return 1; }
  CONDITIONS=$(python3 - "$IDLE" <<'PY'
import json,sys
from pathlib import Path
paths=sorted(Path(sys.argv[1]).glob('[0-9]*/result.json'),key=lambda p:int(p.parent.name))
rows=[json.loads(p.read_bytes()) for p in paths]; baseline=next(r for r in rows if r.get('scrollReady')); current=rows[-1]
if not current['ready'] or any(current[k]!=baseline[k] for k in ('device','brightness','lastScreenOff')): raise SystemExit('当前条件偏离本次接电准入')
print(paths[-1])
PY
) && export CONDITIONS
}
~~~

每次安装预留 1–5 分钟。覆盖安装器核对两份设置；暖测还需本次 HAP 哈希、安装时间窗和实际 BMS updateTime。下面从本次原件生成身份。

~~~bash
install_arm() {
  current || return 1
  python3 - "$1" "$2" "$3" <<'PY'
import hashlib,json,os,subprocess,sys,time
from pathlib import Path
hap,expected,folder=sys.argv[1:]; out=Path(folder); out.mkdir(); env=os.environ
with open(hap,'rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
if digest!=expected: raise SystemExit('HAP 哈希不符')
session=out/'session.json'; session.write_text(json.dumps(dict(device=env['DEVICE'],hapSha256=digest,hap=hap,startedAt=time.time())))
subprocess.run(['bash','scripts/install-browser-preserving-settings.sh',env['DEVICE'],hap,env['CONDITIONS'],out/'install'],check=True)
log=out/'install/install.log'; first=session.stat().st_mtime_ns; last=log.stat().st_mtime_ns
raw=subprocess.check_output([env['HDC'],'-t',env['DEVICE'],'shell','bm dump -n moe.kiwi.ladybird'],text=True); (out/'bms.txt').write_text(raw)
bms=json.loads(raw[raw.index('{'):]); stamp=bms['updateTime']
if bms['name']!='moe.kiwi.ladybird' or not first<=stamp*1000000<=last or 'install bundle successfully' not in log.read_text(): raise SystemExit('安装身份未证实')
for name in ('browser-experimental.json','browser-performance-options.json'):
    if (out/'install/after'/name).read_bytes()!=(Path(env['RUN'])/'entry'/name).read_bytes(): raise SystemExit('设置偏离入场原件')
latest=dict(session=str(session),successLog=str(log),device=env['DEVICE'],installedInputSha256=digest,deviceUpdateTimeMs=stamp,sessionWrittenNs=first,installReturnedNs=last)
(out/'identity.json').write_text(json.dumps(dict(installSucceeded=True,updateTimeInsideInstallWindow=True,latestInstall=latest)))
PY
}
install_arm "$NORMAL" "$NORMAL_SHA" "$RUN/normal"
~~~

每次重建项目窗预留 3–5 分钟。先回到系统浏览器原六窗之一，确认没有旧项目窗。函数只用新目录、新端口和令牌，先记录原六窗、PID、矩形和焦点，再打印本次地址。首次项目启动前封存台账。

~~~bash
new_project() {
  export PROJECT="$RUN/$1"
  test ! -e "$PROJECT" || return 1
  python3 -c 'import runpy,signal; signal.signal(signal.SIGINT,signal.default_int_handler); runpy.run_path("scripts/mirror_project.py",run_name="__main__")' --device "$DEVICE" --hdc "$HDC" --session "$PROJECT" >"$PROJECT.log" 2>&1 &
  BROKER=$!
  for i in {1..100}; do test -s "$PROJECT/session.json" && break; sleep .1; done
  test -s "$PROJECT/session.json" && raw shell 'hidumper -s WindowManagerService -a -a' >"$PROJECT/before-system-windows.txt" &&
  PYTHONPATH="scripts/media-measure:$PYTHONPATH" python3 -c 'from project_handback import six_original; from pathlib import Path; import sys; print(six_original(Path(sys.argv[1])))' "$PROJECT" &&
  python3 scripts/host_input_ledger.py verify "$OH_LADYBIRD_HOST_LEDGER" --save-before-start && cat "$PROJECT/session.json"
}
end_broker() { kill -INT "$BROKER" && { wait "$BROKER" || test "$?" = 130; }; }
new_project normal-project
~~~

由持机者新开**独立的第七个系统浏览器窗口**，在其唯一标签打开刚打印的 projectUrls.system；在 Ladybird 独立项目窗打开 projectUrls.ladybird。两窗分别置前以产生新心跳，调整为相同外窗尺寸。若复用了用户窗，当场停止。每次建窗都检查本次心跳，随后交回输入，采集器逐臂验证窗口、标签和 PID。

~~~bash
parked() { python3 - "$PROJECT" <<'PY'
import json,sys,time
from pathlib import Path
p=Path(sys.argv[1]); started=(p/'session.json').stat().st_mtime
for side in ('system','ladybird'):
    beat=json.loads((p/(side+'.json')).read_text()); assert beat['tab'] and started<=beat['time']<=time.time() and beat['last']==''
PY
}
parked && current
~~~

切包、关窗或退出 broker 后，为下一批重新建窗。

## 3. 普通包滚动五对，再跑 Speedometer 五对

滚动预留 **10–25 分钟**，Speedometer **25–45 分钟**，不含失败重采。历史 0047 五对的第一、最后一臂网页结果文件落盘相隔约 17 分 19 秒，不含首臂及收尾。Speedometer 单臂等待网页上限 30 分钟。每项五对共十臂，入口交替先后，启动点击由输入守卫登记，计时期间无输入。

~~~bash
guarded() { local n=$1; shift; python3 scripts/run-input-guard.py --hdc "$HDC" --device "$DEVICE" --output "$RUN/$n-guard" -- "$@"; }
speed() {
  current && guarded "$1" python3 scripts/final-performance.py run --device "$DEVICE" --sdk "$SDK" --ocr "$OCR" --audited-no-audio --against system --case Speedometer3.1 --pairs 5 --final-hap "$2" --conditions "$CONDITIONS" --warm-project "$PROJECT" --warm-identity "$3" --archive "$RUN/$1"
}
current && guarded normal-scroll python3 scripts/measure-programmatic-scroll.py --device "$DEVICE" --hdc "$HDC" --project "$PROJECT" --conditions "$CONDITIONS" --warm-identity "$RUN/normal/identity.json" --normal-hap "$NORMAL" --renderer-mode audited-zero-hit --ocr "$OCR" --pairs 5 --output "$RUN/normal-scroll"
~~~

先查 normal-scroll/programmatic-summary.json 中 complete=true 且有五条 pairs；这是页面驱动滚动。每臂回到原项目标签，可接着运行普通包 Speedometer。两项均须通过零命中审计、渲染流和双时钟实测间隔 ≤1 秒。历史 989 ms 点击失败臂仍作废。

### #53 窗口亮屏锁专项（普通、GPU 各约 5 分钟）

普通包和 GPU 包各做一轮，两轮共预留约 10 分钟。下方先定义命令并测普通包，第四步在 GPU 安装成功、重建项目窗后再次调用。两次都在 Speedometer 开始前，用外层台账 Bash，只在 Ladybird 独立项目窗操作，保留一张同窗的无媒体标签供切换。每包分别留存安装身份、三份锁表及判定；缺哪一包就标明该包待测。

按命令提示操作。打开探针后点一次「申请屏幕保持亮屏」，等页面回执落盘；切到同一 Ladybird 窗口的另一标签，采完再切回。命令逐次保存主 PID、完整窗口表和 PowerManager 的运行锁原表，用仓库解析器精确匹配 `SCREEN windowLock_<WinId>`。接电保持唤醒为「永不」（Timeout=-1ms），即使等满 5 分钟屏幕仍亮，也无法按时间判断网页锁是否生效。

~~~bash
screen_lock() (
  set -eu -o pipefail
  current
  ARM=$1
  case "$ARM" in normal) expected=$NORMAL_SHA ;; gpu) expected=$GPU_SHA ;; *) return 2 ;; esac
  D=$(mktemp -d "$RUN/screen-lock-$ARM.XXXXXXXX")
  cp "$RUN/$ARM/identity.json" "$D/identity.json"
  raw shell 'bm dump -n moe.kiwi.ladybird' >"$D/current-bms.txt"
  python3 - "$D" "$expected" "$DEVICE" <<'PY'
import json, sys
from pathlib import Path
d = Path(sys.argv[1]); receipt = json.loads((d/'identity.json').read_bytes())
latest = receipt['latestInstall']; raw = (d/'current-bms.txt').read_text(); installed = json.loads(raw[raw.index('{'):])
if not (receipt['installSucceeded'] and receipt['updateTimeInsideInstallWindow'] and latest['device'] == sys.argv[3]
        and latest['installedInputSha256'] == sys.argv[2] and installed['name'] == 'moe.kiwi.ladybird'
        and installed['updateTime'] == latest['deviceUpdateTimeMs']):
    raise SystemExit('当前安装与本次指定包身份不符')
PY
  cp "$CONDITIONS" "$D/conditions.json"
  mkdir "$D/site" "$D/results"
  cp scripts/window-acceptance/{web-lock.html,lifecycle.js} "$D/site/"
  echo '{"stop":false}' >"$D/site/control.json"
  python3 - "$D" <<'PY' >"$D/http.log" 2>&1 &
import runpy, sys, uuid
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode
d = Path(sys.argv[1]); handler = runpy.run_path('scripts/serve-browser-acceptance.py')['IsolatedPageHandler']
with ThreadingHTTPServer(('127.0.0.1', 0), partial(handler, directory=d/'site', results_dir=d/'results')) as server:
    keys = {s: uuid.uuid4().hex for s in ('ready','playing','returned','paused')}
    (d/'url').write_text(f'http://127.0.0.1:{server.server_port}/web-lock.html?' + urlencode(keys))
    (d/'port').write_text(str(server.server_port)); server.serve_forever()
PY
  server=$!; forwarded=0
  cleanup_lock() {
    if [[ $forwarded == 1 ]]; then raw fport rm "$ep" "$ep"; fi
    kill "$server"; wait "$server" || :
  }
  trap cleanup_lock EXIT
  for i in {1..50}; do [[ -s "$D/port" ]] && break; sleep .1; done
  ep=tcp:$(cat "$D/port"); raw fport ls >"$D/ports-before"
  if grep -Fwq "$ep" "$D/ports-before"; then exit 1; fi
  raw rport "$ep" "$ep"; forwarded=1
  cat "$D/url"; echo
  capture_lock() {
    raw shell 'pidof moe.kiwi.ladybird' >"$D/$1-pid.txt"
    raw shell 'hidumper -s WindowManagerService -a -a' >"$D/$1-windows.txt"
    raw shell 'hidumper -s PowerManagerService -a -r' >"$D/$1-power.txt"
  }
  wait_page() {
    python3 - "$D" "$1" <<'PY'
import json, sys, time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
d = Path(sys.argv[1]); stage = sys.argv[2]; keys = dict(parse_qsl(urlsplit((d/'url').read_text()).query))
for attempt in range(50):
    rows = [json.loads(p.read_bytes()) for p in (d/'results').glob('*.json')]
    if stage == 'hidden':
        if any(r.get('readyKey') == keys['ready'] and r.get('event') == 'visibilitychange' and r.get('visibility') == 'hidden' for r in rows): break
    elif any(r.get('runId') == keys[stage] and r.get('held') and not r['error'] for r in rows): break
    time.sleep(.1)
else: raise SystemExit('未收到本轮网页阶段：'+stage)
PY
  }
  read -r -p '在 Ladybird 新项目标签打开上述 URL，点击申请并回车 ' _; wait_page playing; capture_lock acquired
  read -r -p '切至同窗另一无媒体标签，保持该页并回车 ' _; wait_page hidden; capture_lock away
  read -r -p '切回原探针，保持该页并回车 ' _; wait_page returned; capture_lock returned
  echo '{"stop":true}' >"$D/site/stop.tmp"; mv "$D/site/stop.tmp" "$D/site/control.json"
  PYTHONPATH=scripts/window-acceptance python3 - "$D" <<'PY' | tee "$D/verdict.txt"
import json, re, sys, time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from device import owned_lock
d = Path(sys.argv[1]); keys = dict(parse_qsl(urlsplit((d/'url').read_text()).query))
for attempt in range(50):
    if (d/'results'/(keys['paused']+'.json')).is_file(): break
    time.sleep(.1)
pages = [json.loads((d/'results'/(key+'.json')).read_text()) for key in keys.values()]
if not (len({p['documentId'] for p in pages}) == 1 and all(p['secure'] and not p['error'] for p in pages)
        and [p['visibility'] for p in pages] == [['visible']]*2 + [['visible','hidden','visible']]*2
        and [p['held'] for p in pages] == [False,True,True,False] and [p['releases'] for p in pages] == [0,0,1,2]):
    raise SystemExit('网页申请、隐藏释放、返回重申请或收尾回执不完整')
identity = None; states = []
for stage in ('acquired','away','returned'):
    windows = (d/f'{stage}-windows.txt').read_text(); pid = (d/f'{stage}-pid.txt').read_text().strip()
    win, = [line.split()[-1] for line in windows.splitlines() if line.startswith('Focus window: ')]
    matches = [line for line in windows.splitlines() if line.split()[2:4] == [pid,win]]
    if not pid.isdecimal() or not win.isdecimal() or len(matches) != 1 or identity not in (None,(pid,win)):
        raise SystemExit('三时点未绑定同一 Ladybird 前台窗口')
    identity = (pid,win); active = owned_lock((d/f'{stage}-power.txt').read_text(),win)
    print(stage,pid,'SCREEN windowLock_'+win,int(active)); states.append(active)
if states != [True,False,True]: raise SystemExit('系统锁未达到 开→关→开；保留原表')
PY
)
screen_lock normal
~~~

无论专项成功与否，持机者只关闭本次探针标签，恢复项目页及焦点，核对本次转发已撤销，再按当前供电条件准入。失败时先保存现场。锁表缺行或窗口身份变化记为无法判定；完整表中无该窗活动锁则如实记 0。已有[模拟器原件与离线复核命令](emulator-functional-51.md#主机离线复核)：两包的最小化与切标签共四次，网页均释放并重新申请，但三时点系统锁均为 0。真机结果另记。

### 普通包 Speedometer 五对

~~~bash
speed normal-speed "$NORMAL" "$RUN/normal/identity.json"
python3 scripts/final-performance.py replay --archive "$RUN/normal-speed" --final-hap "$NORMAL"
~~~

检查 normal-speed/final-performance.json 中本项 validPairs=5、complete=true，核实 audio-batches/*/six-windows.json。Speedometer 批末会尝试关闭独立系统项目窗并归还六窗及原焦点；失败也须读收尾回执。确认本次 Ladybird 项目窗身份后关闭它，回到原焦点，执行 **end_broker**，核对本次转发已消失。异常先核对同 runId 心跳、失败和恢复记录，不覆盖本轮目录。

## 4. GPU、JetStream 子集、MotionMark 和交还

**GPU**：新安装、新身份、新 broker、新窗口。GPU Speedometer 另预留 25–45 分钟。程序化滚动当前只有 --normal-hap 和 normalHapSha256 身份口径，无独立 GPU 正式报告；不要将 GPU 填作普通包。暖 Speedometer 的 --final-hap 支持单独绑定 GPU 哈希。

~~~bash
install_arm "$GPU" "$GPU_SHA" "$RUN/gpu"
new_project gpu-speed-project
# 按第二步打开两个新 URL，分别置前产生心跳后执行
~~~

先测 GPU 的三时点。完成探针收尾、恢复原项目标签后，另起命令运行 GPU Speedometer。

~~~bash
screen_lock gpu
~~~

~~~bash
parked && speed gpu-speed "$GPU" "$RUN/gpu/identity.json"
python3 scripts/final-performance.py replay --archive "$RUN/gpu-speed" --final-hap "$GPU"
~~~

核实 GPU 五对、六窗回执，关闭本次 Ladybird 项目窗并执行 **end_broker**。A2DP 分支至此直接交还。仅 SPEAKER 分支为 **JetStream** 再建项目窗，在当前 GPU 和系统浏览器各跑一臂。子集 CLI 无 HAP 参数，须将 GPU 安装回执与子集目录一同保存。每臂网页等待上限 **90 分钟**，两臂预留至 3 小时另加准备和交还。沿用入口的全设备 MUSIC 静音、SPEAKER 和持续严格流守卫，本批不传在场接管参数。

~~~bash
if [[ "$ENTRY_ROUTE" == SPEAKER ]]; then new_project gpu-jet-project; fi
# 按第二步打开本次两个 URL
jet() { current && guarded "jet-$1" python3 scripts/run-jetstream-subset.py --device "$DEVICE" --hdc "$HDC" --project "$PROJECT" --browser "$1" --output "$RUN/jet-$1"; }
if [[ "$ENTRY_ROUTE" == SPEAKER ]]; then parked && jet ladybird && jet system; fi
~~~

只接受 subset.json 中 completed=true、projectReturned=true 和 60 项分数；成绩只作[自选 60/64 项诊断](jetstream-audio-38.md#持机者执行一臂诊断)。

**MotionMark 1.2 成绩栏留空（本批 0/5 有效对，不填 0 分）。** 现有冷测入口接受 --case MotionMark1.2，暖项目参数会被拒绝。系统臂与六个用户原窗共享浏览器进程，冷路径强停该进程会波及全部六窗。本批跳过此项。

**交还**预留 5–10 分钟。若建了 JetStream 项目窗，持机者核对唯一项目标签后关闭两侧本次窗口，恢复原六窗及焦点，再执行 **end_broker**。A2DP 分支沿用 GPU 批末已完成的关窗和 broker 收尾。按本次入场原件恢复包、设置、显示、保活和流控；仅在当前安装身份与入场 HAP 的完整 SHA-256 均核对一致时可跳过恢复安装。若入场是旧 GPU、结束时为新 GPU，须恢复已核实的旧 GPU HAP。断电时停止计分，未完成的交还项按入场、异常时、交还后三列记录；可用路由集合变化单列，不修改蓝牙。退出台账前结束所有本次后台工作。

~~~bash
# 本轮已换包：在恢复显示及保活设置前，用已核实的入场签名 HAP 还原
install_arm "$ENTRY_HAP" "$ENTRY_SHA" "$RUN/handback-install" || exit 1
~~~

确认 handback-install/identity.json 对应入场哈希且两份设置与入场逐字节一致，再恢复入场显示及保活状态并留存最终快照。若整场未换包且当前 BMS 安装身份仍与入场回执一致，则跳过上面的安装命令。

~~~bash
snapshot "$RUN/returned"
for f in browser-experimental.json browser-performance-options.json flow-proc flow-domain; do cmp "$RUN/entry/$f" "$RUN/returned/$f" || break; done
diff -u "$RUN/entry/routes" "$RUN/returned/routes"
diff -u "$RUN/entry/volume" "$RUN/returned/volume"
# 核对窗口、焦点、显示、供电、包及端口，保存差异后退出外层 Bash
exit
~~~

回到原终端验证台账。保存整个 RUN 目录；台账只覆盖继承其环境的项目命令，不能据此归属人工触碰或其他电脑的输入。[台账覆盖边界](host-input-ledger-43.md)

~~~bash
python3 scripts/host_input_ledger.py verify "$RUN/ledger" --require-before-start
~~~

## #58 正式双包的冷启与 Go 真机复核

使用步骤 1 的新签名 HAP 和本次安装身份，在新会话、新目录分别做 **Ladybird 冷启动呈现 5 次**（逐次留新 PID 与呈现回执）和 **Go 镜像页暖进程导航 5 对**（新项目页、同条件配对、保全系统原六窗）。两项分别报告有效次数与缺失回执。欢迎页到达、可信点击与可核验的首帧呈现分别记录。新包冷启与 Go 实绩均留空，待取得对应哈希的真机原件后填写。

旧真机回执仍按 `build/final-release-24.GJOwYW/pair` 的签名包归档：普通包 `8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92`，GPU 包 `2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27`。已归档的普通包 Go 五对和冷启动记录只归属该旧普通包。

此前 #54 签名双包位于 `build/release54.ROdAiDe4/pair`。普通 `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520`、GPU `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957` 对应 [#57 模拟器复核](release57-offline-functional.md)。#58 的 JIT、内存、文件和 GPU IME 分别绑定本轮实际安装哈希与回执。[双包成员对照](release58-member-evidence.md)

## #64 真机调优 A/B（待测）

**真机调优第一项：同一 GPU 包的绘制与共享图像。** 正式默认态成绩另表保留。固定 release58 GPU 包 aaa8fc85、页面、窗口、刷新率和其余设置，先存原设置字节。按下表做两组相邻状态配对，每组交替先后取五个有效对，每次改一项，按菜单确认并冷启动。

| 对照 | A 状态 | B 状态 | 要回答的问题 |
|---|---|---|---|
| ① 页面绘制 | CPU，图像共享关 | GPU，图像共享关 | 切换栅格后端，在仍经位图路径时的端到端变化 |
| ② 图像共享 | GPU，图像共享关 | GPU，图像共享开 | 绘制后端固定后，改变页面帧交付方式的增量 |

逐臂保存 loader 中 `pageGpuPainting`、`gpuImageSharing` 的配置及生效值、`gpuImageSharingDependencySatisfied`、`paintingBackendRequested`，并用实际上下文、NativeImage 消费或 CPU 回退回执判定路径。图像共享依赖已确认开启的 GPU 绘制。每对核验页面终点、颜色及像素，报告系统呈现 FPS、帧间隔 P95 和逐对差值；路径无法确认或发生回退的臂单列。若需诊断位图读回或复制区域，另开诊断轮记录计数、字节及损伤矩形，避免把插桩计入成绩。完成后恢复并回读原设置。[开关依赖与历史证据](performance-optimization-backlog.md)

**调用栈在单独的诊断轮采集。** 通过原入场和渲染流守卫后，在已核实焦点的项目窗关闭周期 PNG，记下 Browser PID 和 /proc/PID/stat 的启动时间。使用本轮专属临时路径，在页面放行前启动 `hiperf record -e sw-cpu-clock --clockid monotonic -m 64 -f 99 -d 10 -p "$PID" -s fp -o "$OUT"`（设备 shell 内执行）。同步保存页面放行、frame30–210 单调时钟和采后 PID/启动时间。FP 无法恢复调用者时在独立轮改用 `-s dwarf`。按包内 ELF Build ID、QtMainThread 和页面时间窗复算，列出有效栈深、目标叶样本数、可识别直接调用者数及未知数。诊断后取回并清理本轮文件，正式五对另行无采样运行。

先按步骤 3 保存 release58 普通包对系统浏览器的滚动五对和完整 Speedometer 3.1 五对。在同一台 HAD-W32 上另做 release58 与 0047 的成对对照，两种对照分别记账。以下载包 SHA、夹具 SHA、同一窗口和刷新率、亮度、路由、输入守卫及启动参数绑定各臂，交替先后顺序。进入测量前逐臂核对 loader 中的 periodicSnapshotsEnabled 为 false。模拟器子项的耗时和页面 rAF 间隔保留在[线下热点调查](release58-emulator-profile-64.md)。

**圆角窗口预填实验（真机待测）。** 正式普通包 A 为 a5a85388，独立实验包 B 为 3c6ef70c，唯一变化的成员为 libLadybird.so。[完整哈希和补丁](perf-candidates/65-rounded-window-prefill.md)。先收完正式包的性能数字，再做独立实验。按步骤 1 核对 A/B 安装身份，保持圆角自由窗、默认 CPU、同一页和视口，沿用步骤 3 的程序化滚动和系统已呈现帧采集。交替先后，至少五个有效对；逐对记录 FPS、间隔 P95、终点及窗口边角像素，报告中位数、范围及作废原因。完成后恢复正式普通包及原设置。候选尚无真机收益证据，采用与否取决于真机对照。

## #58 公共文件另存与替换（两包各测）

在普通包和 GPU 包各自的测试时段，用独立项目目录和本轮随机文件名准备两份内容不同的短附件 A、B。运行前保存安装身份和 A、B 的预期字节数与 SHA-256。各包执行以下三步，分别保存选择器原图、回调 URI、下载状态、目标长度、哈希和 inode。

1. 首次另存 A，回读公共目标并逐字节比对 A。
2. 用 B 选择刚创建的同名目标，先取消覆盖，核对 A 的字节和文件身份仍与首次回读一致。
3. 再次选择该目标，确认系统显示 Replace 后才点替换。核对回调 URI 与 A 完全一致，最终公共文件逐字节等于 B，并归档本轮临时文件清单。若返回另一个 URI（例如无扩展名的新文件），单列为新建；若保存失败，保留 A 的最终字节、实际错误正文和对应进程日志。

全程只对本轮自建文件执行替换和清理。主机故障注入与前一批模拟器的结果单独归档；本批真机各项以本包实测回执填写。[公共另存为原件与源码边界](emulator-public-save-54.md)

## #56 HAD-W32 真机布局复核（新普通包、新 GPU 包均待测）

在每个新签名包安装并核实身份后，于性能计时之外测一次。普通包对旧普通包（哈希前缀 `8efa6cab`），GPU 包对旧 GPU 包（`2b89d444`）。旧真机原件在 `build/acceptance-24-holder/live/functional/{normal,gpu}/geometry/`。两包的 `summary.json` 均记录下表五档实际尺寸，另有 780×360 vp 横屏。新包专项各自绑定步骤 1 对应的完整哈希和本次安装身份。模拟器按实例、密度和包另表记录，真机栏只填 HAD-W32 的原件。

| 真机对照尺寸（vp） | 同尺寸、同页面逐图核对 |
|---|---|
| 360×780 | 窄窗地址栏、返回、标签和溢出菜单可见可用，控件互不遮挡 |
| 600×900 | 核对紧凑布局切换，前进、刷新和标签入口的位置 |
| 840×950 | 核对桌面工具栏、标签栏及菜单弹出边界 |
| 1280×800 | 核对横向可用空间、地址栏伸展、侧栏开合 |
| 1500×950 | 核对宽窗两侧留白、菜单和下载弹层锚点 |

将唯一的 Ladybird 项目自由窗置前，记下窗口 ID 和原矩形；系统浏览器六原窗保持原状。外层台账 Bash 中按当前包设置 `ARM=normal` 或 `ARM=gpu`，再执行以下命令。入口会额外采一档横屏并恢复原矩形。逐行读 `actualVp`、Qt 宽高、DPR、安全区、字号，并核对同名窗口表、loader 原件、裁图以及恢复表。设计目标 840×1200 和 1920×1080 若被真机工作区限制，单列实际可达尺寸和缺项。

~~~bash
layout56() {
  case "$1" in normal|gpu) ;; *) return 2 ;; esac
  current || return 1
  LAYOUT=$(mktemp -d "$RUN/layout-56-$1.XXXXXXXX") || return 1
  cp "$RUN/$1/identity.json" "$LAYOUT/identity.json" &&
    python3 scripts/collect-responsive-window.py --device "$DEVICE" --hdc "$HDC" --output-dir "$LAYOUT/geometry"
}
layout56 "$ARM"
~~~

**断点另采。** 在同一窗、同一字号下缓慢拖动，分别在可用宽度 319/320、599/600 vp 两侧停住，核对地址栏是否换行、导航按钮是否收进菜单以及热区是否相交。再核对设计分档 839/840、1439/1440 vp，记录可见变化或两侧相同。按实际内容宽度和避让区判档；受最小窗宽、拖动步长限制而未跨过的断点标为未覆盖。

**宽窄查找栏另采。** 在同一测试页打开页内查找，输入至少有两处命中的词，保持查找栏打开跨过 600 vp。窄侧核对输入与控制按钮分行，宽侧核对右上角单行；两侧各操作上一个、下一个和关闭，记录命中变化、焦点和遮挡。为每个断点两侧及查找栏两态各留窗口表、实测宽度和截图，最后恢复原矩形与焦点。上面的自动入口仅采固定尺寸，旧双包也缺少打开查找栏的宽窄对照原件；对应格标为缺测。[旧包接口审计](ohos-native-interface-audit-55.md) · [布局与换算口径](ohos-responsive-window.md)
