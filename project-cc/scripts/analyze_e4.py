# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E4 analysis: one BBR flow (snd0) against one CUBIC flow (snd1).

Both flows have RTT_min = 20 ms, and the bottleneck buffer is 0.1, 1 or 4 BDP
(one Mininet run per size). For each buffer size this script reports, as
mean +- std over the trials:

* each flow's steady-state throughput and share x_i / (x_0 + x_1)
* Jain's fairness index over the whole run, and over a sliding 5 s window
* link utilisation, measured RTT, cwnd and retransmissions of each flow
* the busiest CPU core during each trial (from cpumon.py), to show the
  emulator was not CPU-bound

Usage (from the repo root):
    uv run project-cc/scripts/analyze_e4.py

Buffer sizes with no data yet are skipped, so this can run after each
configuration. Writes plots/e4_share.png and plots/e4_jain.png and prints a
Markdown table for the README.
"""

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    PLOTS_DIR,
    aligned_intervals,
    jain,
    load_cpu_if_present,
    load_iperf,
    load_ss,
    mean_std,
    peak_core_cpu,
    sliding_jain,
    steady_cwnd,
    steady_retransmits,
    steady_rtt,
    steady_throughput,
)
from ccplot import ALGO_STYLE, INK, MUTED, style_axes

E4_DIR = DATA_DIR / "e4"
BUFFERS = ["0.1", "1", "4"]  # --buf values, in BDP
TRIALS = range(1, 6)
LINK_MBPS = 50  # --bw
FLOWS = ("bbr", "cubic")  # algorithm on snd0, snd1
CPU_LIMIT = 90  # % on one core above which a trial measured the VM, not TCP

# Ordinal buffer sizes: one hue, light -> dark as the buffer deepens.
BUFFER_COLORS = {"0.1": "#86b6ef", "1": "#2a78d6", "4": "#104281"}

# Legends go under the x-axis label so they never cover bars or lines.
LEGEND_BELOW = dict(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16))


@dataclass
class Trial:
    """Per-trial results for one buffer size; tuples are (snd0 BBR, snd1 CUBIC)."""

    x: tuple[float, float]  # steady-state throughput (Mbps)
    rtt: tuple[float, float]  # mean steady-state RTT (ms)
    cwnd: tuple[float, float]  # mean steady-state cwnd (packets)
    retx: tuple[int, int]  # retransmissions after slow start
    cpu_peak: float  # busiest core during the trial (%)
    jain_t: np.ndarray  # window end times (s since the flows started)
    jain: np.ndarray  # Jain's index over each window


def file_stem(buf: str, trial: int, sender: str) -> str:
    return f"e4_b{buf}_bbr-cubic_t{trial}_{sender}"


def load_trial(buf: str, trial: int, cpu) -> Trial:
    runs, rtts, cwnds = [], [], []
    for sender, algo in zip(("snd0", "snd1"), FLOWS):
        stem = file_stem(buf, trial, sender)
        run = load_iperf(E4_DIR / f"{stem}.json")
        # iperf3 silently keeps the default algorithm if -C names one the
        # kernel doesn't have (e.g. tcp_bbr not loaded), so check it.
        if run.congestion != algo:
            raise ValueError(f"{stem}: expected {algo}, iperf3 used {run.congestion}")
        samples = load_ss(E4_DIR / f"{stem}_ss.txt")
        runs.append(run)
        rtts.append(steady_rtt(samples, run))
        cwnds.append(steady_cwnd(samples, run))
    jain_t, jain_v = sliding_jain(*aligned_intervals(*runs))
    return Trial(
        x=(steady_throughput(runs[0]), steady_throughput(runs[1])),
        rtt=(rtts[0], rtts[1]),
        cwnd=(cwnds[0], cwnds[1]),
        retx=(steady_retransmits(runs[0]), steady_retransmits(runs[1])),
        cpu_peak=max(peak_core_cpu(cpu, run) for run in runs),
        jain_t=jain_t,
        jain=jain_v,
    )


def load_buffer(buf: str) -> list[Trial] | None:
    """All trials for one buffer size, or None if it hasn't been run yet."""
    if not list(E4_DIR.glob(f"e4_b{buf}_*_t1_snd0.json")):
        return None
    cpu = load_cpu_if_present(E4_DIR / f"e4_b{buf}_cpu.csv")
    return [load_trial(buf, t, cpu) for t in TRIALS]


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    x0 = np.array([t.x[0] for t in trials])
    x1 = np.array([t.x[1] for t in trials])
    total = x0 + x1
    return {
        "x0": x0,
        "x1": x1,
        "share0": 100 * x0 / total,
        "share1": 100 * x1 / total,
        "jain": np.array([jain([a, b]) for a, b in zip(x0, x1)]),
        "util": 100 * total / LINK_MBPS,
        "rtt0": np.array([t.rtt[0] for t in trials]),
        "rtt1": np.array([t.rtt[1] for t in trials]),
        "cwnd0": np.array([t.cwnd[0] for t in trials]),
        "cwnd1": np.array([t.cwnd[1] for t in trials]),
        "retx0": np.array([t.retx[0] for t in trials], dtype=float),
        "retx1": np.array([t.retx[1] for t in trials], dtype=float),
        "cpu": np.array([t.cpu_peak for t in trials]),
    }


def print_table(stats: dict[str, dict[str, np.ndarray]]) -> None:
    rows = [
        ("x_0, BBR (Mbps)", "x0", 1),
        ("x_1, CUBIC (Mbps)", "x1", 1),
        ("BBR share x_0 / (x_0 + x_1) (%)", "share0", 1),
        ("CUBIC share x_1 / (x_0 + x_1) (%)", "share1", 1),
        ("Jain's index (whole run)", "jain", 3),
        ("Link utilisation (x_0 + x_1) / C (%)", "util", 1),
        ("RTT_0, BBR (ms)", "rtt0", 1),
        ("RTT_1, CUBIC (ms)", "rtt1", 1),
        ("cwnd_0, BBR (packets)", "cwnd0", 1),
        ("cwnd_1, CUBIC (packets)", "cwnd1", 1),
        ("Retransmits after 5 s, BBR", "retx0", 1),
        ("Retransmits after 5 s, CUBIC", "retx1", 1),
        ("Busiest CPU core during trial (%)", "cpu", 1),
    ]
    print("| Metric | " + " | ".join(f"B = {b} BDP" for b in stats) + " |")
    print("|---" * (len(stats) + 1) + "|")
    for label, key, digits in rows:
        cells = [mean_std(s[key], digits) for s in stats.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


def cpu_warnings(stats: dict[str, dict[str, np.ndarray]]) -> list[str]:
    """One line per trial whose busiest core crossed CPU_LIMIT."""
    return [
        f"B = {buf} BDP, trial {i}: a core reached {peak:.0f}% - lower --bw and rerun"
        for buf, s in stats.items()
        for i, peak in enumerate(s["cpu"], start=1)
        if peak >= CPU_LIMIT
    ]


def plot_share(stats, path) -> None:
    """Throughput share per flow and Jain's index, one group per buffer size."""
    fig, (ax_s, ax_j) = plt.subplots(
        1, 2, figsize=(11, 4.2), layout="constrained", width_ratios=[3, 2]
    )
    labels = [f"{b} BDP" for b in stats]
    centers = np.arange(len(stats))
    width = 0.36

    for i, (algo, key) in enumerate(zip(FLOWS, ("share0", "share1"))):
        style = ALGO_STYLE[algo]
        means = [s[key].mean() for s in stats.values()]
        stds = [s[key].std(ddof=1) for s in stats.values()]
        offset = (i - 0.5) * (width + 0.02)
        bars = ax_s.bar(
            centers + offset,
            means,
            width,
            yerr=stds,
            capsize=4,
            color=style["color"],
            hatch=style["hatch"],
            edgecolor="white",
            linewidth=0,
            error_kw=dict(ecolor=INK, elinewidth=1),
            label=f"{style['label']} ({'snd0' if i == 0 else 'snd1'})",
        )
        ax_s.bar_label(bars, fmt="%.0f%%", padding=3, color=INK, fontsize=8)
    ax_s.axhline(50, color=MUTED, linewidth=1, linestyle="--", label="Equal share (50%)")
    ax_s.set_xticks(centers, labels)
    ax_s.set_ylim(0, 105)
    ax_s.set_xlabel("Bottleneck buffer B (multiples of BDP)")
    ax_s.set_ylabel("Share of total throughput (%)")
    ax_s.set_title("Throughput share per flow", color=INK, loc="left")
    # Below the axes: the bars reach the top at shallow buffers.
    ax_s.legend(**LEGEND_BELOW, ncol=3)
    style_axes(ax_s)

    means = [s["jain"].mean() for s in stats.values()]
    stds = [s["jain"].std(ddof=1) for s in stats.values()]
    bars = ax_j.bar(
        centers,
        means,
        0.5,
        yerr=stds,
        capsize=4,
        color=[BUFFER_COLORS[b] for b in stats],
        linewidth=0,
        error_kw=dict(ecolor=INK, elinewidth=1),
    )
    ax_j.bar_label(bars, fmt="%.3f", padding=3, color=INK, fontsize=8)
    ax_j.axhline(
        0.5, color=MUTED, linewidth=1, linestyle=":", label="J = 1/n: one flow takes all"
    )
    ax_j.legend(**LEGEND_BELOW)
    ax_j.set_xticks(centers, labels)
    ax_j.set_ylim(0, 1.1)
    ax_j.set_xlabel("Bottleneck buffer B (multiples of BDP)")
    ax_j.set_ylabel("Jain's fairness index J (unitless)")
    ax_j.set_title("Fairness (whole run)", color=INK, loc="left")
    style_axes(ax_j)

    fig.suptitle(
        f"E4: BBR vs. CUBIC on a {LINK_MBPS} Mbps bottleneck "
        f"(mean ± std, {len(TRIALS)} trials)",
        color=INK,
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_jain(trials_by_buf, path) -> None:
    """Sliding 5 s Jain's index over time, one line per buffer size."""
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    for buf, trials in trials_by_buf.items():
        n = min(len(t.jain) for t in trials)  # trials can differ by one window
        t = trials[0].jain_t[:n]
        values = np.array([tr.jain[:n] for tr in trials])
        mean, std = values.mean(axis=0), values.std(axis=0, ddof=1)
        color = BUFFER_COLORS[buf]
        ax.fill_between(
            t,
            mean - std,
            np.minimum(mean + std, 1),
            color=color,
            alpha=0.18,
            linewidth=0,
        )
        ax.plot(t, mean, color=color, linewidth=2, label=f"B = {buf} BDP (mean ± std)")
        ax.annotate(
            f"{buf} BDP",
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
    ax.set_ylabel("Jain's fairness index J (unitless)")
    ax.set_title(
        f"E4: BBR vs. CUBIC fairness over a sliding 5 s window ({len(TRIALS)} trials)",
        color=INK,
        loc="left",
    )
    ax.legend(**LEGEND_BELOW, ncol=3)  # the lines fill the plot area
    style_axes(ax)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    trials_by_buf = {}
    for buf in BUFFERS:
        trials = load_buffer(buf)
        if trials is None:
            print(f"Skipping B = {buf} BDP: no data in {E4_DIR} yet")
        else:
            trials_by_buf[buf] = trials
    if not trials_by_buf:
        raise SystemExit("No E4 data found; run the e4_b*.mn scripts first.")
    stats = {b: summarize(trials) for b, trials in trials_by_buf.items()}

    PLOTS_DIR.mkdir(exist_ok=True)
    plot_share(stats, PLOTS_DIR / "e4_share.png")
    plot_jain(trials_by_buf, PLOTS_DIR / "e4_jain.png")
    print_table(stats)
    for warning in cpu_warnings(stats):
        print(f"WARNING: {warning}")
    print(f"\nWrote {PLOTS_DIR / 'e4_share.png'} and {PLOTS_DIR / 'e4_jain.png'}")


if __name__ == "__main__":
    main()
