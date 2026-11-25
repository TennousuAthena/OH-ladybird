"""Run a holder command under one continuous device activity journal."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import socketserver
import subprocess
import tempfile
import threading
import time

from input_guard import Ledger, STREAM_TIMEOUT, require


def run(args):
    args.output.mkdir(parents=True, exist_ok=False)
    prefix = [args.hdc, '-t', args.device, 'shell']
    ledger = Ledger()
    lock = threading.Condition()
    failures = []
    watermark = 0
    armed = False
    last_packet = time.monotonic()
    journal = (args.output/'events.jsonl').open('x',buffering=1)
    def save(kind, **fields):
        print(json.dumps(dict(kind=kind,hostNs=time.monotonic_ns(),**fields),ensure_ascii=False),file=journal)
    try:
        for attempt in range(3):
            before = time.monotonic_ns()//1000000
            raw = subprocess.check_output([*prefix,'date','+%s.%N'],text=True,timeout=5).strip()
            after = time.monotonic_ns()//1000000
            save('clock-sample',before=before,after=after,raw=raw)
            match = re.fullmatch(r'([0-9]{10})[.]([0-9]{9})',raw)
            require(match,'设备 date 未返回秒和九位小数')
            fraction = int(match[2])//1000000
            if after-before<=250 and fraction:
                break
            if attempt < 2:
                time.sleep(.05)
        require(after-before<=250,'设备时钟校准往返过长')
        require(fraction,'设备时钟样本无法证实毫秒精度')
        epoch = int(match[1])*1000+fraction
        low,high = epoch-after,epoch-before+1
        save('clock',device=args.device,before=before,after=after,epoch=epoch,low=low,high=high)
    except BaseException as error:
        save('aborted',reason=str(error) or type(error).__name__); journal.close(); raise
    def fail(reason):
        if not failures:
            failures.append(str(reason)); save('aborted',reason=str(reason),watermark=watermark,
                                             silenceMs=round((time.monotonic()-last_packet)*1000),armed=armed)
        lock.notify_all()
    tags = 'PowerSvc,UiTestKit_Server,InputKeyFlow,InputDeviceManager,PowerLock,LOGLIMIT'
    save('log-scope', tags=tags)
    feed = subprocess.Popen([*prefix,'hilog','-v','epoch','-T',tags],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='strict')
    closing = threading.Event()
    def monitor():
        nonlocal watermark,last_packet
        try:
            for line in feed.stdout:
                with lock:
                    match = re.fullmatch(r'(\d+)\.(\d{3})\s+(\d+)\s+(\d+)\s+\w\s+(\S+): (.*)',line.rstrip('\n'))
                    if not match:
                        require(not armed,'日志行格式无法核实'); continue
                    stamp = int(match[1])*1000+int(match[2])
                    if stamp < epoch and not armed:
                        continue
                    upper = time.monotonic_ns()//1000000+high+10
                    require(stamp <= upper, f'日志时间超前 stamp={stamp} upper={upper}')
                    if armed:
                        require(stamp>=epoch,'日志时钟倒退或迟到旧记录')
                        if re.search(r'(?i)LOGLIMIT|(?:dropped|skipped|lost)\s+\d+\s+(?:lines|logs)|\d+\s+(?:lines|logs)\s+(?:dropped|lost)',line):
                            raise InterruptedError('系统报告日志丢失或限流')
                        if any(label in line for label in ('USER_ACTIVITY','Add touchItem','Inject keyEvent','/multimodalinput/InputKeyFlow','/multimodalinput/InputDeviceManager')):
                            save('system',line=line.rstrip()); ledger.event(stamp,*match.groups()[2:])
                        ledger.check_first_pulses(stamp)
                    watermark=max(watermark,stamp); last_packet=time.monotonic(); lock.notify_all()
            if not closing.is_set():
                raise InterruptedError('实时系统日志已断流')
        except Exception as error:
            with lock: fail(error)
    thread = threading.Thread(target=monitor,daemon=True); thread.start()
    def healthy():
        require(not failures, failures[0] if failures else '')
        now = time.monotonic_ns()//1000000
        require(time.monotonic()-last_packet < STREAM_TIMEOUT, '实时日志长期无新记录')
        if armed:
            require(now+low-watermark < STREAM_TIMEOUT*1000, f'日志时间长期滞后 watermark={watermark} lower={now+low}')
        return now
    def wait_for_evidence(predicate, reason):
        deadline = time.monotonic() + STREAM_TIMEOUT
        while not predicate():
            healthy()
            require(time.monotonic() < deadline, reason)
            lock.wait(.05)
        return healthy()
    class Client(socketserver.StreamRequestHandler):
        def handle(self):
            with lock:
                try:
                    packet=json.loads(self.rfile.readline(4096))
                    if packet['action']=='restore-status' and packet['device']==args.device:
                        self.wfile.write((json.dumps(dict(ok=True,aborted=bool(failures),reason=next(iter(failures),None)))+'\n').encode()); return
                    now=healthy()
                    require(packet['device']==args.device,'设备不匹配'); action=packet['action']; save('command',packet=packet)
                    reply=dict(ok=True)
                    if action=='begin':
                        if now+low-watermark >= 1000:
                            require(not ledger.pending, '连续输入期间缺少近期日志证据')
                            now = wait_for_evidence(lambda: watermark >= now+high and time.monotonic_ns()//1000000+low-watermark < 1000,
                                                    '输入前未取得近期设备日志')
                        ledger.begin(packet['command'],packet['target'],now+low)
                    elif action=='end':
                        ledger.end(now+high)
                        if packet['defer']:
                            require(ledger.pending[-1]['args'][0]=='swipe','只允许滑动推迟结算')
                    elif action=='checkpoint':
                        require(not ledger.pending, '有未结算输入')
                        wait_for_evidence(lambda: watermark >= now+high, '检查点未收到越过边界的日志')
                    elif action=='failed':
                        raise InterruptedError(packet.get('reason') or '项目输入失败')
                    elif action!='settle':
                        raise InterruptedError('项目输入失败或协议错误')
                    if action=='settle' or (action=='end' and not packet['defer'] and not packet.get('sampling')):
                        wait_for_evidence(lambda: all(len(row['pulses'])==2 and watermark>=max(row['end'],row['pulses'][-1][2])+1500
                                                      for row in ledger.pending), '迟发活动或日志稳定期缺失')
                        rows=ledger.settle(watermark)
                        save('settled',inputs=rows,watermark=watermark)
                        reply['pulses']=[p[2] for p in rows[-1]['pulses']]
                except Exception as error:
                    fail(error); reply=dict(ok=False,error=str(error))
                self.wfile.write((json.dumps(reply)+'\n').encode())
    try:
        with tempfile.TemporaryDirectory(prefix='oh-input-',dir='/tmp') as tmp:
            path=tmp+'/guard.sock'
            with socketserver.UnixStreamServer(path,Client) as server:
                with lock:
                    wait_for_evidence(lambda: watermark>=epoch and time.monotonic_ns()//1000000+low-watermark < 1000, '实时日志未就绪')
                    armed=True
                    save('armed',watermark=watermark)
                worker=threading.Thread(target=server.serve_forever,daemon=True); worker.start()
                try:
                    child=subprocess.Popen(args.command,env=dict(os.environ,OH_LADYBIRD_INPUT_GUARD=path),start_new_session=True)
                    try:
                        while child.poll() is None:
                            with lock: healthy()
                            time.sleep(.05)
                        with lock:
                            finish=time.monotonic_ns()//1000000+high
                            wait_for_evidence(lambda: watermark>=finish, '结束时未收到越过边界的日志')
                            require(not ledger.pending,'结束时仍有未结算输入')
                            save('finished',watermark=watermark,returncode=child.returncode)
                        return child.returncode
                    except BaseException as error:
                        with lock: fail(str(error) or type(error).__name__)
                        if child.poll() is None:
                            child.send_signal(signal.SIGINT)
                            child.wait()
                        raise
                finally: server.shutdown()
    except BaseException as error:
        with lock: fail(str(error) or type(error).__name__)
        raise
    finally:
        closing.set()
        with lock: armed=False
        feed.terminate(); feed.wait(timeout=5); thread.join(timeout=2); journal.close()


if __name__=='__main__':
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hdc',default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--device',required=True); parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('command',nargs='+'); raise SystemExit(run(parser.parse_args()))
