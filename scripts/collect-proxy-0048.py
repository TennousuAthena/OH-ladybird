import argparse
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
BUNDLE = 'moe.kiwi.ladybird'
SDK = Path('/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony')


def main():
    parser = argparse.ArgumentParser(description='独占测试网络上的 Ladybird 系统代理双回执')
    parser.add_argument('--device', required=True)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--hap', required=True, type=Path, help='本轮已安装包的本地副本')
    parser.add_argument('--mode', choices=['wifi-settings', 'instrumented-emulator'], required=True)
    parser.add_argument('--bind', default='127.0.0.1', help='wifi-settings 填隔离 SSID 上的主机 IPv4')
    parser.add_argument('--sdk', type=Path, default=SDK)
    parser.add_argument('--ocr', type=Path, default=Path('build/read-device-screenshot'))
    parser.add_argument('--cold-control', action='store_true', help='探针模式，直连阶段重启进程')
    args = parser.parse_args()
    if args.cold_control and args.mode != 'instrumented-emulator':
        parser.error('正式包必须验证同进程切换')
    emulator = args.mode == 'instrumented-emulator'
    if emulator != (args.bind == '127.0.0.1'):
        parser.error('模拟器使用回环转发，专用 Wi-Fi 使用独立接口')
    if not emulator and not sys.stdin.isatty():
        parser.error('Wi-Fi 模式需持机者在系统设置中核对专用 SSID 并恢复')
    if not emulator:
        test_ssid = input('仅在主机与设备已通过同一无上行专用 Wi-Fi 建立无线 HDC、设备无其他上行或 VPN 时，输入当前专用 SSID；现网请直接回车退出：').strip()
        if not test_ssid:
            parser.error('缺少独立测试网络；请保留当前网络和无线 HDC')
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    remote = '/data/local/tmp/lb0048-' + uuid.uuid4().hex
    results = dict(mode=args.mode, target=args.device, suppliedHapSha256=hashlib.file_digest(args.hap.open('rb'), 'sha256').hexdigest(), phases={})

    def hdc(*words):
        result = subprocess.run([args.sdk/'toolchains/hdc', '-t', args.device, *map(str,words)], check=True,
                                capture_output=True, text=True, timeout=40)
        if '[Fail]' in result.stdout + result.stderr:
            raise RuntimeError(result.stdout + result.stderr)
        return result.stdout.strip()

    def shell(*words):
        return hdc('shell', shlex.join(list(map(str,words))))

    def save():
        (out/'summary.json').write_text(json.dumps(results, indent=2, ensure_ascii=False)+'\n')

    def read_proxy():
        lines = shell(remote).splitlines()
        status, host, port, count, *exclude = lines
        if len(exclude) != int(count):
            raise RuntimeError('代理读回排除表不完整')
        return dict(rc=int(status), host=host, port=int(port), exclude=exclude)

    def wifi_route():
        route = shell('ip', '-4', 'route', 'get', args.bind).splitlines()[0]
        if not re.search(r'\bdev wlan\d+\b', route):
            raise RuntimeError('到测试主机的活动接口不是 Wi-Fi：' + route)
        return route

    def events():
        return [json.loads(line) for line in (out/'events.jsonl').read_text().splitlines() if line.endswith('}')]

    def wait_for(check, seconds=20):
        deadline = time.monotonic()+seconds
        while time.monotonic()<deadline:
            value = check()
            if value:
                return value
            time.sleep(.25)
        raise RuntimeError('等待超时：'+check.__name__)

    def launch(url, port=None):
        command = ['aa','start','-b',BUNDLE,'-a','QAbility','-m','entry','--ps','io.qt.appArgsJson',json.dumps([url])]
        if port is not None:
            command += ['--pi','test.proxy0048.port',str(port)]
        reply = shell(*command)
        if 'start ability successfully' not in reply:
            raise RuntimeError(reply)

    def pids():
        browser = shell('pidof',BUNDLE)
        if not browser.isdecimal():
            raise RuntimeError('浏览器 PID 不唯一')
        report = shell('ps','-A','-o','PID,PPID,ARGS')
        request_servers=sorted(re.findall(r'^\s*(\d+)\s+\d+\s+'+re.escape(BUNDLE)+r':RequestServer\s*$', report, re.M))
        if not request_servers:
            raise RuntimeError('无法识别 RequestServer PID')
        return dict(browser=browser, requestServers=request_servers)

    def capture(phase):
        matches = wait_for(lambda:[e for e in events() if e.get('event')=='origin' and e['phase']==phase])
        result = results['phases'][phase] = dict(receipt=matches[0], processes=pids())
        shot=out/(phase+'.jpeg')
        def visible_receipt():
            shell('snapshot_display','-f',remote+'.jpeg')
            hdc('file','recv',remote+'.jpeg',shot)
            ocr=json.loads(subprocess.check_output([args.ocr,shot]))
            (out/(phase+'-ocr.json')).write_text(json.dumps(ocr,ensure_ascii=False))
            result['visible']=any(matches[0]['receipt'] in item['text'].replace(' ','') for item in ocr['regions'])
            return result['visible']
        wait_for(visible_receipt)
        if pids() != result['processes']:
            raise RuntimeError('页面回执与 OCR 核对期间浏览器或 RequestServer PID 改变')
        save()

    model = results['model'] = shell('param','get','const.product.model')
    if emulator and model != 'emulator':
        raise RuntimeError('探针模式只支持模拟器')
    with ExitStack() as cleanup:
        cleanup.callback(save)
        native = args.sdk/'native'
        subprocess.run([native/'llvm/bin/aarch64-unknown-linux-ohos-clang',HERE/'proxy-0048-read.c','-lnet_connection','-o',out/'read-proxy'],check=True)
        hdc('file','send',out/'read-proxy',remote)
        cleanup.callback(shell,'rm','-f',remote,remote+'.jpeg')
        shell('chmod','700',remote)
        if not emulator:
            results['operatorTestSSID'] = test_ssid
            results['testRoute'] = wifi_route()
            results['originalNetworkProxy'] = read_proxy()
            results['originalRoutes'] = shell('ip', '-4', 'route', 'show', 'default')
            def return_to_network():
                results['returnedNetworkProxy'] = read_proxy()
                results['returnedRoutes'] = shell('ip', '-4', 'route', 'show', 'default')
                results['originalNetworkVerified'] = (results['returnedNetworkProxy'] == results['originalNetworkProxy'] and results['returnedRoutes'] == results['originalRoutes'])
                if not results['originalNetworkVerified']:
                    raise RuntimeError('恢复后的默认路由或 SDK 读回与测试前不符')
            cleanup.callback(return_to_network)
        baseline=results['before']=read_proxy()
        if baseline['host'] or baseline['port'] or baseline['exclude'] or baseline['rc'] not in ((0,2100208) if emulator else (0,)):
            raise RuntimeError('测试网络已有代理或代理状态未知，已保留原设置')
        stream=cleanup.enter_context((out/'events.jsonl').open('w'))
        server=subprocess.Popen([sys.executable,HERE/'measure-proxy-0048.py','--bind',args.bind],stdout=stream)
        def stop_server():
            server.terminate()
            server.wait(timeout=10)
        cleanup.callback(stop_server)
        ready=wait_for(lambda:events())[0]
        urls=ready['urls']
        host,port=ready['proxy_endpoint'].split(':')
        if emulator:
            for number in (port,urlsplit(urls[0]).port):
                endpoint='tcp:'+str(number)
                if endpoint in hdc('fport','ls').split():
                    raise RuntimeError('端口已有转发')
                hdc('rport',endpoint,endpoint)
                cleanup.callback(hdc,'fport','rm',endpoint,endpoint)

        def restore():
            if emulator:
                shell('aa','force-stop',BUNDLE)
            else:
                if input('在专用 Wi-Fi 设置恢复原“无”，输入设置页当前 SSID：').strip() != results['operatorTestSSID']:
                    raise RuntimeError('恢复时 SSID 不符')
                results['restoredTestRoute'] = wifi_route()
            results['after']=read_proxy()
            results['restored']=results['after']==baseline
            if not results['restored']:
                raise RuntimeError('代理最终回读与初始值不符')
        cleanup.callback(restore)
        shell('aa','force-stop',BUNDLE)
        if not emulator:
            input(f'只在专用 SSID 设置手动代理 {host}:{port}，排除表留空，保存后按回车：')
            current=results['configured']=read_proxy()
            results['configuredRoute'] = wifi_route()
            if current!=dict(rc=0,host=host,port=int(port),exclude=[]):
                raise RuntimeError('活动网络未读回指定代理')
        launch(urls[0],int(port) if emulator else None)
        capture('proxy')
        if emulator:
            results['independentReaderWhileSet']=read_proxy()
            if results['independentReaderWhileSet'] != baseline:
                raise RuntimeError('其他进程观察到代理改变')
            def cleared_log():
                log=shell('hilog','-x','-P',results['phases']['proxy']['processes']['browser'],'-T','Proxy0048')
                return log if 'clear' in log and f'configured {host}:{port}' in log else ''
            log=wait_for(cleared_log,65)
            (out/'app-proxy.log').write_text(log)
            if 'cleared :0' not in log:
                raise RuntimeError('应用内清除未回读为空代理')
        else:
            input('将同一 SSID 代理清为“无”，回到原浏览器后按回车：')
        results['cleared']=read_proxy()
        if results['cleared']!=baseline:
            raise RuntimeError('清除回读与原设置不符')
        browser=results['phases']['proxy']['processes']['browser']
        results['coldControl'] = args.cold_control
        if args.cold_control:
            shell('aa','force-stop',BUNDLE)
            launch(urls[1])
        else:
            windows=shell('hidumper','-s','WindowManagerService','-a','-a')
            focus=re.search(r'^Focus window: (\d+)',windows,re.M)
            if not focus or not re.search(r'^\S+\s+\d+\s+'+browser+r'\s+'+focus[1]+r'\s+1\s',windows,re.M):
                raise RuntimeError('浏览器未获焦点')
            regions=json.loads((out/'proxy-ocr.json').read_text())['regions']
            links=[r['bounds'] for r in regions if r['text'].lower().endswith('direct receipt')]
            if len(links)!=1:
                raise RuntimeError('无法唯一定位回执页直连链接')
            left,top,right,bottom=links[0]
            shell('uitest','uiInput','click',(left+right)//2,(top+bottom)//2)
        capture('direct')
        records=events()[1:]
        expected=[('proxy','proxy',None),('origin','proxy','proxy'),('origin','direct','direct')]
        phases=results['phases']
        results['routesPassed']=(all(e['run']==ready['run'] for e in records)
                                 and [(e['event'],e['phase'],e.get('route')) for e in records]==expected
                                 and len({phases[p]['receipt']['receipt'] for p in phases})==2)
        results['sameBrowser']=browser==phases['direct']['processes']['browser']
        results['sameRequestServers']=phases['proxy']['processes']['requestServers']==phases['direct']['processes']['requestServers']
        process_check = results['sameBrowser'] and results['sameRequestServers']
        if args.cold_control:
            previous = set(phases['proxy']['processes']['requestServers'])
            process_check = not results['sameBrowser'] and previous.isdisjoint(phases['direct']['processes']['requestServers'])
        if not results['routesPassed'] or not process_check or not all(p['visible'] for p in phases.values()):
            raise RuntimeError('双回执、同进程或页面正文未通过')


if __name__=='__main__':
    main()
