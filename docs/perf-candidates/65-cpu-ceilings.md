# #66 页面窗内 Qt 绘制路径的 CPU 占比上限

普通包滚动时，窗口矩形填底在两次独立栈采样中的整窗上限为 **全系统非 idle CPU 的 2.62%–3.30%，已识别项目进程 CPU 的 4.64%–5.15%**。候选只涉及该调用的一部分。GPU 默认包滚动没有调用栈，能给窗口填底的最宽叶级上限是 **7.16% / 11.22%**；其中有多少属于窗口填底仍未知。

## 分母与适用范围

每一格独立计算：路径样本数 ÷ 同页窗 Browser QtMainThread **全部**样本数（含内核和未解析叶）× 同线程调度 CPU 时间 ÷ 同窗 CPU 分母。目标是“若该路径的这类叶工作全部消失，可触及多少已观测 CPU”。这是一种采样估算上限；有限样本有抽样误差。对未采中的工作、整条上层函数的 inclusive CPU、帧时、FPS 或真实收益均不作推断。各批逐窗列示，不合并分子分母。

- **系统分母**按四个 vCPU 分别截取相邻 sched_switch 之间的运行区间，求非 idle（运行 TID 非 0）时间总和。区间左闭右开，跨窗边缘裁剪；每核覆盖整窗并校验前一条 next_pid 与后一条 prev_pid 连贯。这一分母包括系统服务及采集器；不含 idle，也不使用墙钟时长乘核数充当忙时。
- **项目分母**在同一组区间内按切出线程的 TGID 命中该轮 roles.json 的 PID 汇总，含 Browser、Compositor、WebContent、RequestServer、ImageDecoder 的已登记进程和其所有线程。即使某 PID 的 perf 附着失败，其调度时间仍可计入。未登记 TGID 和系统侧代做的工作只计入系统分母。分子线程同时满足 Browser TGID 和 QtMainThread 线程名。
- **窗口与身份**使用各自 sample-window.json 的单调时钟起止，周期截图关闭。FP 和 DWARF 分别是 3.003 和 3.002 秒的可信滚动窗。普通包 SHA-256 为 a5a8538805fc1941d7efa9f65d7dc3454bfaf09fc1323281e4793e7aff1ce8dc，GPU 为 aaa8fc85cbc8be580e9edd1349f1c2948187dbe42b69ac7c0566b8a5c51a5b81。默认两批各自保留四个页面。所有纳入计算的线程样本 period 相同，样本占比与 period 加权占比一致。[时间窗与调用栈证据](../release58-qt-stacks-65.md)；[默认态附着与符号覆盖](../release58-hiperf-64.md)。

## 普通包滚动的五条路径

FP 的 Qt / 系统 / 项目调度 CPU 为 992.287 / 3038.263 / 1944.939 CPU-ms；DWARF 为 991.355 / 3508.555 / 1982.807 CPU-ms。下表百分数顺序统一为 **系统 / 项目**。以 DWARF 窗口矩形填底为例，9/97 × 991.355/3508.555 = 2.62%。

| 操作（归属叶） | FP 样本/线程 | FP 上限 % | DWARF 样本/线程 | DWARF 上限 % |
|---|---:|---:|---:|---:|
| 原生窗口表面提交复制（memcpy） | 21/99 | 6.93 / 10.82 | 10/97 | 2.91 / 5.15 |
| 网页视图绘图复制（memcpy） | 11/99 | 3.63 / 5.67 | 15/97 | 4.37 / 7.73 |
| 窗口矩形填底（qt_memfill32） | 10/99 | 3.30 / 5.15 | 9/97 | 2.62 / 4.64 |
| backing store 绘制前清理（qt_memfill32） | 10/99 | 3.30 / 5.15 | 11/97 | 3.20 / 5.67 |
| 窗口圆角光栅化（qt_memfill32） | 3/99 | 0.99 / 1.55 | 8/97 | 2.33 / 4.12 |

## 双包两批默认态：无调用者的保守上界

两批各有八个包/页面组合。下表为取得该线程样本的全部八窗。复制列可分别约束表面提交或视图复制；填充列可分别约束窗口底色、backing store 清理或圆角。每条路径的下限均可为零；同一叶的上限由所有可能调用方共享，不能为每个调用方各算一份后相加。普通包默认态也沿用此规则。GPU 的分母只度量 CPU 调度，未覆盖 GPU 执行时间。

| 批次 | 包 / 页面 | CPU-ms（Qt / 系统 / 项目） | memcpy 样本/线程 | 上限 % 系统 / 项目 | qt_memfill32 样本/线程 | 上限 % 系统 / 项目 |
|---|---|---:|---:|---:|---:|---:|
| 051814 | 普通 / scroll | 946.397 / 2735.078 / 1788.402 | 36/93 | 13.39 / 20.49 | 23/93 | 8.56 / 13.09 |
| 051814 | 普通 / React-Stockcharts-SVG | 431.411 / 5380.983 / 4831.817 | 7/39 | 1.44 / 1.60 | 6/39 | 1.23 / 1.37 |
| 051814 | GPU / React-Stockcharts-SVG | 401.754 / 4869.059 / 4365.560 | 4/36 | 0.92 / 1.02 | 8/36 | 1.83 / 2.05 |
| 051814 | GPU / TodoMVC-jQuery | 471.733 / 4740.821 / 4002.026 | 6/44 | 1.36 / 1.61 | 7/44 | 1.58 / 1.87 |
| 052114 | 普通 / NewsSite-Next | 499.484 / 4544.449 / 3896.946 | 14/46 | 3.35 / 3.90 | 6/46 | 1.43 / 1.67 |
| 052114 | 普通 / TodoMVC-jQuery | 648.804 / 6258.568 / 5418.136 | 9/61 | 1.53 / 1.77 | 13/61 | 2.21 / 2.55 |
| 052114 | GPU / NewsSite-Next | 564.416 / 4491.348 / 3870.752 | 9/52 | 2.17 / 2.52 | 8/52 | 1.93 / 2.24 |
| 052114 | GPU / scroll | 927.165 / 2765.771 / 1764.542 | 30/89 | 11.30 / 17.71 | 19/89 | 7.16 / 11.22 |

其余八窗有调度记录，却缺少可用的 Qt 叶样本分母。051814 是普通 NewsSite-Next、TodoMVC-jQuery 与 GPU NewsSite-Next、scroll；052114 是普通 React-Stockcharts-SVG、scroll 与 GPU React-Stockcharts-SVG、TodoMVC-jQuery。这些格的路径占比留缺，复算输出保留各自的三项 CPU 时间。尤其两包的默认滚动叶上限分别来自不同批次，不能解释为配对的包间收益。

## 主机离线复算

在含归档的仓库根执行下列命令。只需 Python 标准库。

~~~sh
python3 - <<'PY'
import csv, gzip, json, re, subprocess, sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

def read(path):
    return json.loads(path.read_bytes())

base = Path('docs/evidence')
with gzip.open(base/'hiperf-64/samples.tsv.gz', 'rt') as stream:
    samples = list(csv.DictReader(stream, delimiter='\t'))
folders = [Path('build/emulator-stack-65/run-053222/normal/fp'),
           Path('build/emulator-dwarf-65/run-053937/normal/dwarf')]
for batch in ('051814', '052114'):
    folders.extend(sorted(path.parent for path in Path('build/emulator-default-64', 'run-'+batch).glob('*/*/sample-window.json')))
switch = re.compile(rb'-(\d+)\s+\(\s*([\d-]+)\)\s+\[(\d+)\]\s+\S+\s+(\d+\.\d+): sched_switch: prev_comm=(.*?) prev_pid=(\d+) .*? next_pid=(\d+) ')
for folder in folders:
    batch, variant, suite = folder.parts[-3:]
    window = read(folder/'sample-window.json')
    roles = {int(key): value for key, value in read(folder/'roles.json').items()}
    browser, = [pid for pid, role in roles.items() if role == 'Browser']
    assert window['traceCoversWindow'] and window['periodicSnapshotsEnabled'] is False
    begin, end = (window[key] for key in ('windowBeginNs', 'windowEndNs'))
    previous, coverage, cpu, qt_ids = {}, Counter(), Counter(), set()
    with (folder/'samples.trace').open('rb') as stream:
        for line in stream:
            if b': sched_switch:' not in line:
                continue
            match = switch.search(line)
            assert match, line
            task, group, core, timestamp, name, prev, nxt = match.groups()
            stamp = int(Decimal(timestamp.decode()) * 10**9)
            span = 0
            if core in previous:
                start, running = previous[core]
                span = max(0, min(end, stamp) - max(begin, start))
                if span:
                    assert running == prev and task == prev
            previous[core] = stamp, nxt
            if not span:
                continue
            coverage[core] += span
            if prev == b'0':
                continue
            cpu['system'] += span
            assert group.isdigit(), (folder, group)
            if int(group) in roles:
                cpu['project'] += span
            if int(group) == browser and name == b'QtMainThread':
                qt_ids.add(int(prev))
                cpu['qt'] += span
    assert len(coverage) == 4 and set(coverage.values()) == {end-begin} and len(qt_ids) == 1
    qt, = qt_ids
    counts = Counter()
    if suite in ('fp', 'dwarf'):
        output = subprocess.check_output([sys.executable, base/'qt-stacks-65/replay.py', '--mode', suite], text=True).splitlines()
        total = int(output[0].split()[-1])
        for line in output[1:]:
            leaf, caller, operation, depth, count, weight = line.split('\t')
            label = '圆角' if caller in ('gray_convert_glyph','blend_color_argb') else operation
            counts[label] += int(count)
            assert int(weight) == int(count)*10101010
    else:
        selected = [row for row in samples if (row['run'],row['variant'],row['suite']) == (batch,variant,suite)
                    and int(row['pid']) == browser and int(row['tid']) == qt and begin <= int(row['stamp']) < end]
        total = len(selected)
        for row in selected:
            assert row['thread'] == 'QtMainThread' and int(row['period']) == 10101010
        for leaf in ('memcpy','qt_memfill32'):
            counts[leaf] = sum(row['function'].split('(')[0] == leaf for row in selected)
    print(batch, variant, suite, 'PID/TID', browser, qt, 'ms Qt/sys/proj', *(round(cpu[key]/1e6,3) for key in ('qt','system','project')), 'N', total)
    for path, count in counts.items():
        if total:
            print(' ', path, count, *(round(100*count/total*cpu['qt']/cpu[key],3) for key in ('system','project')))
PY
~~~
