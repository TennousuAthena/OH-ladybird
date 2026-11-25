"""Host-side registration and matching for HAD-W32 measurement inputs."""
import json
import os
import re
import socket
import time


STREAM_TIMEOUT = 90
POINTER_CAUSAL_MS = 15
POINTER_ARRIVAL_NS = 500_000_000
SWIPE_POINT_MS = 20


def require(ok, message):
    if not ok:
        raise InterruptedError(message)


def request(action, **fields):
    address = os.environ['OH_LADYBIRD_INPUT_GUARD']
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(STREAM_TIMEOUT + 10)
        client.connect(address)
        client.sendall((json.dumps(dict(action=action, **fields))+'\n').encode())
        reply = json.loads(client.makefile('rb').readline(4096))
    if reply.get('ok') is False and reply.get('kind') == 'critical-log-loss':
        error = InterruptedError(reply['error'])
        error.critical_log_loss = True
        raise error
    require(reply.get('ok') is True, reply.get('error', '输入守护回执缺失'))
    return reply


def require_measurement_guard(model):
    require(model.strip(), '设备型号缺失')
    if model.strip()=='HAD-W32':
        require(os.environ.get('OH_LADYBIRD_INPUT_GUARD'), 'HAD-W32 测量需要 run-input-guard.py')


def refresh_snapshot(raw):
    def field(name):
        matches=re.findall(r'^'+name+r': (\d+)\s*$',raw,re.M)
        require(len(matches)==1, '电源回执缺失 '+name)
        return int(matches[0])
    return field('Last Refresh'),field('Last Screen Off')


def guarded_input(dispatch, device, command, *, target=None, defer=False, power=None):
    if 'OH_LADYBIRD_INPUT_GUARD' not in os.environ:
        return dispatch()
    before=refresh_snapshot(power()) if power else None
    request('begin', device=device, command=list(map(str, command)), target=target)
    try:
        result = dispatch()
        receipt=request('end', device=device, defer=defer, sampling=bool(power))
        immediate=refresh_snapshot(power()) if power else None
        if power:
            receipt=request('settle', device=device)
            settled=refresh_snapshot(power())
            first,second=receipt['pulses']
            require(before[1]==immediate[1]==settled[1] and before[0]<immediate[0]<settled[0] and
                    abs((settled[0]-immediate[0])-(second-first))<=12,'Last Refresh 与两次发布不符')
            request('checkpoint', device=device)
    except BaseException as error:
        try:
            request('failed', device=device, reason=str(error) or type(error).__name__)
        except InterruptedError:
            pass
        raise
    return result


class Ledger:
    def __init__(self, clock=time.monotonic_ns):
        self.pending = []
        self.active = None
        self.clock = clock

    def begin(self, command, target, now):
        require(not self.active, '另一个输入尚未结束')
        require(command[:2] == ['uitest','uiInput'], '未支持的输入来源')
        args = command[2:]
        click = len(args)==3 and args[0]=='click' and all(v.isdecimal() for v in args[1:])
        swipe = args == ['swipe','1600','1640','1600','600','900']
        key = args in (['keyEvent','22'], ['keyEvent','1'])
        require(key or ((click or swipe) and str(target).isdecimal() and int(target)>0), '未支持的输入或缺少目标 PID')
        require(not self.pending or (swipe and all(row['args'][0]=='swipe' for row in self.pending)), '前一输入尚未稳定')
        self.active = dict(args=args, target=str(target), start=now, inject=[], delivery=[], pulses=[])
        self.pending.append(self.active)

    def end(self, now):
        require(self.active is not None, '没有已登记输入')
        self.active['end'] = now
        self.active = None

    @staticmethod
    def delayed_in_window(row, stamp):
        return 990 <= stamp-row['pulses'][0][2] <= 1002

    def event(self, stamp, pid, tid, tag, msg):
        self.check_pointer_arrivals()
        if 'usual.event.power.USER_ACTIVITY' in msg:
            require(tag=='C02902/powermgr/PowerSvc' and msg=='PublishCustomizedEvent usual.event.power.USER_ACTIVITY ret=1', '未知活动发布')
            matches = []
            for row in self.pending:
                pulses = row['pulses']
                inside = row['start'] <= stamp <= row.get('end', stamp)
                if not pulses and inside and (stamp <= row['start']+1000 or
                        (row['args'][0]=='swipe' and self.swipe_move_at(row, stamp))):
                    matches.append(row)
                elif len(pulses)==1 and pulses[0][:2]==[pid,tid] and self.delayed_in_window(row, stamp):
                    matches.append(row)
            require(len(matches)==1, '未登记、重复或归属有歧义的 USER_ACTIVITY')
            row = matches[0]
            if not row['pulses'] and row['args'][0] in ('click', 'swipe'):
                row['pointerEvidenceDeadlineNs'] = self.clock() + POINTER_ARRIVAL_NS
            row['pulses'].append([pid,tid,stamp])
            return
        injected = tag.endswith('/uitest/UiTestKit_Server') and ('Add touchItem' in msg or 'Inject keyEvent' in msg)
        pointer = tag.endswith('/multimodalinput/InputKeyFlow') and 'SendMsg:' in msg
        key = tag.endswith('/multimodalinput/InputDeviceManager') and '[K:' in msg and 'Find keyboard device' in msg
        if not (injected or pointer or key):
            return
        candidates = [row for row in self.pending if row['start']<=stamp<=row.get('end',stamp)]
        require(len(candidates)==1, '发现登记区间外输入')
        row, = candidates
        args = row['args']
        if injected:
            if args[0]=='keyEvent':
                match = re.search(r'Inject keyEvent (down|up), keycode:' + args[1] + '$',msg)
                require(match,'未知键码'); phase = match[1]; coords = []
            else:
                match = re.search(r'Add touchItem, finger:0, pressed:([01]), location:(\d+), (\d+)$',msg)
                require(match,'未知触点'); phase = 'up' if match[1]=='0' else ('move' if row['inject'] else 'down'); coords = list(match.groups()[1:])
                if phase != 'move' or args[0]=='click':
                    expected = args[3:5] if args[0]=='swipe' and phase=='up' else args[1:3]
                    require(coords==expected,'触点坐标不匹配')
                else:
                    require(coords[0]==args[1] and int(args[4])<=int(coords[1])<=int(args[2]), '滑动轨迹超出登记坐标')
            point = [phase,pid,stamp]
            if args[0]=='swipe':
                require(tag=='C03100/uitest/UiTestKit_Server', '滑动注入来源不符')
                point.extend((tid,int(coords[1])))
                if row['inject']:
                    previous = row['inject'][-1]
                    require(previous[0]!='up' and previous[1]==pid and previous[3]==tid, '滑动注入来源改变或抬起后仍有输入')
                    require(0 <= stamp-previous[2] <= SWIPE_POINT_MS and point[4]<=previous[4], '滑动点间隔或方向不符')
                else:
                    require(phase=='down', '滑动缺少按下')
            row['inject'].append(point)
        elif key:
            match = re.search(r'\[K:([DU]):(\d+)\|',msg)
            require(args[0]=='keyEvent' and match,'额外键盘输入')
            row['delivery'].append([{'D':'down','U':'up'}[match[1]],int(match[2]),stamp])
        else:
            match = re.search(r'\[P:([DMU]):(\d+)\|\d+\]SendMsg:(\d+), pointerAc:(\d+), PI:10000$',msg)
            require(match and args[0]!='keyEvent' and match[3]==row['target'] and match[4]=={'D':'2','M':'3','U':'4'}[match[1]],'额外指针输入或目标不符')
            phase = {'D':'down','M':'move','U':'up'}[match[1]]
            serial = int(match[2])
            if args[0]=='swipe':
                require(tag=='C02805/multimodalinput/InputKeyFlow', '滑动 MMI 来源不符')
                delivery = row['delivery']
                if delivery:
                    require(pid==row['mmiPid'], '滑动 MMI 投递进程改变')
                    require(phase!='down' and delivery[-1][0]!='up' and serial>delivery[-1][1] and stamp>=delivery[-1][2], '滑动投递重复或倒序')
                else:
                    require(phase=='down', '滑动缺少目标按下投递')
                    row['mmiPid'] = pid
            row['delivery'].append([phase,serial,stamp])

    def settle(self, watermark):
        require(self.pending and self.active is None, '输入登记未完成')
        for row in self.pending:
            inject, delivery, pulses = (row[key] for key in ('inject','delivery','pulses'))
            for seq in (inject,delivery):
                if row['args'][0]=='swipe' and seq is inject:
                    require(len(seq)>=3, '滑动缺少移动或抬起')
                require(len(seq)>=2 and seq[0][0]=='down' and seq[-1][0]=='up' and all(v[0]=='move' and row['args'][0]=='swipe' for v in seq[1:-1]), '输入序列缺失或重复')
            require(len({v[1] for v in inject})==1, '注入进程改变')
            if row['args'][0]!='swipe':
                require(all(b[1]==a[1]+1 for a,b in zip(delivery,delivery[1:])), '投递序号不连续')
            require(all(abs(inject[i][2]-delivery[i][2])<=5 for i in (0,-1)), '投递时间不匹配')
            if row['args'][0] in ('click', 'swipe'):
                require(len(pulses)==2, '缺少已匹配的迟发活动')
                self.check_pointer_press(row, final=True)
                if row['args'][0]=='swipe' and pulses[1][2]<inject[-1][2]:
                    require(self.swipe_move_at(row, pulses[1][2]), '滑动期间迟发广播前缺少连续移动点')
                require(all(row['start'] <= stamp <= row['end'] for stamp in
                            [pulses[0][2], *(event[2] for event in inject), *(event[2] for event in delivery)]), '指针证据超出命令区间')
            else:
                require(len(pulses)==2 and abs(delivery[0][2]-pulses[0][2])<=5, '缺少已匹配的迟发活动')
            require(watermark>=max(row['end'],pulses[-1][2])+1500, '缺少已匹配的迟发活动或稳定期')
        rows,self.pending = self.pending,[]
        return rows

    @staticmethod
    def swipe_move_at(row, stamp):
        for point in reversed(row['inject']):
            if point[2]<=stamp:
                return point[0]=='move' and stamp-point[2]<=SWIPE_POINT_MS
        return False

    def check_pointer_press(self, row, final=False):
        first = row['pulses'][0][2]
        if row['args'][0]=='swipe' and row['inject']:
            inject = row['inject']
            require(inject[-1][0]!='up' or first<=inject[-1][2], '滑动首次广播发生在抬起之后')
            if first-inject[0][2]>POINTER_CAUSAL_MS and self.swipe_move_at(row, first):
                delivery = row['delivery']
                if delivery:
                    require(delivery[0][2]<=first and abs(delivery[0][2]-inject[0][2])<=5, '滑动起点与目标按下投递不匹配')
                else:
                    require(not final and self.clock()<row['pointerEvidenceDeadlineNs'], '滑动缺少目标按下投递')
                return
        for source in ('inject','delivery'):
            seq = row[source]
            if seq:
                phase, _, stamp = seq[0][:3]
                require(phase=='down' and 0 <= first-stamp <= POINTER_CAUSAL_MS,
                        '指针首次广播没有因果窗口内的项目按下与目标投递')
            else:
                require(not final and self.clock() < row['pointerEvidenceDeadlineNs'], '指针首次广播等待按下或目标投递超时')

    def check_pointer_arrivals(self):
        for row in self.pending:
            if row['args'][0] in ('click', 'swipe') and row['pulses']:
                self.check_pointer_press(row)

    def check_first_pulses(self, watermark):
        self.check_pointer_arrivals()
        for row in self.pending:
            if row['args'][0]=='keyEvent' and row['pulses'] and watermark > row['pulses'][0][2]+10:
                for seq in (row['inject'], row['delivery']):
                    require(seq and seq[0][0]=='down' and abs(seq[0][2]-row['pulses'][0][2])<=5,
                            '首次广播没有对应的项目按下与系统投递')
