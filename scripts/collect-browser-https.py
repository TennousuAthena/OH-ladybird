#!/usr/bin/env python3
import argparse
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='在已安装候选包上采集 HTTPS 网页与证书错误页的实际文字')
    parser.add_argument('--device', required=True)
    parser.add_argument('--hap', type=Path, required=True)
    parser.add_argument('--conditions', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    parser.add_argument('--ocr', type=Path, default=Path('build/read-device-screenshot'))
    args = parser.parse_args()
    root = args.output_dir
    root.mkdir(parents=True, exist_ok=False)
    sites = [('example', 'https://example.com/', 'Example Domain'), ('kiwi', 'https://debug.kiwi.moe/', 'debug.kiwi.moe · Kiwi 网络诊断与调试')]
    for sub in ['self-signed','expired','wrong.host','untrusted-root']:
        url = 'https://' + sub + '.badssl.com/'
        sites.append((sub, url, 'Can’t reach ' + sub + '.badssl.com'))
    rows = {}
    def hdc(*cmd):
        reply = subprocess.run([args.hdc,'-t',args.device,*cmd],text=True,capture_output=True,check=True,timeout=30)
        if '[Fail]' in reply.stdout + reply.stderr: raise RuntimeError(reply.stdout + reply.stderr)
        return reply.stdout
    for label,url,title in sites:
        dest=root/label
        run = subprocess.run([sys.executable, str(Path(__file__).with_name('collect-browser-startup.py')), '--device',args.device,'--hdc',args.hdc,'--hap',str(args.hap),'--conditions',str(args.conditions),'--service-model','site-isolated','--expected-title',title+' - Ladybird','--runs','1','--url',url,'--output-dir',str(dest)])
        time.sleep(4)
        remote='/data/local/tmp/https-'+uuid.uuid4().hex+'.jpeg'
        try:
            hdc('shell','snapshot_display','-f',remote)
            hdc('file','recv',remote,str(dest/'display.jpeg'))
        finally: hdc('shell','rm','-f',remote)
        document=json.loads(subprocess.check_output([args.ocr, dest/'display.jpeg']))
        (dest/'display-text.json').write_text(json.dumps(document,indent=2,ensure_ascii=False))
        lower=' '.join(r['text'] for r in document['regions']).lower()
        if label=='example': outcome='可信页面' if 'example domain' in lower and 'documentation' in lower else '未确认'
        elif label=='kiwi': outcome='可信页面' if 'webgl' in lower and run.returncode==0 else '未确认'
        elif 'ssl verification failed' in lower: outcome='证书验证拒绝'
        elif 'ssl handshake failed' in lower: outcome='握手失败，原因未区分'
        else: outcome='未确认'
        rows[label]=dict(url=url,ready=run.returncode==0,outcome=outcome)
        (root/'summary.json').write_text(json.dumps(rows,indent=2,ensure_ascii=False))
        print(label,outcome,flush=True)
    return 0 if all(row['ready'] and row['outcome'] in ('可信页面','证书验证拒绝') for row in rows.values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
