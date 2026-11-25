import json
import os
import time
import uuid
from pathlib import Path


def write_record(path, data):
    temp = path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
    with temp.open('x') as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class VolumeSession:
    def __init__(self, root, device, read, press):
        self.path = Path(root) / 'volume-session.json'
        self.device = device
        self.read = read
        self.press = press
        self.restoring = False

    def store(self, status):
        self.record['status'] = status
        write_record(self.path, self.record)

    def current(self):
        value = self.read('volume-' + uuid.uuid4().hex)
        for key in ('route', 'deviceId'):
            if value[key] != self.record['original'][key]:
                raise RuntimeError('输出路由变化，暂停按键，保留恢复记录')
        if value.get('availableOutputs') != self.record['original'].get('availableOutputs'):
            raise RuntimeError('可用输出集合变化，暂停按键，保留恢复记录')
        return value

    def key(self, code, old):
        if self.current() != old:
            raise RuntimeError('发键前状态已改变')
        self.record['keys'].append(dict(code=code, before=old))
        self.store('key-pending')
        self.press(str(code))
        for delay in (.2, .4, .8):
            time.sleep(delay)
            value = self.current()
            if value != old:
                self.record['keys'][-1]['after'] = value
                self.store('key-verified')
                return value
        raise RuntimeError('媒体键没有可验证的状态变化')

    def begin(self, method='toggle'):
        if self.path.exists():
            raise RuntimeError('已有静音会话，请先按原目录恢复')
        original = self.read('original')
        self.record = dict(device=self.device, original=original, method=method, keys=[])
        self.store('original-saved')
        try:
            value = self.current()
            if value != original:
                raise RuntimeError('开始前音量已改变')
            if value['level'] and (method == 'levels' or not value['muted']):
                if method == 'levels':
                    for _ in range(original['level']):
                        previous = value
                        value = self.key(17, previous)
                        if value['level'] >= previous['level']:
                            raise RuntimeError('音量减键没有降低媒体音量')
                        if not value['level']:
                            break
                else:
                    value = self.key(22, value)
            if value['level'] and (method == 'levels' or not value['muted']):
                raise RuntimeError('媒体流仍有声')
            self.record['silentState'] = value
            self.store('silent')
            return original
        except BaseException:
            self.restore()
            raise

    def restore(self):
        self.restoring = True
        try:
            self._restore()
        finally:
            self.restoring = False

    def _restore(self):
        self.record = json.loads(self.path.read_text())
        if self.record['device'] != self.device:
            raise ValueError('恢复记录属于另一设备')
        original = self.record['original']
        value = self.current()
        if self.record['status'] == 'restored' and value != original:
            raise RuntimeError('已结束会话后的音量变化不能用旧记录覆盖')
        keys = self.record['keys']
        if not keys and value != original:
            raise RuntimeError('本会话未发过键，拒绝覆盖外部音量变化')
        if value != original and len(keys) == 1 and value == keys[0].get('after'):
            value = self.key({22: 22, 17: 16, 16: 17}[keys[0]['code']], value)
        seen = set()
        while value != original:
            identity = value['level'], value['muted']
            if identity == (original['level'], original['muted']):
                raise RuntimeError('媒体原值已恢复，其他按键关联流仍有差异，保留证据')
            if identity in seen or len(seen) >= 36:
                raise RuntimeError('恢复未收敛，保留会话以便重试')
            seen.add(identity)
            if self.record['method'] == 'levels' and value['level'] != original['level']:
                code = 16 if value['level'] < original['level'] else 17
            elif value['muted'] != original['muted'] and (value['muted'] or value['level'] == original['level']):
                code = 22
            else:
                code = 16 if value['level'] < original['level'] else 17
            value = self.key(code, value)
        if self.read('restored') != original:
            raise RuntimeError('恢复后再次回读不一致')
        self.store('restored')
