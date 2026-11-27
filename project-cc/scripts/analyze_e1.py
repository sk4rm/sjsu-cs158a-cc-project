# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E1 analysis: one flow for each of three algorithms.

snd0 has RTT_min = 20 ms (--delay 10ms). For each algorithm this script reports, 
as mean +- std over the trials:

* measured RTT
* steady-state cwnd
* steady-state retransmission

Usage (from the repo root):
    python3 project-cc/scripts/analyze_e1.py

Writes plots/e1_cwnd.png and prints a Markdown table for the README.
"""

from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    PLOTS_DIR,
    STEADY_START_S,
    load_iperf,
    load_ss,
    mean_std,
    steady_retransmits,
    steady_rtt,
    steady_samples,
)
from ccplot import ALGO_STYLE, INK, style_axes

E1_DIR = DATA_DIR / "e1"
SETTING = "b1"  # --buf 1
ALGORITHMS = ["reno", "cubic", "bbr"]
TRIALS = range(1, 6)


@dataclass
class Trial:
    """Per-trial results for one algorithm."""

    rtt: float  # mean steady-state RTT (ms)
    cwnd: np.array  # cwnd (packets) for each timestamp
    cwnd_t: np.array  # cwnd sample timestamps
    retx: int  # retransmissions after slow start


def file_stem(algo: str, trial: int) -> str:
    return f"e1_{SETTING}_{algo}_t{trial}"


def load_trial(algo: str, trial: int) -> Trial:
    stem = file_stem(algo, trial)
    run = load_iperf(E1_DIR / f"{stem}.json")
    samples = load_ss(E1_DIR / f"{stem}_ss.txt")
    return Trial(
        rtt=steady_rtt(samples, run),
        cwnd=np.array([s.cwnd for s in steady_samples(samples, run)]),
        cwnd_t=np.array([s.t - run.start for s in steady_samples(samples, run)]),
        retx=steady_retransmits(run),
    )


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    return {
        "rtt": np.array([t.rtt for t in trials]),
        "cwnd": np.array([t.cwnd.mean() for t in trials]),
        "retx": np.array([t.retx for t in trials], dtype=float),
    }


def print_table(stats: dict[str, dict[str, np.ndarray]]) -> None:
    rows = [
        ("RTT (ms)", "rtt", 1),
        ("cwnd (packets)", "cwnd", 1),
        ("Retransmits after 5 s", "retx", 1),
    ]
    names = [ALGO_STYLE[a]["label"] for a in stats]
    print("| Metric | " + " | ".join(names) + " |")
    print("|---" * (len(names) + 1) + "|")
    for label, key, digits in rows:
        cells = [mean_std(s[key], digits) for s in stats.values()]
        print(f"| {label} | " + " | ".join(cells) + " |")


def plot_cwnd(trials_by_algo, path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    for algo, trials in trials_by_algo.items():
        n = min([len(tr.cwnd) for tr in trials])
        t = trials[0].cwnd_t[:n]
        values = np.array([tr.cwnd[:n] for tr in trials])
        mean, std = values.mean(axis=0), values.std(axis=0, ddof=1)
        color = ALGO_STYLE[algo]["color"]
        ax.fill_between(
            t,
            mean - std,
            mean + std,
            color=color,
            alpha=0.18,
            linewidth=0,
        )
        ax.plot(
            t,
            mean,
            color=color,
            linewidth=2,
            label=f"{ALGO_STYLE[algo]['label']} (mean ± std)",
        )
        ax.annotate(
            ALGO_STYLE[algo]["label"],
            (t[-1], mean[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=INK,
        )
    ax.set_xlim(STEADY_START_S, None)
    ax.set_ylim(0, 200)
    ax.set_xlabel("Time since flows started (s)")
    ax.set_ylabel("cwnd (packets)")
    ax.set_title(
        f"E1: cwnd over time ({len(TRIALS)} trials)",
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
    plot_cwnd(trials_by_algo, PLOTS_DIR / "e1_cwnd.png")
    print_table(stats)
    print(f"\nWrote {PLOTS_DIR / 'e1_cwnd.png'}")


if __name__ == "__main__":
    main()
