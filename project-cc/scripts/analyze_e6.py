# /// script
# requires-python = ">=3.10"
# dependencies = ["matplotlib>=3.8", "numpy>=1.26"]
# ///
"""
E6 analysis: N senders of one algorithm through one bottleneck, sweeping N and B.

Every sender has RTT_min = 20 ms. N is 1, 4, 16 or 64 and the buffer is
BDP/sqrt(N), 1 BDP or 4 BDP (one Mininet run per (N, B) cell, made by
gen_e6.py). For each algorithm and cell this script reports, as mean +- std
over the trials:

* aggregate throughput and link utilisation (sum over all N flows), from the
  bytes each receiver acknowledged (ss bytes_acked), not iperf3's sender
  intervals, which count bytes written into the socket and overshoot the
  link at N = 64 as send buffers fill
* queueing delay (mean RTT - 20 ms, averaged over the flows)
* Jain's index over the N per-flow throughputs
* retransmits after the warm-up, total and per flow
* spread of the summed cwnd, sigma_W / mean (the model's sigma_W)
* synchronization: the mean fraction of senders that cut cwnd (> 20 % drop)
  in the same 100 ms window as each cut, next to what independent senders
  would give
* the busiest CPU core during the measured window

All windows start when the *last* of the N flows has started (CLI start-up
skew), plus a warm-up, and end when the first flow ends.

BBR's cwnd also drops sharply in ProbeRTT (to 4 packets every ~10 s), so for
BBR the synchronization metric counts ProbeRTT phases, not losses.

Usage (from the repo root):
    python3 project-cc/scripts/analyze_e6.py

Writes plots/e6_util.png, e6_delay.png, e6_jain.png, e6_sigma.png and
e6_cwnd_traces.png, and prints one Markdown table per algorithm for the README.
"""

import math
from dataclasses import dataclass

import matplotlib.pyplot as plt
import numpy as np
from ccdata import (
    DATA_DIR,
    CpuLog,
    acked_goodput,
    PLOTS_DIR,
    jain,
    load_cpu,
    load_iperf,
    load_ss,
    mean_std,
    summed_cwnd,
    aligned_intervals_n,
)
from ccplot import ALGO_STYLE, GRID, INK, MUTED, style_axes

E6_DIR = DATA_DIR / "e6"
ALGORITHMS = ["reno", "cubic", "bbr"]
TRIALS = range(1, 6)
NS = [1, 4, 16, 64]
LINK_MBPS = 50  # --bw; change with the CPU pilot decision
MIN_RTT = 20  # ms
BDP_PKTS = LINK_MBPS * 1e6 * MIN_RTT / 1e3 / (1500 * 8)
CPU_LIMIT = 90  # % on one core above which a trial measured the VM, not TCP
SKEW_LIMIT = 1.0  # s between the first and last flow start before we warn
WARMUP_S = {1: 5.0, 4: 5.0, 16: 5.0, 64: 10.0}  # slow start settles later at N = 64
BIN_S = 0.1  # cwnd grid and synchronization window (about one RTT with queueing)
CUT = 0.8  # a "cut" is cwnd falling below this fraction of the previous bin

# Buffer columns of the grid. "sqrt" is BDP/sqrt(N); at N = 1 it is the 1 BDP cell.
COLUMNS = ["sqrt", "1", "4"]
COLUMN_LABEL = {"sqrt": "B = BDP/√N", "1": "B = 1 BDP", "4": "B = 4 BDP"}
# Within one algorithm's panel, buffer size is a magnitude: lighter = smaller.
# Marker and line style repeat the encoding so it never rests on color alone.
COLUMN_STYLE = {
    "sqrt": dict(shade=0.45, marker="o", linestyle="-"),
    "1": dict(shade=0.0, marker="s", linestyle="--"),
    "4": dict(shade=-1.0, marker="^", linestyle=":"),
}

LEGEND_BELOW = dict(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 0.0))


def buf_for(n: int, column: str) -> str:
    """The --buf value (as in the file names) of one grid cell."""
    if column != "sqrt":
        return column
    return f"{1 / math.sqrt(n):g}"


def cell_name(n: int, buf: str) -> str:
    return f"e6_n{n}_b{buf}"


@dataclass
class Trial:
    """Per-trial results for one algorithm in one (N, B) cell."""

    x: np.ndarray  # steady-state throughput of each flow (Mbps)
    rtt: np.ndarray  # mean steady-state RTT of each flow (ms)
    retx: np.ndarray  # retransmits of each flow after the warm-up
    cwnd_t: np.ndarray  # s since the window start, one per BIN_S
    cwnd: np.ndarray  # shape (flows, bins): each flow's cwnd (packets)
    sigma_rel: float  # std / mean of the summed cwnd
    sync: float  # mean fraction of flows cutting in the same window as a cut
    sync_indep: float  # the same, expected if flows cut independently
    skew: float  # s between the first and last flow start
    cpu_peak: float  # busiest core during the measured window (%)


def sync_fraction(cwnd: np.ndarray) -> tuple[float, float]:
    """Synchronization of cwnd cuts across flows.

    A cut is a flow's cwnd falling by more than 20 % from one BIN_S bin to the
    next. For every cut, count the fraction of all N flows that also cut in
    that bin (itself included) and average. Independent flows give about
    1/N + (N-1)/N * p, where p is the chance a flow cuts in any one bin;
    fully synchronized flows give 1. Returns (measured, independent).
    """
    n = cwnd.shape[0]
    cuts = cwnd[:, 1:] < CUT * cwnd[:, :-1]
    if n < 2 or not cuts.any():
        return math.nan, math.nan
    per_bin = cuts.sum(axis=0)
    measured = float((per_bin[per_bin > 0] ** 2).sum() / per_bin.sum() / n)
    p = cuts.mean()
    return measured, 1 / n + (n - 1) / n * p


def load_trial(name: str, n: int, algo: str, trial: int, cpu) -> Trial:
    """One trial of the Mininet run `name` (e.g. "e6_n16_b0.25" or "e6_pilot")."""
    stem = f"{name}_{algo}_t{trial}"
    runs = [load_iperf(E6_DIR / f"{stem}_snd{i}.json") for i in range(n)]
    for i, run in enumerate(runs):
        if run.congestion != algo:
            raise SystemExit(
                f"{stem}_snd{i}.json used {run.congestion}, not {algo}; "
                "is tcp_bbr loaded? Rerun this cell."
            )
    samples = [load_ss(E6_DIR / f"{stem}_snd{i}_ss.txt") for i in range(n)]

    warmup = WARMUP_S[n]
    al = aligned_intervals_n(runs)
    step = al.ends[0]
    steady = (al.ends - step) >= warmup  # intervals that start after the warm-up
    if not steady.any():
        raise ValueError(f"{stem}: no intervals after the {warmup:.0f} s warm-up")

    latest = max(r.start for r in runs)
    t_from, t_to = latest + warmup, latest + al.ends[-1]
    rtt = np.array(
        [
            np.mean([s.rtt_ms for s in flow if t_from <= s.t <= t_to] or [math.nan])
            for flow in samples
        ]
    )

    cwnd_t, cwnd, total = summed_cwnd(samples, t_from, t_to, BIN_S)
    full = ~np.isnan(cwnd).any(axis=0)  # bins where every flow has a sample
    cwnd_t, cwnd, total = cwnd_t[full], cwnd[:, full], total[full]
    sync, indep = sync_fraction(cwnd)

    # Throughput from delivered bytes, stopping 1 s before the first flow
    # ends so every data socket is still open (see acked_goodput).
    x = np.array([acked_goodput(flow, t_from, t_to - 1.0) for flow in samples])

    # CPU over the measured window only: launching and tearing down 2N
    # processes pins a core for a few seconds at N = 64, outside the window.
    starts = [r.start for r in runs]
    during = (cpu.t >= t_from) & (cpu.t <= t_to)
    return Trial(
        x=x,
        rtt=rtt,
        retx=al.retransmits[:, steady].sum(axis=1),
        cwnd_t=cwnd_t,
        cwnd=cwnd,
        sigma_rel=float(total.std() / total.mean()),
        sync=sync,
        sync_indep=indep,
        skew=max(starts) - min(starts),
        cpu_peak=float(cpu.busy[during].max()) if during.any() else math.nan,
    )


def load_cell(name: str, n: int, algos, trials):
    """{algo: [Trial]} for one Mininet run, or None if it hasn't been run yet."""
    cpu_path = E6_DIR / f"{name}_cpu.csv"
    if not cpu_path.exists():
        return None
    # Trials rerun after a failed iperf3 start log CPU to <name>_rerun*_cpu.csv.
    logs = [load_cpu(cpu_path)] + [load_cpu(p) for p in sorted(E6_DIR.glob(f"{name}_rerun*_cpu.csv"))]
    order = np.argsort(np.concatenate([c.t for c in logs]))
    cpu = CpuLog(
        t=np.concatenate([c.t for c in logs])[order],
        busy=np.concatenate([c.busy for c in logs])[order],
    )
    out = {}
    for algo in algos:
        out[algo] = []
        if not any(E6_DIR.glob(f"{name}_{algo}_t*_snd0.json")):
            continue  # algorithm not run in this cell (e.g. a kernel without BBR)
        for t in trials:
            try:
                out[algo].append(load_trial(name, n, algo, t, cpu))
            except FileNotFoundError as e:
                print(f"WARNING: {name} {algo} t{t}: missing {e.filename}; skipped")
    return out


def summarize(trials: list[Trial]) -> dict[str, np.ndarray]:
    """Per-trial metrics as arrays, one entry per trial."""
    agg = np.array([t.x.sum() for t in trials])
    return {
        "x": agg,
        "util": 100 * agg / LINK_MBPS,
        "delay": np.array([np.nanmean(t.rtt) - MIN_RTT for t in trials]),
        "jain": np.array([jain(list(t.x)) for t in trials]),
        "retx": np.array([t.retx.sum() for t in trials], dtype=float),
        "retx_flow": np.array([t.retx.mean() for t in trials]),
        "cwnd_flow": np.array([t.cwnd.mean() for t in trials]),
        "sigma": np.array([t.sigma_rel for t in trials]),
        "sync": np.array([t.sync for t in trials]),
        "sync_indep": np.array([t.sync_indep for t in trials]),
        "skew": np.array([t.skew for t in trials]),
        "cpu": np.array([t.cpu_peak for t in trials]),
    }


def fmt(values, digits: int) -> str:
    values = np.asarray(values, dtype=float)
    values = values[~np.isnan(values)]
    if len(values) == 0:
        return "n/a"
    if len(values) == 1:
        return f"{values[0]:.{digits}f}"
    return mean_std(values, digits)


def print_tables(stats) -> None:
    """One table per algorithm: rows = metrics, columns = (N, B) cells."""
    rows = [
        ("Aggregate x (Mbps)", "x", 1),
        ("Link utilisation (%)", "util", 1),
        ("Queueing delay (ms)", "delay", 1),
        ("Jain's index", "jain", 3),
        ("Retransmits after warm-up, total", "retx", 0),
        ("Retransmits after warm-up, per flow", "retx_flow", 1),
        ("cwnd per flow (packets)", "cwnd_flow", 1),
        ("σ_W / mean summed cwnd", "sigma", 3),
        ("Synchronization (fraction cutting together)", "sync", 3),
        ("Synchronization if independent", "sync_indep", 3),
        ("Start-up skew (s)", "skew", 2),
        ("Busiest CPU core in the window (%)", "cpu", 1),
    ]
    for algo in ALGORITHMS:
        cells = [(k, s[algo]) for k, s in stats.items() if algo in s]
        if not cells:
            continue
        heads = [
            f"N={n}, B={b} ({max(1, round(float(b) * BDP_PKTS))} pkts)" for (n, b), _ in cells
        ]
        print(f"\n**{ALGO_STYLE[algo]['label']}**\n")
        print("| Metric | " + " | ".join(heads) + " |")
        print("|---" * (len(heads) + 1) + "|")
        for label, key, digits in rows:
            print(f"| {label} | " + " | ".join(fmt(s[key], digits) for _, s in cells) + " |")


def shade(hex_color: str, amount: float) -> str:
    """Mix toward white (amount > 0) or return the algorithm's dark step (< 0)."""
    rgb = np.array([int(hex_color[i : i + 2], 16) for i in (1, 3, 5)], dtype=float)
    rgb = rgb + (255 - rgb) * max(amount, 0)
    return "#" + "".join(f"{int(round(v)):02x}" for v in rgb)


def column_color(algo: str, column: str) -> str:
    s = COLUMN_STYLE[column]["shade"]
    return ALGO_STYLE[algo]["stacked_color"] if s < 0 else shade(ALGO_STYLE[algo]["color"], s)


def series(stats, algo: str, column: str, key: str):
    """(Ns, means, stds) of one buffer column, skipping cells not yet run."""
    ns, means, stds = [], [], []
    for n in NS:
        cell = stats.get((n, buf_for(n, column)))
        if cell is None or algo not in cell:
            continue
        v = cell[algo][key]
        v = v[~np.isnan(v)]
        if len(v) == 0:
            continue
        ns.append(n)
        means.append(v.mean())
        stds.append(v.std(ddof=1) if len(v) > 1 else 0.0)
    return np.array(ns), np.array(means), np.array(stds)


def legend_handles():
    return [
        plt.Line2D([], [], color=MUTED, linewidth=2, markersize=8, label=COLUMN_LABEL[c],
                   marker=COLUMN_STYLE[c]["marker"], linestyle=COLUMN_STYLE[c]["linestyle"])
        for c in COLUMNS
    ]


def place_end_labels(ax, labels, gap_pt: float = 10.0) -> None:
    """Write labels at the right end of lines, nudged apart so none overlap."""
    if not labels:
        return
    to_pt = 72 / ax.figure.dpi
    ys = [ax.transData.transform((x, y))[1] * to_pt for x, y, _, _ in labels]
    order = np.argsort(ys)
    placed = list(ys)
    for prev, cur in zip(order, order[1:]):  # push each label up past the one below
        placed[cur] = max(placed[cur], placed[prev] + gap_pt)
    shift = (np.mean(placed) - np.mean(ys))  # recentre the group on the lines
    for (x, y, text, color), y0, y1 in zip(labels, ys, placed):
        ax.annotate(text, (x, y), xytext=(8, y1 - shift - y0), textcoords="offset points",
                    va="center", color=color, fontsize=8)


def plot_vs_n(stats, key: str, ylabel: str, title: str, path, ylim=None, log=False,
              reference=False) -> None:
    """One panel per algorithm, one line per buffer column, x = N (log scale)."""
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.8), layout="constrained", sharey=True)
    end_labels = {ax: [] for ax in axes}  # (x, y, text, color) at each line's right end
    for ax, algo in zip(axes, ALGORITHMS):
        for column in COLUMNS:
            ns, mean, std = series(stats, algo, column, key)
            if len(ns) == 0:
                continue
            style = COLUMN_STYLE[column]
            color = column_color(algo, column)
            ax.errorbar(ns, mean, yerr=std, color=color, linewidth=2, markersize=8,
                        marker=style["marker"], linestyle=style["linestyle"], capsize=3,
                        markeredgecolor="white", markeredgewidth=1.5, ecolor=color)
            end_labels[ax].append((ns[-1], mean[-1], COLUMN_LABEL[column].removeprefix("B = "), INK))
        if reference:
            # 1/sqrt(N), anchored at the smallest-N point of the 1 BDP line
            ns, mean, _ = series(stats, algo, "1", key)
            if len(ns):
                xs = np.array(NS, dtype=float)
                ax.plot(xs, mean[0] * np.sqrt(ns[0] / xs), color=MUTED, linewidth=1,
                        linestyle=(0, (4, 3)), zorder=0)
                end_labels[ax].append((xs[-1], mean[0] * np.sqrt(ns[0] / xs[-1]), "1/√N", MUTED))
        ax.set_xscale("log", base=2)
        ax.set_xticks(NS, [str(n) for n in NS])
        ax.minorticks_off()
        ax.set_xlim(0.8, 110)
        if log:
            ax.set_yscale("log")
        if ylim:
            ax.set_ylim(*ylim)
        ax.set_xlabel("Number of senders N")
        ax.set_title(ALGO_STYLE[algo]["label"], color=INK, loc="left")
        style_axes(ax)
    axes[0].set_ylabel(ylabel)
    handles = legend_handles()
    if reference:
        handles.append(plt.Line2D([], [], color=MUTED, linewidth=1, linestyle=(0, (4, 3)),
                                  label="1/√N (desynchronized model)"))
    fig.legend(handles=handles, ncol=len(handles), **LEGEND_BELOW)
    fig.suptitle(f"E6: {title} (mean ± std over trials, C = {LINK_MBPS} Mbps)", color=INK)
    fig.get_layout_engine().set(rect=(0, 0.08, 1, 0.92))
    fig.canvas.draw()  # fix the layout so data -> pixel positions are final
    for ax, labels in end_labels.items():
        place_end_labels(ax, labels)
    fig.savefig(path, dpi=150)
    plt.close(fig)


def plot_traces(trials_by_cell, path, flows: int = 8, span_s: float = 10.0) -> bool:
    """cwnd of the first `flows` Reno senders at N = 16, one strip each, same time axis.

    Cuts that line up vertically across strips mean the flows are synchronized.
    Returns False if no Reno N = 16 cell has been run yet.
    """
    for buf in (buf_for(16, "sqrt"), "1", "4"):
        trials = trials_by_cell.get((16, buf), {}).get("reno")
        if trials:
            break
    else:
        return False
    tr = trials[0]
    start = min(10.0, max(0.0, tr.cwnd_t[-1] - span_s))
    view = (tr.cwnd_t >= start) & (tr.cwnd_t <= start + span_s)
    t = tr.cwnd_t[view]
    k = min(flows, tr.cwnd.shape[0])

    fig, axes = plt.subplots(k, 1, figsize=(10, 1.0 * k + 1.2), sharex=True,
                             layout="constrained")
    color = ALGO_STYLE["reno"]["color"]
    for i, ax in enumerate(np.atleast_1d(axes)):
        c = tr.cwnd[i, view]
        ax.plot(t, c, color=color, linewidth=1.5)
        cuts = np.flatnonzero(c[1:] < CUT * c[:-1]) + 1
        ax.plot(t[cuts], c[cuts], linestyle="none", marker="v", markersize=5,
                color=ALGO_STYLE["reno"]["stacked_color"])
        ax.set_ylabel(f"snd{i}", rotation=0, ha="right", va="center", color=INK)
        ax.set_ylim(0, None)
        ax.tick_params(axis="y", labelsize=7)
        style_axes(ax)
        ax.grid(axis="x", color=GRID, linewidth=0.8)
    np.atleast_1d(axes)[-1].set_xlabel("Time since warm-up ended (s)")
    fig.suptitle(
        f"E6: Reno cwnd (packets) of {k} of 16 senders, B = {buf} BDP, trial 1 "
        "(▼ = cut > 20 %)",
        color=INK,
    )
    fig.savefig(path, dpi=150)
    plt.close(fig)
    return True


def main() -> None:
    trials_by_cell = {}
    for n in NS:
        for column in COLUMNS:
            buf = buf_for(n, column)
            if (n, buf) in trials_by_cell:
                continue  # N = 1: the BDP/sqrt(N) column is the 1 BDP cell
            name = cell_name(n, buf)
            trials = load_cell(name, n, ALGORITHMS, TRIALS)
            if trials is None:
                print(f"Skipping N = {n}, B = {buf} BDP: no data in {E6_DIR} yet")
            else:
                trials_by_cell[(n, buf)] = {a: t for a, t in trials.items() if t}

    # The pilot is BBR, or CUBIC on a kernel without BBR
    pilot_algos = [a for a in ALGORITHMS if (E6_DIR / f"e6_pilot_{a}_t1_snd0.json").exists()]
    pilot = load_cell("e6_pilot", 64, pilot_algos[:1], [1]) if pilot_algos else None
    if pilot and pilot[pilot_algos[0]]:
        p = pilot[pilot_algos[0]][0]
        verdict = "PASS" if p.cpu_peak < CPU_LIMIT else "FAIL - drop C to 35 Mbps"
        print(
            f"Pilot (N = 64, B = 0.125 BDP, {ALGO_STYLE[pilot_algos[0]]['label']}): busiest core {p.cpu_peak:.0f}% "
            f"({verdict}), aggregate {p.x.sum():.1f} Mbps, start-up skew {p.skew:.2f} s"
        )
        if p.skew > SKEW_LIMIT:
            print("WARNING: pilot start-up skew above 1 s - consider starting senders "
                  "from one sh loop")

    if not trials_by_cell:
        raise SystemExit("No E6 data found; run the e6_n*_b*.mn scripts first.")

    stats = {
        cell: {a: summarize(t) for a, t in by_algo.items()}
        for cell, by_algo in trials_by_cell.items()
    }

    PLOTS_DIR.mkdir(exist_ok=True)
    written = []
    for key, ylabel, title, name, kw in [
        ("util", "Link utilisation (%)", "link utilisation vs. N", "e6_util.png",
         dict(ylim=(0, 105))),
        ("delay", "Queueing delay (ms)", "queueing delay vs. N", "e6_delay.png",
         dict(ylim=(0, None))),
        ("jain", "Jain's index", "fairness across the N flows", "e6_jain.png",
         dict(ylim=(0, 1.05))),
        ("sigma", "σ_W / mean summed cwnd", "spread of the summed cwnd", "e6_sigma.png",
         dict(log=True, reference=True)),
    ]:
        plot_vs_n(stats, key, ylabel, title, PLOTS_DIR / name, **kw)
        written.append(name)
    if plot_traces(trials_by_cell, PLOTS_DIR / "e6_cwnd_traces.png"):
        written.append("e6_cwnd_traces.png")

    print_tables(stats)

    for (n, buf), by_algo in stats.items():
        for algo, s in by_algo.items():
            for i, (peak, skew) in enumerate(zip(s["cpu"], s["skew"]), start=1):
                if peak >= CPU_LIMIT:
                    print(f"WARNING: N = {n}, B = {buf} BDP, {algo} t{i}: a core reached "
                          f"{peak:.0f}% - lower --bw and rerun")
                if skew > SKEW_LIMIT:
                    print(f"WARNING: N = {n}, B = {buf} BDP, {algo} t{i}: senders started "
                          f"{skew:.1f} s apart - consider starting them from one sh loop")
    print("\nWrote " + ", ".join(str(PLOTS_DIR / w) for w in written))


if __name__ == "__main__":
    main()
