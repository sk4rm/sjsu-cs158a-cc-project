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
    load_cpu_if_present,
    load_iperf,
    load_ss,
    mean_std,
    peak_core_cpu,
    steady_retransmits,
    steady_rtt,
    steady_samples,
    steady_throughput,
)
from ccplot import ALGO_STYLE, INK, style_axes

E2_DIR = DATA_DIR / "e2"
BUFFERS = ["0.1", "1", "4"]  # --buf values, in BDP
ALGORITHMS = ["reno", "cubic", "bbr"]
TRIALS = range(1, 6)
LINK_MBPS = 35  # --bw
CPU_LIMIT = 90  # % on one core above which a trial measured the VM, not TCP
MIN_RTT = 20  # ms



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
    if not (E2_DIR / f"{file_stem(ALGORITHMS[0], TRIALS[0], buf)}.json").exists():
        return None
    cpu = load_cpu_if_present(E2_DIR / f"e2_b{buf}_cpu.csv")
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


def print_tables(stats_by_buf: dict[str, dict[str, dict[str, np.ndarray]]]) -> None:
    """One Markdown table per algorithm, with one column per buffer size."""
    rows = [
        ("x (Mbps)", "x", 1),
        ("Link utilisation (%)", "util", 1),
        ("Queueing delay (ms)", "delay", 1),
        ("RTT (ms)", "rtt", 1),
        ("cwnd (packets)", "cwnd", 1),
        ("Retransmits after 5 s", "retx", 1),
        ("Busiest CPU core during trial (%)", "cpu", 1),
    ]
    names = [f"B = {b} BDP" for b in stats_by_buf]
    predicted = [f"{float(b) * MIN_RTT:.0f}" for b in stats_by_buf]
    for algo in ALGORITHMS:
        print(f"\n**{ALGO_STYLE[algo]['label']}**\n")
        print("| Metric | " + " | ".join(names) + " |")
        print("|---" * (len(names) + 1) + "|")
        for label, key, digits in rows:
            cells = [mean_std(s[algo][key], digits) for s in stats_by_buf.values()]
            print(f"| {label} | " + " | ".join(cells) + " |")
            if key == "delay":
                print("| Predicted peak queueing delay B / C (ms) | " + " | ".join(predicted) + " |")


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
        f"E2: cwnd over time for each buffer size (mean ± std, {len(TRIALS)} trials per algorithm per buffer)",
        color=INK,
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_delay(stats, path) -> None:
    """Utilization (left) and queueing delay (right) per buffer size.

    Both panels are grouped bars with mean +- std error bars; the right panel
    adds the model's peak queueing delay B / C = buf x RTT_min per buffer size.
    """
    fig, (ax_u, ax_d) = plt.subplots(1, 2, figsize=(11, 4.6), layout="constrained")
    labels = [f"{b} BDP" for b in stats]
    centers = np.arange(len(stats))
    width = 0.26

    for i, algo in enumerate(ALGORITHMS):
        style = ALGO_STYLE[algo]
        offset = (i - 1) * width
        for ax, key, fmt in ((ax_u, "util", "%.0f"), (ax_d, "delay", "%.1f")):
            means = [s[algo][key].mean() for s in stats.values()]
            stds = [s[algo][key].std(ddof=1) for s in stats.values()]
            bars = ax.bar(
                centers + offset,
                means,
                width,
                yerr=stds,
                capsize=3,
                color=style["color"],
                hatch=style["hatch"],
                edgecolor="white",
                linewidth=0,
                error_kw=dict(ecolor=INK, elinewidth=1),
                label=style["label"],
            )
            ax.bar_label(bars, fmt=fmt, padding=3, color=INK, fontsize=8)

    # Model: a full buffer drains in B / C = buf x RTT_min, the peak delay.
    for c, buf in zip(centers, stats):
        ax_d.hlines(float(buf) * MIN_RTT, c - 0.42, c + 0.42, colors=INK, linestyles="dashed",
                    linewidth=1.5, label="Predicted peak B / C" if c == 0 else None)

    for ax in (ax_u, ax_d):
        ax.set_xticks(centers, labels)
        ax.set_xlabel("Bottleneck buffer B (multiples of BDP)")
        style_axes(ax)
    ax_u.set_ylim(0, 105)
    ax_u.set_ylabel("Link utilization U = x / C (%)")
    ax_u.set_title("Link utilization", color=INK, loc="left")
    ax_d.set_ylabel("Queueing delay = RTT − RTT_min (ms)")
    ax_d.set_title("Queueing delay vs. predicted peak B / C", color=INK, loc="left")
    handles, names = ax_d.get_legend_handles_labels()
    fig.legend(handles, names, frameon=False, loc="outside lower center", ncol=4)
    fig.suptitle(f"E2: utilization vs. queueing delay, C = {LINK_MBPS} Mbps "
                 f"(mean ± std, {len(TRIALS)} trials)", color=INK)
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

    PLOTS_DIR.mkdir(exist_ok=True)
    plot_cwnd(trials_by_buf, PLOTS_DIR / "e2_cwnd.png")
    plot_delay(stats_by_buf, PLOTS_DIR / "e2_delay.png")
    print_tables(stats_by_buf)
    for warning in cpu_warnings(stats_by_buf):
        print(f"WARNING: {warning}")
    print(f"\nWrote {PLOTS_DIR / 'e2_cwnd.png'} and {PLOTS_DIR / 'e2_delay.png'}")


if __name__ == "__main__":
    main()
