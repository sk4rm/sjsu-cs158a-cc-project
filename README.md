## E3

Two flows running the same algorithm share the bottleneck, but `snd1`'s
path has 4× the propagation delay of `snd0`'s. The question is how unevenly
each algorithm splits the link between them (RTT unfairness).

### How to run

In the project root (same level as this readme), run:

```bash 
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --delay1 40ms --buf 1
```

Then, in mininet, run:

```bash
mininet> source project-cc/scripts/e3.mn
```

This runs all 10 trials (Reno and CUBIC, 5 each) and writes the raw data to `project-cc/data/e3/`.

When it finishes, `exit` Mininet and regenerate the table and plots (`project-cc/plots/e3_throughput.png`, `project-cc/plots/e3_jain.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib
python3 project-cc/scripts/analyze_e3.py
```

### Setup

- Bottleneck C = 50 Mbps with B = 1 BDP of `snd0`'s path = 83 packets.
- `snd0`: d = 10 ms, so RTT_min = 20 ms (`ping`: 20.2 ms).
  `snd1`: d1 = 40 ms, so RTT_min = 80 ms (lowest `minrtt` in the `ss`
  samples: 80.0 ms; the same measure gives 20.0 ms for `snd0`).
- Both flows use the same algorithm, start within a few milliseconds of
  each other, and run for 60 s. Each algorithm has 5 trials.
- Steady-state values skip the first 5 s (slow start). Throughput comes from
  the iperf3 logs, and RTT and cwnd are averages of the `ss` samples. Every
  number is the mean ± standard deviation over the 5 trials.
- CPU was not monitored during the recorded runs, so the same load (both
  flows plus both samplers, CUBIC then Reno) was rerun afterwards while
  sampling every core's utilisation. No core went above 19%, so the
  emulator was not CPU-bound. The recorded data
  agrees: every trial filled the link (x_0 + x_1 ≈ 48 Mbps), and RTTs varied
  by only ±0.2 ms across trials.

### Results

| Metric | Reno | CUBIC |
|---|---|---|
| x_0, 20 ms path (Mbps) | 35.0 ± 1.8 | 28.7 ± 1.8 |
| x_1, 80 ms path (Mbps) | 12.8 ± 1.8 | 19.3 ± 1.7 |
| RTT_0 (ms) | 30.9 ± 0.2 | 34.4 ± 0.2 |
| RTT_1 (ms) | 91.0 ± 0.2 | 94.4 ± 0.2 |
| cwnd_0 (packets) | 93.7 ± 4.1 | 85.2 ± 5.0 |
| cwnd_1 (packets) | 100.0 ± 14.1 | 156.1 ± 14.7 |
| Retransmits after 5 s, snd0 | 60.6 ± 7.3 | 40.8 ± 2.5 |
| Retransmits after 5 s, snd1 | 11.6 ± 1.5 | 13.8 ± 1.5 |
| x_0 / x_1 | 2.80 ± 0.59 | 1.50 ± 0.22 |
| RTT_1 / RTT_0 | 2.95 ± 0.02 | 2.75 ± 0.01 |
| (RTT_1 / RTT_0)² | 8.68 ± 0.09 | 7.55 ± 0.06 |
| Jain's index (whole run) | 0.822 ± 0.048 | 0.960 ± 0.025 |

![E3 throughput per flow and throughput ratio vs. RTT models](project-cc/plots/e3_throughput.png)

![E3 Jain's fairness index over a sliding 5 s window](project-cc/plots/e3_jain.png)

### Analysis

In both cases x_0 + x_1 is about 48 Mbps, which maximizes the available data
bandwidth since the other 2 Mbps were used for header data. The algorithms
differ in how they divide the link, not in how much of it they use.

The measured RTT ratio is about 3 instead of the configured 4. Both flows
wait in the same bottleneck queue, so the queue adds the same delay to both RTTs.
For Reno that is about 11 ms (RTT_0 − 20 ≈ RTT_1 − 80 ≈ 11 ms), and for CUBIC
it's about 14 ms. Adding the same amount to both RTTs shrinks their ratio. CUBIC
keeps the queue fuller because it cuts cwnd to 70% after a loss, while Reno
cuts to 50% and drains more of the queue each time.

Each flow's throughput is cwnd / RTT, so the split is

x_0 / x_1 = (cwnd_0 / cwnd_1) × (RTT_1 / RTT_0).

This identity matches the measurements for both algorithms: Reno gives
2.95 × 93.7 / 100.0 ≈ 2.8, and CUBIC gives 2.75 × 85.2 / 156.1 ≈ 1.5. The
two algorithms differ in the cwnd ratio.

The graphs also show that the 1/RTT model fits Reno better than 1/RTT².
The two Reno flows hold almost the same window (94 vs. 100 packets),
so throughput is inversely proportional to RTT. The 1/RTT² model assumes
the flows lose packets at the same moments. Reno adds one packet per RTT,
so between shared losses the 20 ms flow's window would grow to about 3× the 80 ms flow's, and dividing by
RTT again would square the ratio. That assumption does not hold here. After
slow start, `snd0` retransmitted about 5× as many packets as `snd1` (60.6 vs.
11.6), or about twice as many per packet sent. Because `snd0` grows faster,
it is usually the flow that overflows the drop-tail queue, so it takes most
of the drops. Being cut more often cancels its faster growth and leaves the
two windows similar. That puts the flows much closer to the equal-loss-rate
case behind the 1/RTT (Mathis) model than to the shared-loss case behind
1/RTT².

CUBIC is fairer than either model predicts. Both models assume Reno-style
growth of one packet per RTT. CUBIC's window
instead follows a function of time since the last loss, so the 80 ms flow
regains window just as fast, in seconds, as the 20 ms flow. On top of that,
`snd0` is cut about 3× as often (40.8 vs. 13.8 retransmits), so it rarely
climbs far up its curve, while `snd1` keeps climbing. `snd1` ends up with
a 1.8× larger window, which offsets most of its 2.75× RTT disadvantage and
gives a 1.5:1 split.

In Jain's index plot, both algorithms start unfair (J ≈ 0.73).
In slow start each flow doubles its window every RTT, so `snd0` doubles 4× as
often and takes the link first. CUBIC converges to J ≈ 0.97 (about a 1.5:1
split) by about 20 s and stays there. Reno briefly reaches J ≈ 0.89 around
16 s, then settles near J ≈ 0.8 for the rest of the run, consistent with its
2.8:1 split. Reno does not converge to equal sharing; its steady state is
unequal.

Across all trials, Reno's throughput ratio varies much more between trials
than CUBIC's (± 0.59 vs. ± 0.22), and its Jain's index band is wider. A
single Reno trial could show a ratio anywhere from about 2.2 to 3.4, which
is why the handout requires multiple runs and averaging the results.
