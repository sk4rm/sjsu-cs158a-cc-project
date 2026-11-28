# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E2 analysis: one flow for each of three algorithms, using different BDP values.

snd has RTT_min = 20 ms, and the bottleneck buffer is 0.1, 1 or 4 BDP
(one Mininet run per size). For each buffer size this script reports, as
mean +- std over the trials:

* steady-state throughput
* link utilization
* measured RTT
* steady-state cwnd
* steady-state retransmission

Usage (from the repo root):
    python3 project-cc/scripts/analyze_e2.py

Writes plots/e2_delay.png and plots/e2_cwnd.png and prints a Markdown table for 
the README.
"""

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    PLOTS_DIR,
    STEADY_START_S,
    load_cpu,
    load_iperf,
    load_ss,
    mean_std,
    peak_core_cpu,
    steady_retransmits,
    steady_rtt,
    steady_samples,
    steady_throughput,
)
from itertools import chain
from ccplot import ALGO_STYLE, INK, style_axes

E2_DIR = DATA_DIR / "e2"
BUFFERS = ["0.1", "1", "4"]  # --buf values, in BDP
ALGORITHMS = ["reno", "cubic", "bbr"]
TRIALS = range(1, 6)
LINK_MBPS = 35  # --bw
CPU_LIMIT = 90  # % on one core above which a trial measured the VM, not TCP
MIN_RTT = 20  # ms

# Legends go under the x-axis label so they never cover bars or lines.
LEGEND_BELOW = dict(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.16))


@dataclass
class Trial:
    """Per-trial results for one algorithm."""

    x: float  # steady-state throughput (Mbps
    rtt: float  # mean steady-state RTT (ms)
    cwnd: np.array  # cwnd (packets) for each timestamp
    cwnd_t: np.array  # cwnd sample timestamps
    retx: int  # retransmissions after slow start
    cpu_peak: float  # busiest core during the trial (%)


def file_stem(algo: str, trial: int, buf: str) -> str:
    return f"e2_b{buf}_{algo}_t{trial}"


def load_trial(buf: str, algo: str, trial: int, cpu) -> Trial:
    stem = file_stem(algo, trial, buf)
    run = load_iperf(E2_DIR / f"{stem}.json")
    samples = load_ss(E2_DIR / f"{stem}_ss.txt")
    return Trial(
        x=steady_throughput(run),
        rtt=steady_rtt(samples, run),
        cwnd=np.array([s.cwnd for s in steady_samples(samples, run)]),
        cwnd_t=np.array([s.t - run.start for s in steady_samples(samples, run)]),
        retx=steady_retransmits(run),
        cpu_peak=peak_core_cpu(cpu, run),
    )


def load_buffer(buf: str) -> list[Trial] | None:
    """All trials for one buffer size, or None if it hasn't been run yet."""
    cpu_path = E2_DIR / f"e2_b{buf}_cpu.csv"
    if not cpu_path.exists():
        return None
    cpu = load_cpu(cpu_path)
    return {a: [load_trial(buf, a, t, cpu) for t in TRIALS] for a in ALGORITHMS}


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    x = np.array([t.x for t in trials])
    return {
        "x": x,
        "util": 100 * x / LINK_MBPS,
        "delay": np.array([t.rtt - MIN_RTT for t in trials]),
        "rtt": np.array([t.rtt for t in trials]),
        "cwnd": np.array([t.cwnd.mean() for t in trials]),
        "retx": np.array([t.retx for t in trials], dtype=float),
        "cpu": np.array([t.cpu_peak for t in trials]),
    }


def print_table(stats: dict[str, dict[str, np.ndarray]]) -> None:
    rows = [
        ("x (Mbps)", "x", 1),
        ("Link utilisation (%)", "util", 1),
        ("Queueing delay (ms)", "delay", 1),
        ("RTT (ms)", "rtt", 1),
        ("cwnd (packets)", "cwnd", 1),
        ("Retransmits after 5 s", "retx", 1),
        ("Busiest CPU core during trial (%)", "cpu", 1),
    ]
    names = [ALGO_STYLE[a]["label"] for a in stats]
    print("| Metric | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 1) + "|")
    for label, key, digits in rows:
        cells = [mean_std(s[key], digits) for s in stats.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


def cpu_warnings(stats: dict[str, dict[str, np.ndarray]]) -> list[str]:
    """One line per trial whose busiest core crossed CPU_LIMIT."""
    return [
        f"B = {buf} BDP, algo {a}, trial {i}: a core reached {peak:.0f}% - lower --bw and rerun"
        for buf, s in stats.items()
        for a in ALGORITHMS
        for i, peak in enumerate(s[a]["cpu"], start=1)
        if peak >= CPU_LIMIT
    ]


def plot_cwnd(trials_by_buf, path) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(3, 1, figsize=(9, 12.6), layout="constrained")
    axes = [ax1, ax2, ax3]
    for i in range(0, len(axes)):
        for algo, trials in trials_by_buf[BUFFERS[i]].items():
            n = min([len(tr.cwnd) for tr in trials])
            t = trials[0].cwnd_t[:n]
            values = np.array([tr.cwnd[:n] for tr in trials])
            mean, std = values.mean(axis=0), values.std(axis=0, ddof=1)
            color = ALGO_STYLE[algo]["color"]
            axes[i].fill_between(
                t,
                mean - std,
                mean + std,
                color=color,
                alpha=0.18,
                linewidth=0,
            )
            axes[i].plot(
                t,
                mean,
                color=color,
                linewidth=2,
                label=f"{ALGO_STYLE[algo]['label']} (mean ± std)",
            )
            axes[i].annotate(
                ALGO_STYLE[algo]["label"],
                (t[-1], mean[-1]),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                color=INK,
            )
            axes[i].set_xlim(STEADY_START_S, None)
            axes[i].set_xlabel("Time since flows started (s)")
            axes[i].set_ylabel("cwnd (packets)")
            axes[i].legend(frameon=False, loc="lower right")
            axes[i].set_title(f"cwnd over time, B = {BUFFERS[i]} BDP")
            style_axes(axes[i])

    fig.suptitle(
        f"E2: cwnd over time for varying BDPs (mean ± std, {len(TRIALS)} trials per algorithm per buffer)",
        color=INK,
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_delay(stats, path) -> None:
    fig, ax1 = plt.subplots(figsize=(9, 4.2), layout="constrained")
    ax2 = ax1.twinx()

    labels = [f"{b} BDP" for b in stats]
    centers = np.arange(len(stats))
    width = 0.24

    for i, algo in enumerate(ALGORITHMS):
        style = ALGO_STYLE[algo]
        util_means = [s[algo]["util"].mean() for s in stats.values()]
        util_stds = [s[algo]["util"].std(ddof=1) for s in stats.values()]
        offset = (i - 1) * (width + 0.02)
        util_bars = ax1.bar(
            centers + offset,
            util_means,
            width,
            yerr=util_stds,
            capsize=4,
            color=style["color"],
            hatch=style["hatch"],
            edgecolor="white",
            linewidth=0,
            error_kw=dict(ecolor=INK, elinewidth=1),
            label=f"{style['label']} (utilization)",
        )
        ax1.bar_label(util_bars, fmt="%.0f%%", padding=3, color=INK, fontsize=8)

        delay_means = np.array([s[algo]["delay"].mean() for s in stats.values()], dtype=float)
        delay_stds = np.array([s[algo]["delay"].std(ddof=1) for s in stats.values()], dtype=float)
        ax2.fill_between(
            centers + offset,
            delay_means - delay_stds,
            delay_means + delay_stds,
            color=style["stacked_color"],
            alpha=0.18,
            linewidth=0,
        )
        ax2.plot(
            centers + offset,
            delay_means,
            color=style["stacked_color"],
            linewidth=4,
            label=f"{ALGO_STYLE[algo]['label']} (delay)",
        )

    ax1.set_xticks(centers, labels)
    ax1.set_ylim(0, 105)
    ax1.set_xlabel("Bottleneck buffer B (multiples of BDP)")
    ax1.set_ylabel("Link utilization (%)")
    ax1.set_title("E2: Link utilization and queueing delay per BDP", color=INK, loc="left")

    ax2.set_ylim(0, None)
    ax2.set_ylabel("Queueing delay (ms)")

    # Below the axes: the bars reach the top at shallow buffers.
    handles1, labels1 = ax1.get_legend_handles_labels()
    handles2, labels2 = ax2.get_legend_handles_labels()
    handles, labels = [None] * 6, [None] * 6
    handles[::2], handles[1::2] = handles1, handles2
    labels[::2], labels[1::2] = labels1, labels2
    ax2.legend(handles, labels, **LEGEND_BELOW, ncol=3)
    style_axes(ax1)

    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    trials_by_buf = {}
    for buf in BUFFERS:
        trials = load_buffer(buf)
        if trials is None:
            print(f"Skipping B = {buf} BDP: no data in {E2_DIR} yet")
        else:
            trials_by_buf[buf] = trials
    if not trials_by_buf:
        raise SystemExit("No E2 data found; run the e2_b*.mn scripts first.")
    stats_by_buf = {b: {a: summarize(trials[a]) for a in ALGORITHMS} for b, trials in trials_by_buf.items()}

    trials_by_algo = {
        a: list(chain.from_iterable(inner.get(a) for inner in trials_by_buf.values()))
        for a in ALGORITHMS
    }

    stats_by_algo = {a: summarize(trials) for a, trials in trials_by_algo.items()}

    PLOTS_DIR.mkdir(exist_ok=True)
    plot_cwnd(trials_by_buf, PLOTS_DIR / "e2_cwnd.png")
    plot_delay(stats_by_buf, PLOTS_DIR / "e2_delay.png")
    print_table(stats_by_algo)
    for warning in cpu_warnings(stats_by_buf):
        print(f"WARNING: {warning}")
    print(f"\nWrote {PLOTS_DIR / 'e2_cwnd.png'} and {PLOTS_DIR / 'e2_delay.png'}")


if __name__ == "__main__":
    main()
