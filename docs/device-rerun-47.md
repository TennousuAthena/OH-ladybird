# HAD-W32 真机续跑：持机者四步手册

**用户交机前只需完成四步**

1. 解锁设备。
2. 接上交流电源。
3. 打开系统设置的「显示和亮度」，开启自动亮度。
4. 确认附近耳机已关机或已断开连接，再把设备交给持机者。

顺序为普通包程序化滚动五对、普通包 Speedometer 五对、GPU 包、JetStream 子集、MotionMark 入口检查和交还。从仓库根目录按块运行；除首次采样外，非零退出即停止计分，保留原件。时间为排班估值。

| 步骤 | 持机者完成什么 | 时间依据 |
|---|---|---|
| 1 | 用户交回前台，核包，在同一主机台账下操作 | 预留 5–10 分钟 |
| 2 | 接电双读，取得普通包安装身份，建立两个项目页 | 首次接电及每次重连各留至少 10 分钟无人输入，另留 4–10 分钟安装和建窗 |
| 3 | 普通包对系统浏览器，两项各收五对 | 滚动预留 10–25 分钟，Speedometer 预留 25–45 分钟 |
| 4 | 切 GPU、重建会话，再做专项并交还 | GPU Speedometer 预留 25–45 分钟；JetStream 两臂等待上限合计 3 小时；MotionMark 本场跳过 |

## 1. 用户交接、核包、进入外层主机台账

唯一持机者与旧只读轮询交接排他锁，负责核窗和收尾，全程不操作蓝牙。按本次连接获取地址、端口、窗口身份和包身份。交接和主机核包预留 5–10 分钟。[上次交还待办](delivery-d8ecca134.md)

在主机 Bash 先设置本次无线目标 DEVICE。绝对 HAP 路径从仓库物理路径生成，核对两份完整哈希后才继续。

~~~bash
test -n "$DEVICE" || exit 1
export DEVICE ROOT="$(pwd -P)" SDK=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony
export REAL_HDC="$SDK/toolchains/hdc" PAIR="$ROOT/build/final-release-24.GJOwYW/pair"
HAP_FILE=hap/harmonyos-build/entry/build/default/outputs/default/entry-default-signed.hap
export NORMAL="$PAIR/ohos-browser/$HAP_FILE" GPU="$PAIR/ohos-browser-webgl-shared-gpu/$HAP_FILE"
export NORMAL_SHA=8efa6cab4498428729ef447e0b704439f59c65a61394edc0c5cb9a333db97d92
export GPU_SHA=2b89d4444397710e11082bfe58a977742000a191e134f8b2147467da46c1de27
{ echo "$NORMAL_SHA  $NORMAL"; echo "$GPU_SHA  $GPU"; } | shasum -a 256 -c - || exit 1
python3 -c 'import psutil,hashlib; assert hasattr(hashlib,"file_digest")' || exit 1
export RUN=$(mktemp -d "$ROOT/build/holder-47.XXXXXXXX") OCR="$ROOT/build/read-device-screenshot"
if ! test -x "$OCR"; then export OCR="$RUN/read-device-screenshot"; xcrun swiftc scripts/read-device-screenshot.swift -o "$OCR" || exit 1; fi
python3 scripts/host_input_ledger.py run --output "$RUN/ledger" --hdc "$REAL_HDC" -- /bin/bash --noprofile --norc
~~~

刚打开的 Bash 是外层持机驱动。在里面串起准备、broker、轮间等待、安装、逐臂守卫和交还。Shell 使用台账注入的 HDC，不另开终端操作设备。核实本次入场包及其可恢复签名 HAP（上次交还 GPU），留存原表。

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

持机者固定亮度并关闭自动亮度。首次接电及每次重连都执行下方的 `admit_ac`，在新目录保留两次交流供电、AWAKE、ScreenOffTime 为 Timeout=-1ms 的读数。两读之间保持无人输入，按回执时间核实至少 600 秒且 Last Refresh 同值，同时满足接电双读至少相隔 2 分钟。一般样本作废后的 5 分钟等待仅用于该样本。连续供电时，换包及逐臂用 `current` 核对当下条件；发现断电即停，即使两次采样之间已重新接上，也须重跑 `admit_ac`。无法由本次项目操作解释的 Last Refresh 变化须保留并中止。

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

**交还**预留 5–10 分钟。若建了 JetStream 项目窗，持机者核对唯一项目标签后关闭两侧本次窗口，恢复原六窗及焦点，再执行 **end_broker**。A2DP 分支沿用 GPU 批末已完成的关窗和 broker 收尾。按本次入场原件恢复包、设置、显示、保活和流控；若入场为 GPU 且已由本次安装身份验证，无需重复覆盖安装。断电时停止计分，未完成的交还项按入场、异常时、交还后三列记录；可用路由集合变化单列，不修改蓝牙。退出台账前结束所有本次后台工作。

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
