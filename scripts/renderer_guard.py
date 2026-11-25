"""Read-only host guard for one HAD-W32 benchmark arm.

Use renderer_guard(device, hdc, directory) with a fresh per-arm directory.
Call checkpoint() throughout the workload and accept results only after exit.
The 250 ms pause follows each sequential sample. Per-command monotonic times
bound the observations; a stream entirely between two dumps can go unseen.
"""
import hashlib
import json
import re
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path


MUSIC = 'com.huawei.hmsapp.music'
DISTRIBUTED = 'hidumper -s AudioDistributed'
ROUTES = 'hidumper -s AudioPolicyService -a -d'
VOLUME = 'hidumper -s AudioPolicyService -a -v'
STREAMS = 'hidumper -s AudioPolicyService -a -s'
PROCESSES = 'ps -A -o PID,PPID,UID,NAME,ARGS'
MAX_SAMPLE_SECONDS = 6
SECOND_NS = 1_000_000_000
AUDITED_MODE = 'audited-zero-hit'
WORKLOADS = ('Speedometer3.1','MotionMark1.2','mirror-go','mirror-lua','mirror-python','fps')
EXPRESSIONS = ('<audio','<video','AudioContext','new Audio','speechSynthesis','WebAudio','.play(')
MARKER = b'\n--renderer-guard-40--\n'
SEPARATOR = "printf '\\n--renderer-guard-40--\\n'"
TIMED_RENDERERS = (' && '+SEPARATOR+' && ').join((
    'date +%s.%N',DISTRIBUTED+' -a -p',STREAMS,
    'if test -r /proc/29893/status; then cat /proc/29893/status; fi',
    'if test -r /proc/29893/cmdline; then cat /proc/29893/cmdline; fi','date +%s.%N'))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def one(text, pattern):
    values = re.findall(pattern, text, re.M)
    require(len(values)==1, f'音频回执字段缺失或重复 {pattern}')
    return values[0]


def field(text, name, pattern):
    return one(text, r'^  - '+re.escape(name)+r': ('+pattern+r')$')


def playback_inventory(dump):
    section = one(dump,r'^Playback Streams\n([\s\S]*?)^Hpae AudioServer Record source Dump:')
    blocks = re.split(r'^  Stream \d+$',section,flags=re.M)[1:]
    return [dict(pid=field(block,'Process Id',r'[1-9]\d*'), uid=field(block,'User Id',r'[1-9]\d*'),
                 app=field(block,'Application Name',r'\S+'), state=field(block,'Status',r'\S+')) for block in blocks]


def process_owner(processes, pid):
    uid,name,args = one(processes,r'^[ \t]*'+pid+r'[ \t]+\d+[ \t]+(\d+)[ \t]+(\S+)[ \t]+([^\n]+)$')
    return dict(uid=uid,name=name,args=args.strip())


def renderer(dump, policy):
    section = one(dump, r'^Playback Streams\n([\s\S]*?)^Hpae AudioServer Record source Dump:')
    count = int(one(dump, r'^ - currentRendererStreamCnt is (\d+)$'))
    policy = one(policy,r'^AudioRenderer stream:\n([\s\S]*?)^AudioCapturer stream:')
    counts = [int(one(section, r'^- (\d+) Playback stream \(s\) available:$')),
              int(one(policy, r'^ - audiorenderer stream size : (\d+)$')),
              int(one(dump, r'^  - audio stream volume size: (\d+)$')),
              len(re.findall(r'^  Stream \d+$',section,re.M)),
              len(re.findall(r'^  - Application Name:',section,re.M)),
              len(re.findall(r'^  - session id:',dump,re.M)),
              len(re.findall(r'^  sessionId:',dump,re.M)),
              len(re.findall(r'^ - streamId :',policy,re.M))]
    require(count in (0,1) and all(value==count for value in counts), '渲染流数不符或存在额外渲染流')
    usage = re.findall(r'^  - appUseNumMap_ appUid: (\d+)\n  - appUseNumMap_ appUid created stream: (\d+)$',dump,re.M)
    require(len(usage)==len(dict(usage)) and dump.count('  - appUseNumMap_ ')==2*len(usage) and
            sum(int(value) for _,value in usage)==count,'UID 渲染流计数不一致')
    if count==0:
        require(section.strip()=='- 0 Playback stream (s) available:' and policy.strip()=='- audiorenderer stream size : 0', '零流回执含未归属字段')
        require(not re.search(r'^  - (?:appid:|Current stream status:|Current (?:read|write) position:)',dump,re.M), '零流包含未归属会话')
        return None
    stream = dict(session=int(field(section,'Stream Id',r'[1-9]\d*')),
                  pid=int(field(section,'Process Id',r'[1-9]\d*')),
                  uid=int(field(section,'User Id',r'[1-9]\d*')),
                  app=field(section,'Application Name',r'\S+'), state=field(section,'Status',r'\S+'),
                  started=field(section,'Stream Start Time',r'\S[^\n]*'),
                  serverState=field(dump,'Current stream status',r'\S+'),
                  policyState=one(policy,r'^ - rendererState : (\d+)$'),
                  policyStatus=one(policy,r'^ - rendererStatus : (\d+)$'),
                  read=int(field(dump,'Current read position',r'\d+')),
                  written=int(field(dump,'Current write position',r'\d+')))
    require(stream['app']==MUSIC and stream['state']=='STOPPED/PAUSED' and stream['serverState']=='IDEL',
            f'未获准的渲染流 {stream}')
    pid, uid, session = map(str,(stream['pid'],stream['uid'],stream['session']))
    require(dict(usage).get(uid)=='1' and stream['policyState']==stream['policyStatus']=='1','Music 策略状态或 UID 计数未核实')
    require(one(dump,r'^  - session id:(\d+)$')==session and one(dump,r'^  - appid:(\d+)$')==pid and
            one(dump,r'^  sessionId: (\d+) +streamType: 1 +streamUsage: 1 +appUid: (\d+) +appPid: (\d+) ')==(session,uid,pid),
            'AudioDistributed 流归属不一致')
    require(one(policy,r'^ - streamId : (\d+)$')==session and one(policy,r'^ - clientUID : (\d+)$')==uid and
            one(policy,r'^ - streamUsage : (\d+)$')=='1', 'AudioPolicy 流归属不一致')
    return stream


def identity(stream, processes, status, cmdline):
    pid, uid = str(stream['pid']), str(stream['uid'])
    require(process_owner(processes,pid)==dict(uid=uid,name=MUSIC,args=MUSIC),'渲染流进程身份不一致')
    proc_identity(pid,uid,status,cmdline)


def proc_identity(pid, uid, status, cmdline):
    require(one(status,r'^Pid:[ \t]+(\d+)$')==pid and one(status,r'^Uid:[ \t]+([\d\t ]+)$').split()==[uid]*4 and
            one(status,r'^Name:[ \t]+(\S+)$') in (MUSIC,MUSIC[-15:]) and
            cmdline.rstrip(b'\0')==MUSIC.encode() and b'\0' in cmdline, '渲染流进程身份不一致')


def speaker(dump, routes, streams, music):
    require(one(routes,r'^Highest priority output device: (\w+)[ \t]*$')=='SPEAKER' and
            one(dump,r'^  - active output device: (\d+)$')=='2', '当前输出未同时证实为 SPEAKER')
    one(routes,r'^  - device name:SPEAKER\n  - device type:2\n  - device id:(\d+)\n  - device role:2$')
    if music:
        require(one(streams,r'^ - deviceType : (\d+)$')=='2' and one(dump,r'^  - device type: (\d+)$')=='2',
                'Music 渲染流路由未证实为 SPEAKER')


def volume_tables(volume, routes):
    named = re.findall(r'^ - ([A-Z_]+): (\d+)[ \t]*$',volume,re.M)
    levels = re.findall(r'^  - (?:samplingAudioStreamTypeate|AudioStreamType): (\d+)\s+volumeLevel: (\d+)$',volume,re.M)
    mutes = re.findall(r'^  - AudioStreamType: (\d+)\s+streamMuteStatus: ([01])$',volume,re.M)
    require({'VOICE_CALL','MUSIC','RING','VOICE_ASSISTANT','SYSTEM','WAKEUP','VOICE_COMMUNICATION','CAMCORDER'}<=dict(named).keys() and
            {'0','1','2','4','5','6','7','12','18'}<=dict(levels).keys() and dict(levels).keys()==dict(mutes).keys() and
            all(len(rows)==len(dict(rows)) for rows in (named,levels,mutes)), '音量表或静音位缺失')
    one(volume,r'^  - ringerMode: (\d+)$')
    one(volume,r'^ MUSIC: mute = ([01]) +minLevel')
    table = one(routes,r'^Volume Info for all devices:\n((?: - [^\n]+\n?)+)')
    devices = {}
    for line in table.splitlines():
        match = re.fullmatch(r' - DeviceType: (\w+)\s+AudioStreamType: (\w+)\s+VolumeValue: (\d+)[ \t]*',line)
        require(match,'路由音量表格式未知')
        devices.setdefault(match[1],[]).append(match[2])
    expected = set(re.findall(r'^  - device name:(\w+)\n  - device type:',routes,re.M))
    require(expected and expected<=devices.keys(), '设备音量表缺失')
    for names in devices.values():
        require({'MUSIC','RING','SYSTEM','ALARM','VOICE_CALL','NOTIFICATION','DTMF','VOICE_ASSISTANT','ACCESSIBILITY','ULTRASONIC','WAKEUP'}<=set(names)
                and names.count('UNKNOWN')>=2, '设备音量行缺失')


def save(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


class Monitor:
    poll_pause = .25

    def __init__(self, read, directory):
        self.read, self.directory = read, Path(directory)
        self.stop = threading.Event()
        self.observed = threading.Event()
        self.error = None
        self.baseline = None
        self.last = time.monotonic()
        self.thread = threading.Thread(target=self.poll,name='renderer-guard')

    def sample(self, label):
        directory = self.directory/label
        directory.mkdir()
        start = time.monotonic()
        receipt = dict(startNs=time.monotonic_ns(), phase=label, commands=[])

        def raw(name, command):
            call = dict(command=command,startNs=time.monotonic_ns())
            receipt['commands'].append(call)
            try:
                data = self.read(command)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:
                (directory/name).write_bytes(error.stdout or b'')
                (directory/(name+'.stderr')).write_bytes(error.stderr or b'')
                raise
            finally:
                call['endNs'] = time.monotonic_ns()
            (directory/name).write_bytes(data)
            require(data and b'[Fail]' not in data and b'hidumper: invalid arg' not in data, '读取失败 '+command)
            return data

        try:
            routes = raw('routes.txt',ROUTES).decode()
            if label in ('before','after'):
                volume = raw('volume.txt',VOLUME).decode()
                volume_tables(volume,routes)
            dump = raw('AudioDistributed.txt',DISTRIBUTED).decode()
            streams = raw('policy-streams.txt',STREAMS).decode()
            inventory = playback_inventory(dump)
            receipt['playback'] = inventory
            receipt['currentRendererStreamCnt'] = int(one(dump,r'^ - currentRendererStreamCnt is (\d+)$'))
            if inventory:
                processes = raw('processes.txt',PROCESSES).decode()
                for entry in inventory:
                    entry['process'] = process_owner(processes,entry['pid'])
            music = renderer(dump,streams)
            receipt['renderer'] = music
            if music:
                pid = music['pid']
                identity(music,processes,raw('status.txt',f'cat /proc/{pid}/status').decode(),
                         raw('cmdline.bin',f'cat /proc/{pid}/cmdline'))
            speaker(dump,routes,streams,music)
            if label=='before':
                self.baseline = music
            else:
                require(music is None or music==self.baseline, '既有暂停流的归属、会话、状态或位置改变')
            require(time.monotonic()-start<=MAX_SAMPLE_SECONDS, '音频采样超时')
            receipt['ok'] = True
            self.last = time.monotonic()
        except BaseException as exc:
            receipt.update(ok=False,error=str(exc))
            raise
        finally:
            receipt['endNs'] = time.monotonic_ns()
            save(directory/'receipt.json',receipt)

    def poll(self):
        index = 2
        try:
            while not self.stop.wait(self.poll_pause):
                require(time.monotonic()-self.last<MAX_SAMPLE_SECONDS, '音频轮询中断')
                self.sample(f'during-{index:05d}')
                self.observed.set()
                index += 1
        except BaseException as exc:
            self.error = exc
            self.observed.set()

    def checkpoint(self):
        if not self.observed.wait(MAX_SAMPLE_SECONDS):
            self.error = RuntimeError('缺少轮内后台采样')
        if self.error is not None:
            raise RuntimeError(f'音频轮询失败 {self.error}') from self.error
        if not self.thread.is_alive() or time.monotonic()-self.last>MAX_SAMPLE_SECONDS:
            self.error = RuntimeError('缺少近期音频轮询')
            raise self.error


def bind_audit(workload, audit, directory):
    require(workload in WORKLOADS and audit is not None,'工作负载未获准使用零命中模式')
    data = Path(audit).read_bytes()
    record = json.loads(data)
    require(record.get('workload')==workload or ('workload' not in record and workload=='Speedometer3.1' and
            record.get('tree')=='f67a67ef89ac4fd2bd53febfabfc0a326951da4c'),'审计工作负载不符')
    files = record.get('files')
    require(record.get('hits')==[] and sorted(record.get('expressions',[]))==sorted(EXPRESSIONS) and
            isinstance(files,dict) and files and all(isinstance(digest,str) and re.fullmatch('[0-9a-f]{64}',digest)
            for digest in files.values()),'缺少零命中资源审计')
    (directory/'source-audit.json').write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def epoch_ns(raw):
    match = re.fullmatch(rb'(\d+)\.(\d{9})\s*',raw)
    require(match,'缺少设备纳秒时间')
    return int(match[1])*SECOND_NS+int(match[2])


def pinned_music(music):
    require((music['pid'],music['uid'],music['session'],music['app'],music['state'],music['started'])==
            (29893,20020057,100013,MUSIC,'STOPPED/PAUSED','Wed Nov 25 01:11:46 2026'),'不属于已知暂停 Music 实例')


def fast_renderer(dump, policy):
    section = one(dump,r'^Playback Streams\n([\s\S]*)\Z')
    count = int(one(section,r'^- (\d+) Playback stream \(s\) available:$'))
    policy = one(policy,r'^AudioRenderer stream:\n([\s\S]*?)^AudioCapturer stream:')
    size = int(one(policy,r'^ - audiorenderer stream size : (\d+)$'))
    require(count==size and count in (0,1),'快速播放与策略流计数不符或有额外流')
    if not count:
        require(section.strip()=='- 0 Playback stream (s) available:' and policy.strip()=='- audiorenderer stream size : 0','零流含额外记录')
        return count,None
    require(re.findall(r'^  Stream (\d+)$',section,re.M)==['1'],'额外或缺失播放流')
    music = dict(session=int(field(section,'Stream Id',r'\d+')),pid=int(field(section,'Process Id',r'\d+')),
                 uid=int(field(section,'User Id',r'\d+')),app=field(section,'Application Name',r'\S+'),
                 state=field(section,'Status',r'\S+'),started=field(section,'Stream Start Time',r'[^\n]+'))
    pinned_music(music)
    for key,value in [('streamId','100013'),('clientUID','20020057'),('streamUsage','1'),('rendererState','1'),('rendererStatus','1')]:
        require(one(policy,r'^ - '+key+r' : (\d+)$')==value,'策略渲染流不符 '+key)
    return count,music


class AuditedMonitor(Monitor):
    poll_pause = .05

    def __init__(self, read, directory):
        super().__init__(read,directory)
        self.previous = None
        self.max_interval_ns = 0

    def snapshot(self, label):
        directory = self.directory/label
        directory.mkdir(exist_ok=True)
        receipt = dict(startNs=time.monotonic_ns(),ok=False)

        def raw(name,command):
            data = self.read(command)
            (directory/name).write_bytes(data)
            require(data and b'[Fail]' not in data,'缺少完整回执 '+command)
            return data

        try:
            routes = raw('routes.txt',ROUTES).decode()
            volume = raw('volume.txt',VOLUME).decode()
            receipt['priorityOutput'] = one(routes,r'^Highest priority output device: (\w+)[ \t]*$')
            volume_tables(volume,routes)
            dump = raw('AudioDistributed-full.txt',DISTRIBUTED).decode()
            policy = raw('full-policy-streams.txt',STREAMS).decode()
            music = renderer(dump,policy)
            receipt['currentRendererStreamCnt'] = int(one(dump,r'^ - currentRendererStreamCnt is (\d+)$'))
            receipt['renderer'] = music
            if music:
                pinned_music(music)
                identity(music,raw('processes.txt',PROCESSES).decode(),raw('full-status.txt','cat /proc/29893/status').decode(),
                         raw('full-cmdline.bin','cat /proc/29893/cmdline'))
                if label=='before':
                    self.baseline = music
                require(self.baseline is None or self.baseline==music,'暂停流前后状态或位置不同')
            receipt['ok'] = True
        except BaseException as error:
            receipt['error'] = str(error)
            raise
        finally:
            receipt['endNs'] = time.monotonic_ns()
            save(directory/'full-receipt.json',receipt)

    def sample(self, label):
        directory = self.directory/label
        directory.mkdir(exist_ok=True)
        receipt = dict(phase=label,startNs=time.monotonic_ns(),ok=False)

        try:
            start = time.monotonic_ns()
            previous = self.previous
            receipt['hostStartNs'] = start
            try:
                packet = self.read(TIMED_RENDERERS)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:
                (directory/'sample.bin').write_bytes(error.stdout or b'')
                (directory/'stderr.bin').write_bytes(error.stderr or b'')
                raise
            finally:
                end = time.monotonic_ns()
                receipt['hostEndNs'] = end
                receipt['hostIntervalNs'] = end-(previous[0] if previous else start)
                self.max_interval_ns = max(self.max_interval_ns,receipt['hostIntervalNs'])
            (directory/'sample.bin').write_bytes(packet)
            parts = packet.split(MARKER)
            require(len(parts)==6 and b'[Fail]' not in packet,'设备采样分段不完整')
            first,dump,policy,status,cmdline,last = parts
            for name,raw in [('AudioDistributed-playback.txt',dump),('policy-streams.txt',policy),('status.txt',status),('cmdline.bin',cmdline)]:
                (directory/name).write_bytes(raw)
            first,last = epoch_ns(first),epoch_ns(last)
            device_interval = last-(previous[1] if previous else first)
            receipt.update(deviceStartNs=first,deviceEndNs=last,deviceIntervalNs=device_interval)
            self.max_interval_ns = max(self.max_interval_ns,device_interval)
            require(last>first>0 and (previous is None or first>=previous[2]),'设备采样时钟停滞或倒退')
            require(max(receipt['hostIntervalNs'],device_interval)<=SECOND_NS,
                    f"渲染采样间隔超过 1 秒 hostNs={receipt['hostIntervalNs']} deviceNs={device_interval}")
            count,music = fast_renderer(dump.decode(),policy.decode())
            receipt['playbackCount'] = count
            receipt['renderer'] = music
            if music:
                proc_identity('29893','20020057',status.decode(),cmdline)
            self.previous = (start,first,last)
            self.last = time.monotonic()
            receipt['ok'] = True
        except BaseException as error:
            receipt['error'] = str(error)
            raise
        finally:
            receipt['endNs'] = time.monotonic_ns()
            save(directory/'receipt.json',receipt)

    def checkpoint(self):
        super().checkpoint()
        age = time.monotonic_ns()-self.previous[0]
        if age>SECOND_NS:
            self.max_interval_ns = max(self.max_interval_ns,age)
            self.error = RuntimeError(f'未按时取得渲染回执 hostIntervalNs={age}')
            raise self.error


@contextmanager
def renderer_guard(device, hdc, directory, *, mode='strict', workload=None, audit=None):
    require(device and hdc,'缺少设备或 HDC 标识')
    directory = Path(directory)
    directory.mkdir(parents=True,exist_ok=False)

    def read(command):
        return subprocess.run([str(hdc),'-t',device,'shell',command],check=True,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,timeout=3).stdout

    require(mode in ('strict',AUDITED_MODE),'未知音频守卫模式')
    audited = mode==AUDITED_MODE
    guard = AuditedMonitor(read,directory) if audited else Monitor(read,directory)
    summary = dict(device=device,mode=mode,ok=False)
    try:
        if audited:
            summary.update(workload=workload,auditSha256=bind_audit(workload,audit,directory))
        else:
            require(workload is None and audit is None,'审计参数需要显式指定零命中模式')
        if audited:
            guard.snapshot('before')
        guard.sample('before')
        try:
            guard.sample('during-00001')
            guard.thread.start()
            if audited:
                summary['bodyStartNs'] = time.monotonic_ns()
            yield guard
            guard.checkpoint()
        finally:
            if audited:
                summary['bodyEndNs'] = time.monotonic_ns()
            guard.stop.set()
            if guard.thread.ident is not None:
                guard.thread.join()
            try:
                try:
                    guard.sample('after')
                finally:
                    if audited:
                        guard.snapshot('after')
            finally:
                for name in ('volume.txt','routes.txt'):
                    before, after = (directory/phase/name for phase in ('before','after'))
                    summary[name] = before.is_file() and after.is_file() and before.read_bytes()==after.read_bytes()
            if not audited:
                require(summary['volume.txt'] and summary['routes.txt'],'前后音量或路由原表字节改变')
            if guard.error is not None:
                raise RuntimeError(f'中段音频守卫失败 {guard.error}') from guard.error
        summary['ok'] = True
    except BaseException as exc:
        summary['error'] = str(exc)
        raise
    finally:
        if audited:
            summary['maxIntervalNs'] = guard.max_interval_ns
        save(directory/'summary.json',summary)
