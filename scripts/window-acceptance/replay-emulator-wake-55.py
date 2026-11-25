"""回放修订双包的 API 26 模拟器亮屏锁原件。参数为包含 normal 与 gpu 的目录。"""
import argparse
import json
from pathlib import Path

from device import owned_lock


def read(path):
    return json.loads(path.read_bytes())


def replay(directory, sha, closing):
    assert read(directory/'install.json')['sha256'] == sha
    loader = read(directory/'loader.json')
    events = read(directory/'events.json')
    source = events[0]['documentId']
    trace = [event for event in events if event['documentId'] == source]
    assert all(event['run'] == loader['diagnosticRunId'] for event in events)
    assert [event['sequence'] for event in trace] == list(range(1, len(trace)+1))
    assert all(not event['cleaning'] for event in trace)
    def event(name):
        matches = [entry for entry in trace if entry['event'] == name]
        assert len(matches) == 1, (directory, name)
        return matches[0]
    acquired = event('old-acquired')
    released = event('old-release')
    request = event('return-request')
    returned = event('return-acquired')
    assert acquired['sequence'] < released['sequence'] < request['sequence'] < returned['sequence']
    assert not acquired['oldReleased'] and released['oldReleased'] and request['visibility'] == 'visible'
    assert any(entry['visibility']=='hidden' for entry in trace if acquired['sequence'] < entry['sequence'] < request['sequence'])
    assert returned['oldReleased'] and returned['newReleased'] is False and returned['sameObject'] is False
    end = 'close' if closing else 'navigation'
    if closing:
        held = [entry for entry in trace if entry['event']=='sample'][-1]
        texts = [region['text'].lower() for region in read(directory/'after-close.json')['regions']]
        assert not any('probe tab' in text for text in texts)
        assert any('about:welcome' in text or 'peer marker' in text for text in texts)
    else:
        held = event('navigate-held')
        assert any(entry['event']=='destination-loaded' and entry['source']==source and entry['documentId']!=source for entry in events)
    assert held['sequence'] > returned['sequence'] and held['newReleased'] is False
    states = {'before':False,'acquired':True,'away':False,'before-'+end:True,'after-'+end:False}
    window = read(directory/'before-state.json')['window']
    for stage, expected in states.items():
        state = read(directory/(stage+'-state.json'))
        assert state['window']==window and int(state['pid'])==loader['pid']
        assert owned_lock((directory/(stage+'-power.txt')).read_text(),str(window)) is expected
    print(directory, loader['pid'], window, source, '0 1 0 1 0')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    root = parser.parse_args().directory
    for edition in ('normal','gpu'):
        sha = read(root/edition/'identity.json')['sha256']
        for case in ('tabs','minimize'):
            replay(root/edition/('wake-'+case),sha,case=='tabs')
