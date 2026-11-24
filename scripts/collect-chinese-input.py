#!/usr/bin/env python3
import argparse
import json
import shlex
import subprocess
import time
import uuid
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='通过当前系统输入法在两个网页输入框组合、选词、删除与切焦重入')
    parser.add_argument('--device', required=True)
    parser.add_argument('--port', type=int, required=True)
    parser.add_argument('--results', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--ocr', type=Path, required=True)
    parser.add_argument('--hdc', default='/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc')
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    rid = uuid.uuid4().hex
    port = 'tcp:' + str(args.port)
    def hdc(*cmd):
        r = subprocess.run([args.hdc, '-t', args.device, *map(str,cmd)], capture_output=True, text=True, check=True, timeout=30)
        if '[Fail]' in r.stdout + r.stderr: raise RuntimeError(r.stdout + r.stderr)
        return r.stdout
    def shell(*cmd): return hdc('shell',shlex.join(list(map(str,cmd))))
    def grab(label):
        remote='/data/local/tmp/ohlb-ime-'+rid+'.jpeg'; image=out/(label+'.jpeg')
        try:
            shell('snapshot_display','-f',remote);hdc('file','recv',remote,image)
        finally: shell('rm','-f',remote)
        regions=json.loads(subprocess.check_output([args.ocr,image]))['regions']
        (out/(label+'.json')).write_text(json.dumps(regions,ensure_ascii=False,indent=2))
        return regions
    def click(region, below=False):
        left,top,right,bottom=region['bounds'];y=bottom+(bottom-top) if below else (top+bottom)//2
        shell('uitest','uiInput','click',(left+right)//2,y)
    def pinyin(word):
        for letter in word:
            code=2017+ord(letter)-ord('a');shell('uinput','-K','-d',code,'-u',code)
        time.sleep(.4)
    def key(code): shell('uitest','uiInput','keyEvent',code)
    if port in hdc('fport','ls').split(): raise RuntimeError('端口已占用')
    hdc('rport',port,port)
    try:
        (out/'ime.txt').write_text(shell('hidumper','-s','InputMethodService','-a','-a'))
        shell('aa','force-stop','moe.kiwi.ladybird');time.sleep(1)
        url=f'http://127.0.0.1:{args.port}/ime-acceptance.html?run={rid}'
        launch=shell('aa','start','-a','QAbility','-b','moe.kiwi.ladybird','-m','entry','--ps','io.qt.appArgsJson',json.dumps(['--diagnostic-run-id='+rid,url]));(out/'start.txt').write_text(launch)
        for attempt in range(8):
            time.sleep(1);regions=grab('launch-'+str(attempt))
            dismiss = next((region for region in regions if region['text'] == 'Not now'), None)
            if dismiss and any('Ladybird quit unexpectedly' in region['text'] for region in regions):
                click(dismiss)
                continue
            if any(r['text']=='第一个输入框' for r in regions):break
        else:raise RuntimeError('尚未找到测试页')
        first=next(r for r in regions if r['text']=='第一个输入框');second=next(r for r in regions if r['text']=='第二个输入框');save=next(r for r in regions if '记录输入结果' in r['text'])
        click(first,True);time.sleep(1);pinyin('wo');grab('first-candidate');key(2050)
        click(second,True);time.sleep(.6);pinyin('nihao');grab('second-candidate');key(2050);key(2055)
        click(first,True);time.sleep(.6);pinyin('wo');key(2050);grab('reentry');click(save)
        for attempt in range(15):
            file=args.results/(rid+'.json')
            if file.exists():break
            time.sleep(.2)
        else:raise RuntimeError('输入事件记录未回传')
        result=json.loads(file.read_bytes())['result']; (out/'events.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
        values=result['state']['values'];ends=[e for e in result['events'] if e['type']=='compositionend']; chinese=lambda text:any(0x3400<=ord(c)<=0x9fff for c in text)
        summary=dict(runId=rid,values=values,commits=[e['data'] for e in ends],passed=[e['field'] for e in ends]==['first','second','first'] and all(chinese(e['data']) for e in ends) and values[0]==ends[0]['data']+ends[-1]['data'] and values[1]==ends[1]['data'][:-1]);(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(summary);return 0 if summary['passed'] else 1
    finally:hdc('fport','rm',port,port)


if __name__=='__main__':raise SystemExit(main())
