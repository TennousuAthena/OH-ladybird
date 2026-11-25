import json
import re
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
api = runpy.run_path(str(HERE/'run-jetstream-subset.py'))
source = HERE.parent/'.local/src/ohos-browserbench-webkit/Websites/browserbench.org'


class SubsetTests(unittest.TestCase):
    def test_browser_driver(self):
        documented, = re.findall('~~~text\n(.*?)\n~~~',(HERE.parent/'docs/jetstream-audio-38.md').read_text(),re.S)
        self.assertEqual(documented.splitlines(),api['NAMES'])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rid,url = api['stage'](source,root,'http://127.0.0.1:1234/project')
            page = root/urlsplit(url).path.lstrip('/')
            script = '''const fs = require('node:fs');
                globalThis.window = {location:new URL(process.argv[2], 'http://localhost')};
                globalThis.document = {}; globalThis.isInBrowser = true; globalThis.isD8 = false;
                const driver = fs.readFileSync(process.argv[1], 'utf8');
                Function(driver).call(globalThis);
                console.log(JSON.stringify(JetStream.benchmarks.map(item=>item.name)));'''
            for selected, expected in [(url,60),(urlsplit(url).path,64)]:
                plans = json.loads(subprocess.check_output(['node','-e',script,page.with_name('JetStreamDriver.js'),selected]))
                self.assertEqual(len(plans),expected)
                self.assertEqual(set(plans),set(api['NAMES']) if expected == 60 else api['quiet']['JETSTREAM_TESTS'])
            init = next(block.split('</script>')[0] for block in page.read_text().split('<script>') if 'async function initialize()' in block)
            run_gate = '''let starts = 0, reads = 0;
                const window = {dispatchEvent() {}}, document = {getElementById: () => ({classList:{add(){},remove(){}}})};
                const location = {pathname: process.argv[2]};
                const JetStream = {benchmarks:JSON.parse(process.argv[3]).map(name=>({name})),initialize:()=>{starts++}};
                async function fetch() {reads++; return {ok:true,json:async()=>({runId:location.pathname.split('/')[1],suite:'JetStream2.2',ready:reads===2})};}
                eval(process.argv[1]+'; initialize().then(()=>console.log(JSON.stringify([starts, reads])))');'''
            for names,expected in [(api['NAMES'],[1,2]),(sorted(api['quiet']['JETSTREAM_TESTS']),[0,0])]:
                actual = subprocess.check_output(['node','-e',run_gate,init,urlsplit(url).path,json.dumps(names)])
                self.assertEqual(json.loads(actual),expected)
            self.assertIn(api['LABEL'],page.with_name('browserbench-result.js').read_text())

    def test_audio_authorization(self):
        raw = HERE.parent/'build/acceptance-24-holder/resume33/batch-end-33'
        volume,routes,streams = [(raw/('returned-'+name+'.txt')).read_text() for name in ('volume','routes','streams')]
        authorize = api['authorize']
        self.assertEqual(authorize(volume,routes,streams,routes,True)['route'],'SPEAKER')
        with self.assertRaises(ValueError):
            authorize(volume,routes,streams,routes,False)
        muted = (volume.replace(' - MUSIC: 11',' - MUSIC: 0').replace(' MUSIC: mute = 0',' MUSIC: mute = 1')
                 .replace('AudioStreamType: 1   streamMuteStatus: 0','AudioStreamType: 1   streamMuteStatus: 1'))
        muted = re.sub(r'(samplingAudioStreamTypeate: 1\s+volumeLevel: )11',r'\g<1>0',muted)
        zero = re.sub(r'(AudioStreamType: MUSIC\s+VolumeValue: )\d+',r'\g<1>0',routes)
        self.assertTrue(authorize(muted,zero,streams,zero,False)['muted'])
        loud = zero.replace('BLUETOOTH_A2DP	AudioStreamType: MUSIC	VolumeValue: 0','BLUETOOTH_A2DP	AudioStreamType: MUSIC	VolumeValue: 5')
        with self.assertRaisesRegex(ValueError,'BLUETOOTH_A2DP'):
            authorize(muted,loud,streams,loud,False)
        with self.assertRaises(ValueError):
            authorize(volume,routes,streams,routes.replace('Highest priority output device: SPEAKER','Highest priority output device: BLUETOOTH_A2DP'),True)

    def test_result_boundary(self):
        names = api['NAMES']
        tests = {name:{'metrics':{'Score':{'current':[4]}}} for name in names}
        result = dict(suite=api['LABEL'],runId='run',valid=True,userAgent='Ladybird/test',score=4,details={'JetStream2.0':{'tests':tests}})
        validate = api['verify_result']
        self.assertEqual(validate(result,'run','ladybird')['subsetGeometricMean'],4)
        tests['mandreel'] = tests.pop(names[0])
        with self.assertRaises(ValueError):
            validate(result,'run','ladybird')
        with self.assertRaises(ValueError):
            validate(dict(result,suite='JetStream2.2'),'run','ladybird')


if __name__ == '__main__':
    unittest.main()
