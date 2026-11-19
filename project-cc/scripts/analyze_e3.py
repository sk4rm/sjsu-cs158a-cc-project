# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E3 analysis: two flows, same algorithm, different RTTs.

snd0 has RTT_min = 20 ms (--delay 10ms) and snd1 has RTT_min = 80 ms
(--delay1 40ms). For each algorithm this script reports, as mean +- std over
the trials:

* steady-state throughput x_0, x_1 and measured RTT_0, RTT_1
* steady-state cwnd and retransmissions of each flow
* the throughput ratio x_0 / x_1 next to the RTT ratio and its square
* Jain's fairness index over the whole run, and over a sliding 5 s window

Usage (from the repo root):
    python3 project-cc/scripts/analyze_e3.py

Writes plots/e3_throughput.png and plots/e3_jain.png and prints a
Markdown table for the README.
"""

from dataclasses import dataclass

import matplotlib

matplotlib.use("Agg")  # write files only; no display needed
import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    PLOTS_DIR,
    IperfRun,
    jain,
    load_iperf,
    load_ss,
    steady_cwnd,
    steady_retransmits,
    steady_rtt,
    steady_throughput,
)

E3_DIR = DATA_DIR / "e3"
SETTING = "d40"  # --delay1 40ms
ALGORITHMS = ["reno", "cubic"]
TRIALS = range(1, 6)
WINDOW = 10  # 0.5 s intervals per Jain window = 5 s

# Fixed color per algorithm (validated categorical slots 1 and 2), plus a
# hatch so the two never differ by color alone.
STYLE = {
    "reno": dict(color="#2a78d6", hatch="", label="Reno"),
    "cubic": dict(color="#eb6834", hatch="//", label="CUBIC"),
}
INK, MUTED, GRID = "#2b2b29", "#6b6a63", "#e4e3dd"


@dataclass
class Trial:
    """Per-trial results for one algorithm."""

    x: tuple[float, float]  # steady-state throughput (Mbps), snd0 and snd1
    rtt: tuple[float, float]  # mean steady-state RTT (ms), snd0 and snd1
    cwnd: tuple[float, float]  # mean steady-state cwnd (packets)
    retx: tuple[int, int]  # retransmissions after slow start
    jain_t: np.ndarray  # window end times (s since the flows started)
    jain: np.ndarray  # Jain's index over each window


def file_stem(algo: str, trial: int, sender: str) -> str:
    return f"e3_{SETTING}_{algo}_t{trial}_{sender}"


def aligned_intervals(run0: IperfRun, run1: IperfRun):
    """Pair up the two flows' 0.5 s intervals by wall-clock time.

    The flows start a few milliseconds apart, so interval k of one flow
    lines up with interval k + shift of the other. Returns the two matched
    throughput lists and the end times (s since the later flow started).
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


def sliding_jain(x0, x1, ends):
    """Jain's index of the two flows' mean throughput over each 5 s window."""
    times, values = [], []
    for end in range(WINDOW, len(x0) + 1):
        window = slice(end - WINDOW, end)
        times.append(ends[end - 1])
        values.append(jain([x0[window].mean(), x1[window].mean()]))
    return np.array(times), np.array(values)


def load_trial(algo: str, trial: int) -> Trial:
    runs, rtts, cwnds = [], [], []
    for sender in ("snd0", "snd1"):
        stem = file_stem(algo, trial, sender)
        run = load_iperf(E3_DIR / f"{stem}.json")
        samples = load_ss(E3_DIR / f"{stem}_ss.txt")
        runs.append(run)
        rtts.append(steady_rtt(samples, run))
        cwnds.append(steady_cwnd(samples, run))
    jain_t, jain_v = sliding_jain(*aligned_intervals(*runs))
    return Trial(
        x=(steady_throughput(runs[0]), steady_throughput(runs[1])),
        rtt=(rtts[0], rtts[1]),
        cwnd=(cwnds[0], cwnds[1]),
        retx=(steady_retransmits(runs[0]), steady_retransmits(runs[1])),
        jain_t=jain_t,
        jain=jain_v,
    )


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    x0 = np.array([t.x[0] for t in trials])
    x1 = np.array([t.x[1] for t in trials])
    rtt0 = np.array([t.rtt[0] for t in trials])
    rtt1 = np.array([t.rtt[1] for t in trials])
    return {
        "x0": x0,
        "x1": x1,
        "rtt0": rtt0,
        "rtt1": rtt1,
        "cwnd0": np.array([t.cwnd[0] for t in trials]),
        "cwnd1": np.array([t.cwnd[1] for t in trials]),
        "retx0": np.array([t.retx[0] for t in trials], dtype=float),
        "retx1": np.array([t.retx[1] for t in trials], dtype=float),
        "x_ratio": x0 / x1,
        "rtt_ratio": rtt1 / rtt0,
        "rtt_ratio_sq": (rtt1 / rtt0) ** 2,
        "jain": np.array([jain([a, b]) for a, b in zip(x0, x1)]),
    }


def fmt(values: np.ndarray, digits: int = 2) -> str:
    """mean +- sample standard deviation"""
    return f"{values.mean():.{digits}f} ± {values.std(ddof=1):.{digits}f}"


def print_table(stats: dict[str, dict[str, np.ndarray]]) -> None:
    rows = [
        ("x_0, 20 ms path (Mbps)", "x0", 1),
        ("x_1, 80 ms path (Mbps)", "x1", 1),
        ("RTT_0 (ms)", "rtt0", 1),
        ("RTT_1 (ms)", "rtt1", 1),
        ("cwnd_0 (packets)", "cwnd0", 1),
        ("cwnd_1 (packets)", "cwnd1", 1),
        ("Retransmits after 5 s, snd0", "retx0", 1),
        ("Retransmits after 5 s, snd1", "retx1", 1),
        ("x_0 / x_1", "x_ratio", 2),
        ("RTT_1 / RTT_0", "rtt_ratio", 2),
        ("(RTT_1 / RTT_0)²", "rtt_ratio_sq", 2),
        ("Jain's index (whole run)", "jain", 3),
    ]
    names = [STYLE[a]["label"] for a in stats]
    print("| Metric | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 1) + "|")
    for label, key, digits in rows:
        cells = [fmt(s[key], digits) for s in stats.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


def style_axes(ax) -> None:
    """Recessive axes: light horizontal grid, no top/right spines."""
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelcolor=INK)


def grouped_bars(ax, groups, stats, keys) -> None:
    """One bar per algorithm in each group, with +-1 std error bars."""
    width = 0.36
    centers = np.arange(len(groups))
    for i, (algo, s) in enumerate(stats.items()):
        means = [s[k].mean() for k in keys]
        stds = [s[k].std(ddof=1) for k in keys]
        offset = (i - (len(stats) - 1) / 2) * (width + 0.02)
        bars = ax.bar(
            centers + offset,
            means,
            width,
            yerr=stds,
            capsize=4,
            color=STYLE[algo]["color"],
            hatch=STYLE[algo]["hatch"],
            edgecolor="white",
            linewidth=0,
            error_kw=dict(ecolor=INK, elinewidth=1),
            label=STYLE[algo]["label"],
        )
        ax.bar_label(bars, fmt="%.1f", padding=3, color=INK, fontsize=8)
    ax.set_xticks(centers, groups)
    style_axes(ax)


def plot_throughput(stats, path) -> None:
    fig, (ax_x, ax_r) = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")

    grouped_bars(
        ax_x, ["snd0 (RTT_min 20 ms)", "snd1 (RTT_min 80 ms)"], stats, ["x0", "x1"]
    )
    ax_x.set_ylabel("Steady-state throughput (Mbps)")
    ax_x.set_title("Throughput per flow", color=INK, loc="left")

    grouped_bars(
        ax_r,
        [
            "Measured\nx_0 / x_1",
            "Model 1/RTT\nRTT_1 / RTT_0",
            "Model 1/RTT²\n(RTT_1 / RTT_0)²",
        ],
        stats,
        ["x_ratio", "rtt_ratio", "rtt_ratio_sq"],
    )
    ax_r.set_ylabel("Ratio (snd0 ÷ snd1, unitless)")
    ax_r.set_title("Throughput ratio vs. RTT-based models", color=INK, loc="left")
    ax_r.legend(frameon=False)

    fig.suptitle(
        f"E3: two flows sharing a 50 Mbps bottleneck (mean ± std, {len(TRIALS)} trials)",
        color=INK,
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_jain(trials_by_algo, path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    for algo, trials in trials_by_algo.items():
        n = min(len(t.jain) for t in trials)  # trials can differ by one window
        t = trials[0].jain_t[:n]
        values = np.array([tr.jain[:n] for tr in trials])
        mean, std = values.mean(axis=0), values.std(axis=0, ddof=1)
        color = STYLE[algo]["color"]
        ax.fill_between(
            t,
            mean - std,
            np.minimum(mean + std, 1),
            color=color,
            alpha=0.18,
            linewidth=0,
        )
        ax.plot(
            t,
            mean,
            color=color,
            linewidth=2,
            label=f"{STYLE[algo]['label']} (mean ± std)",
        )
        ax.annotate(
            STYLE[algo]["label"],
            (t[-1], mean[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=INK,
        )
    ax.axhline(1.0, color=MUTED, linewidth=1, linestyle="--")
    ax.axhline(0.5, color=MUTED, linewidth=1, linestyle=":")
    ax.text(0.5, 1.005, "J = 1: equal shares", color=MUTED, fontsize=8, va="bottom")
    ax.text(
        0.5, 0.505, "J = 1/n: one flow takes all", color=MUTED, fontsize=8, va="bottom"
    )
    ax.set_xlim(0, None)
    ax.set_ylim(0.45, 1.05)
    ax.set_xlabel("Time since flows started (s), end of 5 s window")
    ax.set_ylabel("Jain's fairness index J")
    ax.set_title(
        f"E3: fairness over a sliding 5 s window ({len(TRIALS)} trials)",
        color=INK,
        loc="left",
    )
    ax.legend(frameon=False, loc="lower right")
    style_axes(ax)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    trials_by_algo = {a: [load_trial(a, t) for t in TRIALS] for a in ALGORITHMS}
    stats = {a: summarize(trials) for a, trials in trials_by_algo.items()}

    PLOTS_DIR.mkdir(exist_ok=True)
    plot_throughput(stats, PLOTS_DIR / "e3_throughput.png")
    plot_jain(trials_by_algo, PLOTS_DIR / "e3_jain.png")
    print_table(stats)
    print(f"\nWrote {PLOTS_DIR / 'e3_throughput.png'} and {PLOTS_DIR / 'e3_jain.png'}")


if __name__ == "__main__":
    main()
