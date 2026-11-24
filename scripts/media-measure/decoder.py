import re


def service_instances(text, owners):
    instances = {}
    for block in re.split(r'\n\s*\n|(?=^\s*(?:[-=]{3,}|(?:Codec )?Instance\s*#))', text, flags=re.M):
        def field(name, value):
            matches = re.findall(r'^\s*(?:' + name + r')\s*[:=]\s*(' + value + r')\s*$', block, re.M | re.I)
            return matches[0] if len(matches) == 1 else None
        pid = field(r'client[ _]?pid|caller[ _]?pid', r'\d+')
        instance = field(r'instance[ _]?id|codec[ _]?id', r'[\w.-]+')
        decoder = field(r'codec[ _]?name|decoder[ _]?name', r'[\w.-]+')
        count = field(r'output[ _]?(?:frames?|frame[ _]?count)|output[ _]?count', r'\d+')
        if pid and int(pid) in owners and instance and decoder and 'decod' in decoder.lower() and count:
            instances[(int(pid), instance, decoder)] = int(count)
    return instances


def output_instances(log, owners, start, end):
    opened = {}
    pattern = re.compile(r'^(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})\s+(\d+)\s+\d+\s+.*?OHVideoDecode:\s*event=(open|frame|eof|close) id=(\d+) decoder=([\w.-]+) decoded=(\d+) output=(\d+)')
    for line in log.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        stamp, pid, event, instance, decoder, decoded, output = match.groups()
        key = int(pid), int(instance)
        if key[0] not in owners or not start <= stamp <= end:
            continue
        if event == 'open':
            opened[key] = dict(pid=key[0], id=key[1], decoder=decoder, decoded=0, output=0)
        row = opened.get(key)
        if row and row['decoder'] == decoder and 0 <= int(output) <= int(decoded):
            row.update(decoded=max(row['decoded'], int(decoded)), output=max(row['output'], int(output)))
    return list(opened.values())
