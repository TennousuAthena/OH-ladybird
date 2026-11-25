"""Replay the two archived batches without running any device command."""

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path


writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
writer.writerow("batch edition workload pid role ps_name uid window_begin_ns window_end_ns record_samples window_samples window_switch_out first_switch_ns last_switch_ns perf".split())
switch = re.compile(rb"-(\d+)\s+\(\s*(\d+)\)\s+\[\d+\]\s+\S+\s+(\d+)\.(\d+): sched_switch: .*?prev_pid=(\d+) ")
for batch in ("051814", "052114"):
    for attached in sorted((Path(sys.argv[1]) / f"run-{batch}").glob("*/*/attached.json")):
        directory = attached.parent
        roles = json.loads(attached.read_bytes())
        window = json.loads((directory / "sample-window.json").read_bytes())
        begin, end = window["windowBeginNs"], window["windowEndNs"]
        ps = {fields[0]: fields for line in (directory / "ps.txt").read_text().splitlines() if len(fields := line.split()) >= 4}
        times = {pid: [] for pid in roles}
        with (directory / "samples.trace").open("rb") as trace:
            for line in trace:
                if b"sched_switch:" not in line or not (match := switch.search(line)):
                    continue
                tid, group, seconds, fraction, prev = match.groups()
                stamp = int(seconds) * 10**9 + int(fraction.ljust(9, b"0"))
                if group.decode() in roles and tid == prev and begin <= stamp < end:
                    times[group.decode()].append(stamp)
        with (directory / "window-samples.tsv").open() as samples:
            counts = Counter(row["pid"] for row in csv.DictReader(samples, delimiter="\t"))
        for pid, role in roles.items():
            log = (directory / f"hiperf-{pid}.txt").read_text()
            failed = "Operation not permitted" in log and "create mmap fail" in log
            records = re.search(r"Sample records: (\d+)", log)
            assert failed != bool(records) and failed != (directory / f"samples-{pid}.perf").exists()
            name = ps[pid][3] if pid in ps else "absent"
            uid = ps[pid][2] if pid in ps else "-"
            entries = times[pid]
            writer.writerow((batch, directory.parent.name, directory.name, pid, role, name, uid, begin, end,
                             records[1] if records else "-", counts[pid] if records else "-", len(entries),
                             min(entries, default="-"), max(entries, default="-"), "mmap-EPERM" if failed else "ok"))
