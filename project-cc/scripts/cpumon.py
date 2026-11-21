"""
Per-core CPU monitor, so CPU load doesn't have to be watched in `top`.

The handout says to check that no single core gets near 100% while trials run,
because then the emulator (not TCP) limits the result. This script reads
/proc/stat every --interval seconds and appends one CSV row per sample:

    time,cpu0,cpu1,...
    1763525401.502,12.0,3.9,...

`time` is the Unix time at the end of the sample period and each cpuN column
is the % of that period the core was busy (not idle or waiting on I/O). The
analysis scripts match these timestamps against each iperf3 run and report
the busiest core (ccdata.peak_core_cpu).

/proc/stat is not per network namespace, so starting this from the Mininet
prompt with `sh` measures the whole VM. It runs until --duration elapses or it
receives SIGTERM/SIGINT (e.g. `sh pkill -f cpumon.py`), and flushes every row,
so a killed run still leaves a complete file.

Usage:
    python3 cpumon.py --out data/e4/e4_b1_cpu.csv [--interval 0.5] [--duration 600]

Only the Python standard library is needed, so it runs as root without a venv.
"""

import argparse
import signal
import sys
import time
from pathlib import Path


def read_core_times() -> list[tuple[int, int]]:
    """(busy, total) jiffies for each core, from the cpuN lines of /proc/stat.

    The fields are user nice system idle iowait irq softirq steal ...; idle and
    iowait count as not busy. guest/guest_nice are already included in user/nice,
    so only the first 8 fields are summed.
    """
    cores = []
    with open("/proc/stat") as f:
        for line in f:
            name, *fields = line.split()
            if not (name.startswith("cpu") and name[3:].isdigit()):
                continue  # skip the aggregate "cpu" line and non-CPU lines
            jiffies = [int(v) for v in fields[:8]]
            idle = jiffies[3] + jiffies[4]
            total = sum(jiffies)
            cores.append((total - idle, total))
    return cores


def busy_percent(before, after) -> list[float]:
    """% of the period each core was busy, from two read_core_times() snapshots."""
    out = []
    for (busy0, total0), (busy1, total1) in zip(before, after):
        elapsed = total1 - total0
        out.append(100.0 * (busy1 - busy0) / elapsed if elapsed else 0.0)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    p.add_argument("--out", required=True, type=Path, help="CSV file to write")
    p.add_argument(
        "--interval", type=float, default=0.5, help="seconds per sample (default 0.5)"
    )
    p.add_argument(
        "--duration",
        type=float,
        default=None,
        help="stop after this many seconds (default: run until killed)",
    )
    a = p.parse_args()

    # Turn SIGTERM (pkill, timeout) into a normal exit so the file is closed cleanly.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    a.out.parent.mkdir(parents=True, exist_ok=True)
    deadline = None if a.duration is None else time.monotonic() + a.duration
    prev = read_core_times()

    with open(a.out, "w") as f:
        f.write("time," + ",".join(f"cpu{i}" for i in range(len(prev))) + "\n")
        f.flush()
        try:
            while deadline is None or time.monotonic() < deadline:
                time.sleep(a.interval)
                now = read_core_times()
                row = busy_percent(prev, now)
                prev = now
                f.write(
                    f"{time.time():.3f}," + ",".join(f"{v:.1f}" for v in row) + "\n"
                )
                f.flush()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
