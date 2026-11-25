"""合成窗口、截图与输入回执；只运行主机 OCR。"""
from pathlib import Path
import tempfile
import unittest
from PIL import Image, ImageDraw, ImageFont

import find


class Replay(unittest.TestCase):
    def test_mark_waits_for_visible_controls(self):
        rect = (0,0,600,800)
        def frame(*labels):
            return dict(regions=[dict(text=s,bounds=[10,20,160,45]) for s in labels])
        overlay = frame('Ladybird quit unexpectedly','Restore the 2 tabs you had open?', 'Not now')
        self.assertEqual(find.restore_prompt(overlay,rect),[10,20,160,45])
        with self.assertRaises(ValueError): find.mark_ready(overlay,rect,'narrow')
        with self.assertRaises(ValueError): find.restore_prompt(frame('Ladybird quit unexpectedly','Not now'),rect)
        find.mark_ready(frame('Q Find in page','Aa'),rect,'narrow')
        find.mark_ready(frame('2 of 3','Aa'),rect,'wide')
        with self.assertRaises(ValueError): find.mark_ready(frame('2 of 3'),rect,'wide')

    def test_two_sides_and_actual_click(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            actions = []
            def window(label,width):
                (root/(label+'.windows')).write_text(f'Focus window: 42\nladybird a 123 42 1 0 0 0 0 0 [ 0 0 {width} 700 ]\n')
            def action(label,width,*args):
                window(label+'-before',width); actions.append(dict(label=label,args=list(args),reply=''))
            def shot(label,width,lines):
                window(label,width); window(label+'-after',width)
                image = Image.new('RGB',(800,720),'white'); draw = ImageDraw.Draw(image)
                font = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',23)
                for x,y,text in lines:
                    draw.text((x,y),text,fill='black',font=font)
                image.save(root/(label+'.jpeg'),quality=95)
            self.assertEqual(Path(find.__file__).with_name('page.html').read_text().count(find.QUERY),3)
            find.write(root/'identity.json',dict(target=find.TARGET,pid='123',window=42,query=find.QUERY))
            (root/'display.txt').write_text('DensityInCurResolution: 1.0')
            window('initial',700); window('restore-to',700)
            for side,width in [('narrow',592),('wide',608)]:
                geometry = [(20,330,f'VIEW56 {width} x 1.0000')]
                y = 85 if side=='narrow' else 10
                boxes = dict(field=[10,10,220,60],previous=[350,y,400,y+42],next=[410,y,460,y+42],close=[510,y,560,y+42])
                find.write(root/(side+'-boxes.json'),boxes)
                if side=='narrow':
                    shot('narrow-arrive',width,geometry+[(20,160,'Probe here'),(20,250,'WAIT56')]); data=find.json.loads(find.subprocess.check_output([find.OCR,root/'narrow-arrive.jpeg']))
                    probe = next(r for r in data['regions'] if r['text'].lower()=='probe here');action('probe',width,'uitest','uiInput','click',*find.center(probe['bounds']))
                    shot('probe-hit',width,[(20,250,'Hit 24,26 Box 10,10,100,50')]); shot('carry',width,[(20,40,'1 of 3')])
                else:
                    action('wide-resize-0',592,'uinput','-M','-g',590,698,606,698,700)
                    shot('wide-arrive',width,geometry+[(20,70,'1 of 3')])
                shot(side+'-mark',width,[(20,15,'Find in page' if side=='narrow' else find.QUERY)])
                for stage in ('field','next','previous','close'):
                    action(side+'-'+stage,width,'uitest','uiInput','click',*find.center(boxes[stage]))
                for stage,num in [('typed',1),('next',2),('previous',1)]:
                    shot(side+'-'+stage,width,[(20,15,find.QUERY),(240,15,f'{num} of 3')])
                shot(side+'-close',width,geometry)
                if side=='narrow': action('carry-3',width,'uinput','-K','-d',2003,'-u',2003)
            find.write(root/'actions.json',actions)
            result = find.replay(root)
            self.assertEqual(result['narrow']['matches'],[1,2,1]);self.assertEqual(result['wide']['contentVp'],608)
            actions[0]['args'][-1]+=40;find.write(root/'actions.json',actions)
            with self.assertRaisesRegex(ValueError,'点击记录'):
                find.replay(root)

    def test_threshold_and_overlap(self):
        rect = (0,0,800,800)
        data = dict(regions=[dict(bounds=[0,0,250,40],text='VIEW56 600 x 2.0000')])
        with self.assertRaises(ValueError): find.view(data,rect,2,'narrow')
        with self.assertRaises(ValueError): find.view(data,rect,2,'wide')
        self.assertEqual(find.view(data,rect,2,'wide',legacy=True),600)
        boxes = dict(field=[10,10,400,60],previous=[300,10,350,60],next=[360,10,410,60],close=[500,10,550,60])
        for side in ('narrow','wide'):
            with self.assertRaises(ValueError): find.controls(boxes,rect,side)


if __name__=='__main__': unittest.main()
