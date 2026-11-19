"""
Shared loaders for the raw experiment data.

Two kinds of files come out of every trial:

* ``<name>.json``  - iperf3 log (``-J --logfile``) with 0.5 s throughput intervals
* ``<name>_ss.txt`` - sampler output: a Unix timestamp line, then the
  ``ss -tin`` output for the connections to the receiver, repeated every ~10 ms

Every analysis script imports these helpers so all experiments parse the
data the same way.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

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

    for line in Path(path).read_text().splitlines():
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
