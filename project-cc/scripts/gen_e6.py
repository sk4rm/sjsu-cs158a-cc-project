"""
Generate the E6 Mininet scripts (N senders of one algorithm, sweeping N and B).

Writing 64 hosts x 15 trials by hand isn't practical, so this writes one
``e6_n<N>_b<buf>.mn`` per grid cell, plus the CPU pilot ``e6_pilot.mn``
(N = 64, --buf 0.125, one BBR trial). The layout follows the E2/E3 scripts:

    modprobe tcp_bbr, mkdir, start cpumon.py, then per trial:
        rm old files, start N samplers (one per sender namespace),
        start senders 0..N-2 in the background, run sender N-1 in the
        foreground so the CLI waits, then sleep 12 s.

Raw files: data/e6/e6_n<N>_b<buf>_<alg>_t<k>_snd<i>.json and ..._snd<i>_ss.txt,
and one data/e6/e6_n<N>_b<buf>_cpu.csv per cell.

Usage (from the repo root):
    python3 project-cc/scripts/gen_e6.py [--interval 0.1] [--trials 5]
        [--algos reno,cubic,bbr] [--pilot-algo bbr] [--out-dir DIR]

On a kernel without BBR (e.g. Docker Desktop's), generate the scripts with
--algos reno,cubic --pilot-algo cubic --out-dir /tmp/e6mn instead of
overwriting the committed ones.

Rerun with --interval 0.2 if the pilot shows a busy core at N = 64. The
scripts don't depend on --bw: --buf is in BDP units, so dropping C to 35 Mbps
only changes the dumbbell.py command line (and the analysis LINK_MBPS).
"""

import argparse
import math
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
DATA = "project-cc/data/e6"  # paths in .mn files are relative to the repo root

ALGORITHMS = ["reno", "cubic", "bbr"]
TRIAL_S = 60
GAP_S = 12

# (N, --buf) grid cells. B = BDP/sqrt(N) at N = 1 equals B = 1 BDP, so it is skipped.
GRID = [
    (1, "1"),
    (1, "4"),
    (4, "0.5"),
    (4, "1"),
    (4, "4"),
    (16, "0.25"),
    (16, "1"),
    (16, "4"),
    (64, "0.125"),
    (64, "1"),
    (64, "4"),
]


def sampler_timeout(n: int) -> int:
    """Seconds each sampler runs: the 60 s test, plus slack for CLI start-up skew."""
    return TRIAL_S + 10 + math.ceil(n / 8)


def trial_lines(name: str, n: int, algo: str, trial: int, interval: float) -> list[str]:
    stem = f"{DATA}/{name}_{algo}_t{trial}"
    lines = [f"sh rm -f {stem}_*"]
    for i in range(n):
        lines.append(
            f"snd{i} timeout {sampler_timeout(n)} sh -c 'while :; do date +%s.%N; "
            f"ss -tin dst 10.0.0.{101 + i}:5201; sleep {interval}; done' "
            f"> {stem}_snd{i}_ss.txt &"
        )
    for i in range(n):
        iperf = (
            f"snd{i} iperf3 -c 10.0.0.{101 + i} -C {algo} -t {TRIAL_S} -i 0.5 -J "
            f"--logfile {stem}_snd{i}.json"
        )
        lines.append(iperf if i == n - 1 else iperf + " &")
    lines.append(f"snd0 sleep {GAP_S}")
    return lines


def script(name: str, n: int, algos: list[str], trials: int, interval: float) -> str:
    runs = len(algos) * trials
    # Each CLI line takes a moment at N = 64, so allow ~0.1 s per launched command.
    per_trial = TRIAL_S + GAP_S + 8 + 0.1 * 2 * n
    duration = math.ceil(runs * per_trial)
    lines = [
        "sh modprobe tcp_bbr",
        f"sh mkdir -p {DATA}",
        f"sh python3 project-cc/scripts/cpumon.py --out {DATA}/{name}_cpu.csv "
        f"--duration {duration} &",
    ]
    for algo in algos:
        for trial in range(1, trials + 1):
            lines += trial_lines(name, n, algo, trial, interval)
    lines.append("sh pkill -f cpumon.py")
    return "\n".join(lines) + "\n"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    p.add_argument("--interval", type=float, default=0.1, help="ss sampler period (s)")
    p.add_argument("--trials", type=int, default=5, help="trials per algorithm")
    p.add_argument("--algos", default=",".join(ALGORITHMS),
                   help="comma-separated algorithms per cell (default reno,cubic,bbr)")
    p.add_argument("--pilot-algo", default="bbr", help="algorithm of the CPU pilot")
    p.add_argument("--out-dir", type=Path, default=SCRIPTS_DIR,
                   help="where to write the .mn files (default: this directory)")
    a = p.parse_args()
    algos = a.algos.split(",")
    a.out_dir.mkdir(parents=True, exist_ok=True)

    written = []
    for n, buf in GRID:
        name = f"e6_n{n}_b{buf}"
        path = a.out_dir / f"{name}.mn"
        path.write_text(script(name, n, algos, a.trials, a.interval))
        written.append(path)

    pilot = a.out_dir / "e6_pilot.mn"
    pilot.write_text(script("e6_pilot", 64, [a.pilot_algo], 1, a.interval))
    written.append(pilot)

    for path in written:
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
