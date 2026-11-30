# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E5 analysis: one flow per algorithm under random (non-congestion) loss.

The network runs with --bw 50 --delay 10ms --buf 1 and --loss in
{0.01, 0.1, 0.5, 1, 2} percent, so p = loss / 100. For each loss rate and
algorithm this script reports, as mean +- std over the trials:

* steady-state throughput x and link utilisation x / C
* measured RTT (mean smoothed RTT from the ss samples) and mean cwnd
* the Mathis prediction x = (MSS / RTT) * sqrt(3 / (2p)), capped at C, using
  that trial's MSS and RTT (handout)
* retransmissions after slow start
* the busiest CPU core during the trial

Usage (from the repo root):
    python3 project-cc/scripts/analyze_e5.py

Writes plots/e5_throughput.png and prints a Markdown table for the README.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    PLOTS_DIR,
    load_cpu,
    load_iperf,
    load_ss,
    mean_std,
    peak_core_cpu,
    steady_cwnd,
    steady_retransmits,
    steady_rtt,
    steady_throughput,
)
from ccplot import ALGO_STYLE, INK, MUTED, style_axes

E5_DIR = DATA_DIR / "e5"
C_MBPS = 50.0  # --bw
LOSSES = ["0.01", "0.1", "0.5", "1", "2"]  # --loss, in percent
ALGORITHMS = ["reno", "cubic", "bbr"]
TRIALS = range(1, 6)
CPU_WARN_PCT = 90.0

_MSS = re.compile(r"\bmss:(\d+)")


@dataclass
class Trial:
    """Per-trial results for one loss rate and algorithm."""

    x: float  # steady-state throughput (Mbps)
    rtt: float  # mean steady-state RTT (ms)
    cwnd: float  # mean steady-state cwnd (packets)
    mss: int  # bytes, from the ss samples
    mathis: float  # Mathis prediction capped at C (Mbps)
    retx: int  # retransmissions after slow start
    cpu_peak: float  # busiest core during the trial (%)


def p_of(loss: str) -> float:
    return float(loss) / 100


def mathis_mbps(mss_bytes: float, rtt_ms: float, p: float) -> float:
    """Mathis et al.: x = (MSS / RTT) * sqrt(3 / (2p)), capped at C."""
    x = (mss_bytes * 8 / (rtt_ms / 1000)) * np.sqrt(3 / (2 * p)) / 1e6
    return min(x, C_MBPS)


def trial_mss(path: Path) -> int:
    """Most common mss: value in the sampler file (1448 B with a 1500 B MTU)."""
    values = [int(m[1]) for m in _MSS.finditer(path.read_text())]
    if not values:
        raise ValueError(f"{path}: no mss: field in the ss samples")
    return int(np.bincount(values).argmax())


def load_trial(loss: str, algo: str, trial: int, cpu) -> Trial:
    stem = f"e5_l{loss}_{algo}_t{trial}"
    run = load_iperf(E5_DIR / f"{stem}.json")
    if run.congestion not in (algo, "unknown"):
        raise ValueError(f"{stem}: sender used {run.congestion}, expected {algo}")
    ss_path = E5_DIR / f"{stem}_ss.txt"
    samples = load_ss(ss_path)
    rtt = steady_rtt(samples, run)
    mss = trial_mss(ss_path)
    return Trial(
        x=steady_throughput(run),
        rtt=rtt,
        cwnd=steady_cwnd(samples, run),
        mss=mss,
        mathis=mathis_mbps(mss, rtt, p_of(loss)),
        retx=steady_retransmits(run),
        cpu_peak=peak_core_cpu(cpu, run),
    )


def load_loss(loss: str) -> dict[str, list[Trial]]:
    cpu_path = E5_DIR / f"e5_l{loss}_cpu.csv"
    if not cpu_path.exists():
        raise FileNotFoundError(f"{cpu_path} is missing; was cpumon.py running?")
    cpu = load_cpu(cpu_path)
    return {a: [load_trial(loss, a, t, cpu) for t in TRIALS] for a in ALGORITHMS}


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    x = np.array([t.x for t in trials])
    mathis = np.array([t.mathis for t in trials])
    return {
        "x": x,
        "util": 100 * x / C_MBPS,
        "rtt": np.array([t.rtt for t in trials]),
        "cwnd": np.array([t.cwnd for t in trials]),
        "mathis": mathis,
        "ratio": x / mathis,
        "retx": np.array([t.retx for t in trials], dtype=float),
        "cpu": np.array([t.cpu_peak for t in trials]),
    }


def print_table(stats: dict[str, dict[str, dict[str, np.ndarray]]]) -> None:
    """One table per algorithm: metrics x loss rates (like E4's buffer columns)."""
    rows = [
        ("x (Mbps)", "x", 1),
        ("Link utilisation (%)", "util", 1),
        ("Mathis prediction, capped at C (Mbps)", "mathis", 1),
        ("x / Mathis", "ratio", 2),
        ("RTT (ms)", "rtt", 1),
        ("cwnd (packets)", "cwnd", 1),
        ("Retransmits after 5 s", "retx", 1),
        ("Busiest CPU core during trial (%)", "cpu", 1),
    ]
    header = " | ".join(f"p = {p_of(l):g}" for l in LOSSES)
    for algo in ALGORITHMS:
        print(f"\n**{ALGO_STYLE[algo]['label']}**\n")
        print(f"| Metric | {header} |")
        print("|---" * (len(LOSSES) + 1) + "|")
        for label, key, digits in rows:
            cells = [mean_std(stats[l][algo][key], digits) for l in LOSSES]
            print(f"| {label} | " + " | ".join(cells) + " |")


def cpu_warnings(stats) -> list[str]:
    return [
        f"WARNING: e5_l{l}_{a}_t{i}: one core reached {peak:.0f}% CPU"
        for l in LOSSES
        for a in ALGORITHMS
        for i, peak in enumerate(stats[l][a]["cpu"], start=1)
        if peak >= CPU_WARN_PCT
    ]


def plot_throughput(stats, path: Path) -> None:
    ps = np.array([p_of(l) for l in LOSSES])
    fig, ax = plt.subplots(figsize=(8, 5), layout="constrained")

    # Mathis curve from Reno's mean measured RTT at each p (Mathis models
    # Reno), drawn uncapped and capped so the C limit is visible.
    p_fine = np.logspace(np.log10(ps.min()) - 0.2, np.log10(ps.max()) + 0.2, 200)
    reno_rtt = np.array([stats[l]["reno"]["rtt"].mean() for l in LOSSES])
    rtt_fine = np.interp(np.log10(p_fine), np.log10(ps), reno_rtt)
    mss = 1448
    raw = (mss * 8 / (rtt_fine / 1000)) * np.sqrt(3 / (2 * p_fine)) / 1e6
    ax.plot(p_fine, raw, color=MUTED, linestyle=":", linewidth=1.2,
            label="Mathis (MSS / RTT)·√(3 / 2p), Reno's RTT")
    ax.plot(p_fine, np.minimum(raw, C_MBPS), color=INK, linewidth=1.6,
            label="Mathis, capped at C")
    ax.axhline(C_MBPS, color=MUTED, linewidth=0.8, linestyle="--")
    ax.annotate(f"C = {C_MBPS:g} Mbps", (p_fine[0], C_MBPS), xytext=(2, 4),
                textcoords="offset points", color=MUTED, fontsize=9)

    for i, algo in enumerate(ALGORITHMS):
        style = ALGO_STYLE[algo]
        mean = np.array([stats[l][algo]["x"].mean() for l in LOSSES])
        std = np.array([stats[l][algo]["x"].std(ddof=1) for l in LOSSES])
        # Small horizontal offsets so error bars at the same p don't overlap.
        offset = 10 ** ((i - 1) * 0.03)
        ax.errorbar(ps * offset, mean, yerr=std, color=style["color"],
                    marker="os^"[i], markersize=6, linewidth=1.8, capsize=3,
                    label=f"{style['label']} (mean ± std, {len(TRIALS)} trials)")

    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Random loss probability p")
    ax.set_ylabel("Steady-state throughput (Mbps)")
    ax.set_title("E5: throughput vs. random loss (C = 50 Mbps, B = 1 BDP)",
                 color=INK, loc="left")
    ax.legend(frameon=False, loc="lower left", fontsize=9)
    style_axes(ax)
    ax.grid(axis="x", which="major", color="#e4e3dd", linewidth=0.8)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> None:
    stats = {}
    for loss in LOSSES:
        trials_by_algo = load_loss(loss)
        stats[loss] = {a: summarize(t) for a, t in trials_by_algo.items()}

    PLOTS_DIR.mkdir(exist_ok=True)
    plot_throughput(stats, PLOTS_DIR / "e5_throughput.png")
    print_table(stats)
    for warning in cpu_warnings(stats):
        print(warning)
    print(f"\nWrote {PLOTS_DIR / 'e5_throughput.png'}")


if __name__ == "__main__":
    main()
