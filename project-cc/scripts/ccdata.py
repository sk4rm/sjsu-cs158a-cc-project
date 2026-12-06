"""
Shared loaders for the raw experiment data.

Two kinds of files come out of every trial:

* ``<name>.json``  - iperf3 log (``-J --logfile``) with 0.5 s throughput intervals
* ``<name>_ss.txt`` - sampler output: a Unix timestamp line, then the
  ``ss -tin`` output for the connections to the receiver, repeated every ~10 ms
  (every ~100 ms in E6, which runs up to 64 samplers at once)

Experiments that record CPU load also have one ``<experiment>_<setting>_cpu.csv``
per configuration, written by ``cpumon.py`` while all of its trials run. A
missing CPU log is not an error: its column is reported as ``n/a``.

E6's sampler files are stored xz-compressed (``<name>_ss.txt.xz``) to keep the
repository small; ``load_ss`` reads either form.

Every analysis script imports these helpers so all experiments parse the
data the same way.
"""

import csv
import json
import lzma
import math
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

import numpy as np

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
PLOTS_DIR = PROJECT_DIR / "plots"

# Intervals that start before this many seconds are slow start (handout:
# steady-state throughput skips them). RTT averages use the same window.
STEADY_START_S = 5.0

_TIMESTAMP_LINE = re.compile(r"^\d+\.\d+$")
# \b keeps these from matching inside "minrtt:" or "rcv_rtt:"
_RTT = re.compile(r"\brtt:([\d.]+)/")
_CWND = re.compile(r"\bcwnd:(\d+)")
_BYTES_ACKED = re.compile(r"\bbytes_acked:(\d+)")


@dataclass
class IperfRun:
    """One iperf3 client run."""

    start: float  # Unix time (s) when the test started
    interval_starts: list[float]  # s since start
    interval_ends: list[float]  # s since start
    mbps: list[float]  # throughput of each interval
    interval_retransmits: list[int]  # retransmitted segments in each interval
    retransmits: int  # whole run, including slow start
    congestion: str  # algorithm the sender actually used, e.g. "cubic"


@dataclass
class SsSample:
    """The data connection's state at one sampler timestamp."""

    t: float  # Unix time (s)
    rtt_ms: float  # smoothed RTT
    cwnd: int  # packets
    bytes_acked: int


def load_iperf(path: Path) -> IperfRun:
    """Read an iperf3 JSON log; raise if iperf3 recorded an error."""
    log = json.loads(Path(path).read_text())
    if "error" in log:
        raise ValueError(f"{path}: iperf3 error: {log['error']}")
    sums = [interval["sum"] for interval in log["intervals"]]
    return IperfRun(
        start=log["start"]["timestamp"]["timemillisecs"] / 1000,
        interval_starts=[s["start"] for s in sums],
        interval_ends=[s["end"] for s in sums],
        mbps=[s["bits_per_second"] / 1e6 for s in sums],
        interval_retransmits=[s.get("retransmits", 0) for s in sums],
        retransmits=log["end"]["sum_sent"]["retransmits"],
        congestion=log["end"].get("sender_tcp_congestion", "unknown"),
    )


def steady_throughput(run: IperfRun) -> float:
    """Mean throughput (Mbps) over the intervals that start after slow start."""
    return mean(x for x, s in zip(run.mbps, run.interval_starts) if s >= STEADY_START_S)


def steady_retransmits(run: IperfRun) -> int:
    """Retransmitted segments in the intervals that start after slow start."""
    return sum(
        r
        for r, s in zip(run.interval_retransmits, run.interval_starts)
        if s >= STEADY_START_S
    )


def _read_text(path: Path) -> str:
    """Read a text file, falling back to its xz-compressed copy (path + .xz)."""
    if path.exists():
        return path.read_text()
    return lzma.decompress(path.with_name(path.name + ".xz").read_bytes()).decode()


def load_ss(path: Path) -> list[SsSample]:
    """Read a sampler file, keeping one sample per timestamp.

    Each timestamp lists two sockets: iperf3's control connection and the
    data connection. The data connection is the one with the larger
    bytes_acked. Timestamps where neither socket reports an RTT (before the
    handshake, after the flow ends) are skipped.
    """
    samples = []
    t = None
    best = None  # best SsSample seen for the current timestamp

    for line in _read_text(Path(path)).splitlines():
        line = line.strip()
        if _TIMESTAMP_LINE.match(line):
            if best is not None:
                samples.append(best)
            t, best = float(line), None
            continue
        rtt, cwnd, acked = (p.search(line) for p in (_RTT, _CWND, _BYTES_ACKED))
        if t is None or not (rtt and cwnd and acked):
            continue  # header, address line, or socket without TCP info
        sample = SsSample(t, float(rtt[1]), int(cwnd[1]), int(acked[1]))
        if best is None or sample.bytes_acked > best.bytes_acked:
            best = sample

    if best is not None:
        samples.append(best)
    return samples


def steady_samples(samples: list[SsSample], run: IperfRun) -> list[SsSample]:
    """The samples taken while the flow is in steady state.

    Uses the same window as steady_throughput: from STEADY_START_S after the
    iperf3 test starts until the test ends.
    """
    t_from = run.start + STEADY_START_S
    t_to = run.start + run.interval_ends[-1]
    return [s for s in samples if t_from <= s.t <= t_to]


def steady_rtt(samples: list[SsSample], run: IperfRun) -> float:
    """Mean smoothed RTT (ms) in steady state."""
    return mean(s.rtt_ms for s in steady_samples(samples, run))


def steady_cwnd(samples: list[SsSample], run: IperfRun) -> float:
    """Mean congestion window (packets) in steady state."""
    return mean(s.cwnd for s in steady_samples(samples, run))


def jain(xs: list[float]) -> float:
    """Jain's fairness index: 1 = equal shares, 1/n = one flow takes all."""
    return sum(xs) ** 2 / (len(xs) * sum(x * x for x in xs))


def aligned_intervals(run0: IperfRun, run1: IperfRun):
    """Pair up two concurrent flows' 0.5 s intervals by wall-clock time.

    The flows start a few milliseconds apart, so interval k of one flow
    lines up with interval k + shift of the other. Returns the two matched
    throughput arrays and the end times (s since the later flow started).
    """
    step = run0.interval_ends[0] - run0.interval_starts[0]
    shift = round((run1.start - run0.start) / step)
    x0, x1, ends = run0.mbps, run1.mbps, run0.interval_ends
    if shift > 0:  # snd1 started later: drop snd0's first intervals
        x0, ends = x0[shift:], [e - shift * step for e in ends[shift:]]
    elif shift < 0:  # snd0 started later: drop snd1's first intervals
        x1 = x1[-shift:]
    n = min(len(x0), len(x1))
    return np.array(x0[:n]), np.array(x1[:n]), np.array(ends[:n])


def sliding_jain(x0, x1, ends, window: int = 10):
    """Jain's index of two flows' mean throughput over each sliding window.

    window counts 0.5 s intervals, so the default of 10 is the handout's 5 s.
    Returns the window end times and the index for each window.
    """
    times, values = [], []
    for end in range(window, len(x0) + 1):
        span = slice(end - window, end)
        times.append(ends[end - 1])
        values.append(jain([x0[span].mean(), x1[span].mean()]))
    return np.array(times), np.array(values)


@dataclass
class AlignedRuns:
    """N concurrent flows' 0.5 s intervals, matched by wall-clock time."""

    mbps: np.ndarray  # shape (flows, intervals)
    retransmits: np.ndarray  # shape (flows, intervals)
    ends: np.ndarray  # interval end times, s since the last flow started


def aligned_intervals_n(runs: list[IperfRun]) -> AlignedRuns:
    """Line up N concurrent flows' intervals (the N-flow aligned_intervals).

    Every flow drops the intervals it ran before the last flow started, and
    all are cut to the shortest, so column k covers the same 0.5 s for every
    flow and every column has all N flows running.
    """
    step = runs[0].interval_ends[0] - runs[0].interval_starts[0]
    latest = max(r.start for r in runs)
    shifts = [round((latest - r.start) / step) for r in runs]
    k = min(len(r.mbps) - s for r, s in zip(runs, shifts))
    if k <= 0:
        raise ValueError("flows never ran at the same time")
    mbps = np.array([r.mbps[s : s + k] for r, s in zip(runs, shifts)])
    retx = np.array([r.interval_retransmits[s : s + k] for r, s in zip(runs, shifts)])
    ends = step * np.arange(1, k + 1)
    return AlignedRuns(mbps=mbps, retransmits=retx, ends=ends)


def resample_cwnd(samples: list[SsSample], grid: np.ndarray) -> np.ndarray:
    """One flow's cwnd at each grid time (Unix s), holding the last sample.

    The sampler's period jitters, so a fixed-width bin can hold zero or two
    samples; holding the last value gives exactly one per grid point. Grid
    points before the first sample are NaN.
    """
    t = np.array([s.t for s in samples])
    cwnd = np.array([s.cwnd for s in samples], dtype=float)
    idx = np.searchsorted(t, grid, side="right") - 1
    out = np.full(len(grid), np.nan)
    ok = idx >= 0
    out[ok] = cwnd[idx[ok]]
    return out


def summed_cwnd(sample_lists: list[list[SsSample]], t_from: float, t_to: float,
                bin_s: float = 0.1):
    """Resample every flow's cwnd onto one grid and sum them.

    Returns (grid in s since t_from, per-flow matrix of shape (flows, bins),
    summed cwnd). The sum is what the bottleneck queue sees; its spread is
    the sigma_W of the BDP/sqrt(N) model.
    """
    grid = np.arange(t_from, t_to, bin_s)
    per_flow = np.array([resample_cwnd(s, grid) for s in sample_lists])
    return grid - t_from, per_flow, per_flow.sum(axis=0)


def acked_goodput(samples: list[SsSample], t_from: float, t_to: float) -> float:
    """Delivered throughput (Mbps) between t_from and t_to, from bytes_acked.

    Unlike iperf3's sender intervals, which count bytes written into the
    socket, this counts bytes the receiver acknowledged, at the sampler's
    real timestamps. With many flows, send buffers can grow by megabytes
    during the window and push iperf3's sum above the link rate. The samples
    stop at the first drop in bytes_acked, where the data socket closed and
    only iperf3's control socket was left.
    """
    window = [s for s in samples if t_from <= s.t <= t_to]
    for k in range(1, len(window)):
        if window[k].bytes_acked < window[k - 1].bytes_acked:
            window = window[:k]
            break
    if len(window) < 2:
        return math.nan
    first, last = window[0], window[-1]
    return (last.bytes_acked - first.bytes_acked) * 8 / (last.t - first.t) / 1e6


def mean_std(values, digits: int = 2) -> str:
    """Format trials as "mean ± sample standard deviation" ("n/a" if not recorded)."""
    values = np.asarray(values, dtype=float)
    if np.isnan(values).all():
        return "n/a"
    return f"{values.mean():.{digits}f} ± {values.std(ddof=1):.{digits}f}"


@dataclass
class CpuLog:
    """Per-core CPU utilisation sampled by cpumon.py."""

    t: np.ndarray  # Unix time (s) at the end of each sample period
    busy: np.ndarray  # shape (samples, cores): % of each period the core was busy


def load_cpu(path: Path) -> CpuLog:
    """Read a cpumon.py CSV (columns: time, cpu0, cpu1, ...)."""
    with open(path, newline="") as f:
        rows = list(csv.reader(f))
    data = np.array(rows[1:], dtype=float).reshape(-1, len(rows[0]))
    return CpuLog(t=data[:, 0], busy=data[:, 1:])


def load_cpu_if_present(path: Path) -> CpuLog | None:
    """load_cpu, or None when the log was not recorded or not committed."""
    return load_cpu(path) if path.exists() else None


def peak_core_cpu(cpu: CpuLog | None, run: IperfRun) -> float:
    """Highest utilisation (%) any single core reached while run was active.

    The handout's check is per core: one core near 100% means the emulator,
    not TCP, limited the result, even if the machine as a whole looks idle.
    Returns NaN when there is no CPU log.
    """
    if cpu is None:
        return math.nan
    during = (cpu.t >= run.start) & (cpu.t <= run.start + run.interval_ends[-1])
    if not during.any():
        raise ValueError("no CPU samples during the run; was cpumon.py running?")
    return float(cpu.busy[during].max())
