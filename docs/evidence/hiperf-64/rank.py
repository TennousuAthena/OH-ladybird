import csv
import gzip
import sys
from collections import defaultdict


def family(row):
    name, dso = row['function'], row['dso']
    if row['status'] == 'unresolved':
        return '未解析 ' + dso
    if name == '.plt':
        return 'PLT（被调函数未知）'
    if dso == 'libskia.so':
        return 'Skia NEON' if name.startswith('neon::') else 'Skia 其他函数'
    if name.startswith('LibJS asm interpreter / '):
        return 'LibJS 汇编分派'
    if name.startswith(('JS::', 'libjs_', '<libjs_', 'js_', 'asm_slow_path')):
        return 'LibJS 其他函数'
    if name.startswith(('libweb_', '<libweb_', 'Web::', 'non-virtual thunk to Web::')):
        return 'LibWeb DOM/CSS 等'
    if dso.startswith('libQt6'):
        return dso.split('.')[0]
    return name if dso.startswith('ld-musl') else dso


def rank(rows, label):
    groups = defaultdict(lambda: [0, 0])
    for row in rows:
        value = groups[label(row)]
        value[0] += 1
        value[1] += int(row['period'])
    return sorted(groups.items(), key=lambda item: (-item[1][1], -item[1][0], item[0]))


if __name__ == '__main__':
    with gzip.open(sys.argv[1], 'rt') as stream:
        rows = list(csv.DictReader(stream, delimiter=chr(9)))
    writer = csv.writer(sys.stdout, delimiter=chr(9), lineterminator=chr(10))
    writer.writerow(['run','variant','suite','scope','group','rank','label','samples','period_ns','sample_pct','weight_pct'])
    for run,variant,suite in sorted({(r['run'],r['variant'],r['suite']) for r in rows}):
        all_rows = [r for r in rows if (r['run'],r['variant'],r['suite'])==(run,variant,suite)]
        window = [r for r in all_rows if r['window']=='1']
        qt = [r for r in window if r['role']=='Browser' and r['thread']=='QtMainThread']
        for scope, selected in [('record',all_rows),('page',window),('QtMainThread',qt)]:
            total = sum(int(r['period']) for r in selected)
            for group, label in [('family',family),('function',lambda r:r['function']),('role',lambda r:r['role']),('status',lambda r:r['status'])]:
                for index,(name,(count,weight)) in enumerate(rank(selected,label),1):
                    writer.writerow([run,variant,suite,scope,group,index,name,count,weight,round(100*count/len(selected),3),round(100*weight/total,3)])
