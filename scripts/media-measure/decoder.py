import re
import subprocess


def read_decoder_log(prefix, dest):
    attempts = []
    for flags in (['-x'], ['-z', '5000']):
        command = ' '.join(['hilog', *flags, '-T', 'OHVideoDecode'])
        try:
            reply = subprocess.run([*prefix, command], capture_output=True, text=True, timeout=30)
            raw = reply.stdout + reply.stderr
            code = reply.returncode
        except (OSError, subprocess.SubprocessError) as error:
            raw, code = str(error), None
        name = 'hilog-' + flags[0][1:] + '.txt'
        (dest / name).write_text(raw)
        lines = [line for line in raw.splitlines() if line.strip()]
        records = [line for line in lines if re.match(r'^\s*\d\d-\d\d \d\d:\d\d:', line)]
        diagnostics = [line for line in lines if not re.match(r'^\s*\d\d-\d\d \d\d:\d\d:', line) and not line.startswith('---')]
        status = ('query-error' if code != 0 or diagnostics else 'empty' if not records else
                  'redacted' if all('<private>' in line.lower() for line in records) else 'records')
        attempts.append(dict(command=command, returncode=code, status=status, raw=name))
        if status in ('records', 'redacted'):
            return '\n'.join(records), attempts
    return '', attempts


def service_instances(text, owners, codec=None):
    instances = {}
    formats = {'h264': ('h264', 'avc'), 'hevc': ('hevc', 'h265'), 'av1': ('av1',)}
    for block in re.split(r'\n\s*\n|(?=^\s*(?:[-=]{3,}|(?:Codec )?Instance\s*#))', text, flags=re.M):
        def field(name, value):
            matches = re.findall(r'^\s*(?:' + name + r')\s*[:=]\s*(' + value + r')\s*$', block, re.M | re.I)
            return matches[0] if len(matches) == 1 else None
        pid = field(r'client[ _]?pid|caller[ _]?pid', r'\d+')
        instance = field(r'instance[ _]?id|codec[ _]?id', r'[\w.-]+')
        decoder = field(r'codec[ _]?name|decoder[ _]?name', r'[\w.-]+')
        count = field(r'output[ _]?(?:frames?|frame[ _]?count)|output[ _]?count', r'\d+')
        name = (decoder or '').lower()
        video = 'decod' in name and 'audio' not in name and any(tag in name for tag in formats.get(codec, ('h264', 'avc', 'hevc', 'h265', 'av1', 'video')))
        if pid and int(pid) in owners and instance and video and count:
            instances[(int(pid), instance, decoder)] = int(count)
    return instances


def output_instances(log, owners, start, end):
    opened = {}
    pattern = re.compile(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\s+(?:(\d+)\s+)?(\d+)\s+\d+\s+[DIWEF]\s+\S*OHVideoDecode:\s*event=(open|frame|eof|close) id=(\d+) decoder=([\w.-]+) decoded=(\d+) output=(\d+)\s*$')
    for line in log.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        stamp, uid, pid, event, instance, decoder, decoded, output = match.groups()
        key = int(pid), int(instance)
        if key[0] not in owners or not start <= stamp <= end:
            continue
        if uid and isinstance(owners, dict) and int(uid) != owners[key[0]]:
            continue
        if event == 'open':
            opened.pop(key, None)
            if int(decoded) == 0 and int(output) == 0:
                opened[key] = dict(pid=key[0], id=key[1], decoder=decoder, decoded=0, output=0)
            continue
        row = opened.get(key)
        if row and row['decoder'] == decoder and 0 <= int(output) <= int(decoded):
            row.update(decoded=max(row['decoded'], int(decoded)), output=max(row['output'], int(output)))
    return list(opened.values())
