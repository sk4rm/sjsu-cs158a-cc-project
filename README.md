# cc-project

**Group 8:** Zi Hong Teoh, Ellen Moon, Paul Lewis Marcos

## Table of contents

- [Environment](#environment)
- [Validation](#validation)
- [E1. Single flow, cwnd(t)](#e1)
- [E2. Vary B / BDP](#e2)
- [E3. Two flows, same algorithm, different RTTs](#e3)
- [E4. BBR vs CUBIC](#e4)
- [E5. Random (non-congestion) loss](#e5)
- [E6. Your own experiment](#e6)

## Environment

## Validation

## E1

A single flow with a `--buf` of 1, executed for each algorithm. The question
is how cwnd changes depending on the algorithm.

### How to run

In the project root (same level as this readme), run:

```bash 
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --buf 1
```

Then, in mininet, run:

```bash
mininet> source project-cc/scripts/e1.mn
```

This runs all 15 trials (Reno, CUBIC, and BBR, 5 each) and writes the raw data to `project-cc/data/e1/`.

When it finishes, `exit` Mininet and regenerate the table and plot (`project-cc/plots/e1_cwnd.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib
python3 project-cc/scripts/analyze_e1.py
```

### Setup

- Bottleneck C = 50 Mbps with B = 1 BDP of `snd0`'s path = 83 packets.
- Each trial runs for 60 s, and each algorithm runs 5 trials, totaling 15 trials.
- Steady-state values skip the first 5 s (slow start). Throughput comes from
  the iperf3 logs, and RTT and cwnd are averages of the `ss` samples. Every
  number is the mean ± standard deviation over the 5 trials.
- CPU was monitored with `top` during the run. CPU usage never went past
  10%, indicating that the results correctly reflected TCP.

### Results

| Metric | Reno | CUBIC | BBR |
|---|---|---|---|
| RTT (ms) | 30.9 ± 0.1 | 34.7 ± 0.3 | 28.1 ± 0.8 |
| cwnd (packets) | 128.1 ± 0.6 | 144.2 ± 1.3 | 181.4 ± 0.2 |
| Retransmits after 5 s | 74.6 ± 30.1 | 39.4 ± 7.3 | 53.6 ± 81.0 |

![E1 cwnd over time for all three algorithms](project-cc/plots/e1_cwnd.png)

### Analysis

RTT is similar for all three algorithms. Mean cwnd is lowest in Reno and highest in
BBR. This is a byproduct of the algorithms' controls: Reno increases its cwnd after
loss more cautiously, while Cubic is more aggressive, and BBR ignores loss entirely.

BBR's ignorance of loss is also what drives its relatively high retransmission rate
(53.6 ± 81.0), including the incredibly high standard deviation. Since BBR does not respond to
frequent retransmissions, it does not adjust its cwnd to lower loss. Reno has a
similarly high retransmission rate (74.6 ± 30.1), because it raises its cwnd at a constant rate
after the end of slow-start. Therefore, it will continuously raise its cwnd until
loss occurs. In contrast, CUBIC has a much lower retransmission rate (39.4 ± 7.3), since
it slows down its cwnd increase upon approaching `W_max`.

The plot aligns with the models. Reno shows an AIMD sawtooth: the cwnd increases linearly
to about 160, after which loss occurs, and it halves to about 80. This repeats until
about 25 s into the run, after which the sawtooth becomes slightly less pronounced
for a time, reflecting variation among the trials. CUBIC shows a much less drastic
sawtooth, demonstrating the drop to 70% of the cwnd on loss. Because of the more
aggressive cwnd increase and the less aggressive cwnd drop after loss, the cwnd
mean is higher than in Reno, at about 150 for most of the run. BBR shows 
the highest mean cwnd, with a drastic drop every 10 seconds due to ProbeRTT. 
ProbeBW raises the cwnd after each drop to over 175, and keeps it there, 
reflecting a consistent bandwidth. 

## E2

A single flow with a varying bottleneck buffer (0.1, 1, and 4 BDP), executed for each algorithm. 
The question is how queuing delay changes depending on the algorithm and bottleneck buffer size.

### How to run

Each buffer size needs its own Mininet run, because `--buf` is a
`dumbbell.py` option. In the project root, for each `<buf>` in `0.1`, `1`,
`4`:

```bash
sudo python3 project-cc/dumbbell.py --bw 35 --delay 10ms --buf <buf>
```

Then, in Mininet:

```bash
mininet> source project-cc/scripts/e2_b<buf>.mn
```

Each script:

- loads the `tcp_bbr` kernel module (it isn't loaded by default)
- runs 5 trials and writes the raw data to `project-cc/data/e2/`
- records every core's CPU utilisation to `e2_b<buf>_cpu.csv` with
  `project-cc/scripts/cpumon.py`

Each script takes about 15 minutes. `exit` Mininet before starting the next
buffer size.

If a run is interrupted, clean up with:

```bash
sudo mn -c
```

```bash
sudo pkill iperf3; sudo pkill -f cpumon.py
```

Then regenerate the table and plots (`project-cc/plots/e2_delay.png`,
`project-cc/plots/e2_cwnd.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib
python3 project-cc/scripts/analyze_e2.py
```

### Setup

- Bottleneck C = 35 Mbps. RTT_min = 20 ms and BDP = 58 packets. 
  B = 0.1, 1 and 4 BDP = 6, 58 and 223 packets.
- C was reduced to 35, from the usual 50, due to issues with CPU exhaustion.
- Each trial runs for 60 s, and each algorithm runs 5 trials, totaling 15 trials
  per script, and 45 trials across all 3 scripts.
- Steady-state values skip the first 5 s, as in E1. Every number is the
  mean ± standard deviation over the 5 trials.
- CPU: `cpumon.py` samples `/proc/stat` every 0.5 s during every trial. The
  table reports the busiest single core during each trial. The busiest CPU
  core was at 62.4%, preventing CPU usage from affecting the results.

### Results

| Metric | Reno | CUBIC | BBR |
|---|---|---|---|
| x (Mbps) | 30.3 ± 4.4 | 31.1 ± 3.4 | 32.6 ± 0.2 |
| Link utilisation (%) | 86.7 ± 12.6 | 88.8 ± 9.6 | 93.1 ± 0.7 |
| Queueing delay (ms) | 23.4 ± 25.8 | 27.3 ± 29.4 | 4.9 ± 2.9 |
| RTT (ms) | 43.4 ± 25.8 | 47.3 ± 29.4 | 24.9 ± 2.9 |
| cwnd (packets) | 120.1 ± 79.7 | 132.9 ± 88.7 | 124.0 ± 5.4 |
| Retransmits after 5 s | 150.3 ± 149.0 | 131.5 ± 145.1 | 1993.0 ± 2914.1 |
| Busiest CPU core during trial (%) | 42.3 ± 4.7 | 46.8 ± 15.6 | 41.9 ± 5.3 |

![E2 queuing delay for each BDP](project-cc/plots/e2_delay.png)

![E2 cwnd over time for each BDP](project-cc/plots/e2_cwnd.png)

### Analysis

All three algorithms have a steady-state throughput near 35 Mbps, indicating nearly
full usage of the available bandwidth. This is reflected in the 86%+ link
utilization in all the algorithms. However, the queuing delay demonstrates
BBR's effectiveness in maintaining a small queue: its delay averages at
about 4.9 ms, in contrast with Reno's 23.4 ms and CUBIC's 27.3 ms. The
RTT is similarly much lower in BBR, being only half that of Reno and CUBIC.
Retransmissions are extraordinarily high in BBR, which is likely a consequence
of a small buffer size causing constant loss, which BBR does not
adjust for.

The measured queueing delay matches the models. C = 35 in all runs, since 
`--bw` was adjusted downward due to CPU overutilization. With BDP = 0.1,
B / C = 0.003 s, or about 3 ms. With such a low BDP, all three
algorithms have roughly this queueing delay. However, as the BDP climbs,
both loss-based algorithms experience an increase in queueing delay. At
BDP = 1, the delay for both is about 13 ms, closer to the peak B / C =
0.03 s, or about 30 ms. At BDP = 4, Reno's delay increases to about 60 ms
and CUBIC's to about 65 ms, about half of the peak B / C = 114 ms, since,
as expected, the average remains lower than the peak. This reflects the
fact that the loss-based algorithms aggressively fill their queues, as they increasingly
grow the cwnd until packets are lost. In contrast, BBR does not adjust for loss,
which can be seen in its much lower queueing delay: it never grows past 10 ms.

The link utilization also matches what is expected. At BDP = 0.1, Reno and
CUBIC idle for 20-30% of the time. In exchange, the queueing delay is low,
since the queues are not being filled up at such a low BDP. BBR still 
maintains a high 92% utilization rate. As the BDP rises, link utilization
rises with it, at the cost of rising queueing delays in Reno and CUBIC.
Therefore, there is a trade-off between queueing delay and link utilization
for loss-based algorithms, where more link usage causes queues to fill up.

The cwnd over time for each BDP reflects further on the controls of each
algorithm. At BDP = 0.1, the loss-based algorithms constantly experience
filled up queues and packet loss, forcing their cwnds to low values. BBR
ignores these losses, at the cost of high retransmission rates, with the
RTT variations causing cwnd fluctuations over time. At BDP = 1, the gap
between BBR and the loss-based algorithms narrows, and BBR's cwnd stabilizes,
as the higher BDP allows Reno and CUBIC to send more packets before the 
queue fills up. At BDP = 4, Reno and CUBIC are able to set their cwnds much
higher before they start experiencing loss, resulting in more packets sent
at the cost of a higher queueing delay. In contrast, BBR keeps its cwnd
relatively stable regardless of the BDP, at a cwnd of around 125 packets,
since it does not push its cwnd until loss. This allows it to maintain a low
queueing delay at high BDP values.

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

## E4

One BBR flow (`snd0`) competes with one CUBIC flow (`snd1`) on paths with the
same RTT, at each buffer size from E2. The question is how buffer depth
decides which algorithm wins.

### How to run

Each buffer size needs its own Mininet run, because `--buf` is a
`dumbbell.py` option. In the project root, for each `<buf>` in `0.1`, `1`,
`4`:

```bash
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --buf <buf>
```

Then, in Mininet:

```bash
mininet> source project-cc/scripts/e4_b<buf>.mn
```

Each script:

- loads the `tcp_bbr` kernel module (it isn't loaded by default)
- runs 5 trials and writes the raw data to `project-cc/data/e4/`
- records every core's CPU utilisation to `e4_b<buf>_cpu.csv` with
  `project-cc/scripts/cpumon.py`, so you don't need to watch `top`

Each script takes about 6 minutes. `exit` Mininet before starting the next
buffer size.

If a run is interrupted, clean up with:

```bash
sudo mn -c
```

```bash
sudo pkill iperf3; sudo pkill -f cpumon.py
```

Then regenerate the table and plots (`project-cc/plots/e4_share.png`,
`project-cc/plots/e4_jain.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib
python3 project-cc/scripts/analyze_e4.py
```

The script skips buffer sizes that haven't been run yet. It stops with an
error if iperf3 didn't actually use BBR or CUBIC, and it prints a warning for
any trial where one core reached 90% CPU.

### Setup

- Bottleneck C = 50 Mbps. Both flows have d = 10 ms, so RTT_min = 20 ms and
  BDP = 83 packets. B = 0.1, 1 and 4 BDP = 8, 83 and 332 packets.
- `snd0` runs `-C bbr` and `snd1` runs `-C cubic`. Both start within a few
  milliseconds of each other and run for 60 s, with 5 trials per buffer size.
- Steady-state values skip the first 5 s, as in E3. Every number is the
  mean ± standard deviation over the 5 trials.
- CPU: `cpumon.py` samples `/proc/stat` every 0.5 s during every trial. The
  table reports the busiest single core during each trial. No core went
  above 33% in any trial (12 cores), so the emulator was not CPU-bound.
- The kernel's `tcp_bbr` is BBRv1, the version in mainline Linux. It uses
  loss only to briefly hold back during recovery, not to cut its rate.

### Results

| Metric | B = 0.1 BDP | B = 1 BDP | B = 4 BDP |
|---|---|---|---|
| x_0, BBR (Mbps) | 44.9 ± 0.1 | 41.8 ± 0.1 | 19.3 ± 1.5 |
| x_1, CUBIC (Mbps) | 1.5 ± 0.0 | 5.3 ± 0.1 | 28.9 ± 1.5 |
| BBR share x_0 / (x_0 + x_1) (%) | 96.7 ± 0.1 | 88.8 ± 0.2 | 40.0 ± 3.0 |
| CUBIC share x_1 / (x_0 + x_1) (%) | 3.3 ± 0.1 | 11.2 ± 0.2 | 60.0 ± 3.0 |
| Jain's index (whole run) | 0.534 ± 0.001 | 0.624 ± 0.002 | 0.959 ± 0.021 |
| Link utilisation (x_0 + x_1) / C (%) | 92.7 ± 0.1 | 94.1 ± 0.1 | 96.4 ± 0.2 |
| RTT_0, BBR (ms) | 21.0 ± 0.0 | 35.3 ± 0.1 | 74.2 ± 1.0 |
| RTT_1, CUBIC (ms) | 26.8 ± 0.2 | 35.9 ± 0.1 | 74.0 ± 1.0 |
| cwnd_0, BBR (packets) | 155.0 ± 0.5 | 161.1 ± 0.3 | 177.5 ± 11.0 |
| cwnd_1, CUBIC (packets) | 3.7 ± 0.1 | 16.2 ± 0.3 | 187.1 ± 10.5 |
| Retransmits after 5 s, BBR | 7435.4 ± 76.6 | 1155.0 ± 47.5 | 164.6 ± 28.5 |
| Retransmits after 5 s, CUBIC | 593.2 ± 18.6 | 257.2 ± 14.6 | 154.6 ± 20.8 |
| Busiest CPU core during trial (%) | 21.9 ± 0.6 | 22.9 ± 0.9 | 25.0 ± 4.3 |

![E4 throughput share per flow and Jain's index for each buffer size](project-cc/plots/e4_share.png)

![E4 Jain's fairness index over a sliding 5 s window for each buffer size](project-cc/plots/e4_jain.png)

### Analysis

With smaller buffers, BBR dominates since it doesn't look at loss
(97% and 89% of the throughput at 0.1 and 1 BDP), whereas CUBIC cuts its cwnd
every time a packet is dropped. However, CUBIC wins when the buffer is sufficient large
such as at 4 BDP. (60% share). Jain's index reflects this and rises with buffer size,
from 0.53 (nearly 1/n: one flow has almost everything) to 0.96.

At 0.1 BDP buffer size, which is about 8 packets worth, BBR estimates bw ≈ 47 Mbps,
and its min RTT stays at 20 ms because the queue is small, hence the queue delay
is small. But because the queue is so small, BBR ends up needing to retransmit about 3.5% of its packets
(7435 retransmits). CUBIC loses even more of its packets (about 8%) in addition to cutting its cwnd every time as mentioned,
and ends up with a window of about 4 packets. At that size CUBIC behaves
like Reno, so the Mathis model applies: (1448 B / 26.8 ms) × √(3 / (2 × 0.083)) ≈ 1.8 Mbps,
close to the measured 1.5 Mbps. Utilisation is lowest here (92.7%) because BBR's
retransmissions use link capacity without counting as throughput: 3.5% of 44.9 Mbps is about
1.6 Mbps, which brings the total back to about 48 Mbps.

At 1 BDP or about 83 packets worth of buffer size, BBR's estimates stay at bw ≈ 44 Mbps and min RTT =
20 ms. CUBIC's window is still so small that the queue drains whenever BBR enters
ProbeRTT, so BBR keeps measuring the true 20 ms. BBR keeps about 130 packets
in flight, about 50 more than the 83-packet BDP, so its own packets fill more
than half of the buffer all the time. Each ProbeBW probe then overflows the rest, and
CUBIC loses about 1% of its packets and keeps cutting its window
(16 packets). CUBIC gets 11%. Both flows see the same RTT (≈ 35 ms, a 15 ms
standing queue), most of it caused by BBR.

Now with 4 BDP or 332 packets worth, the buffer is bigger than anything BBR keeps in
flight, and CUBIC can grow its window into the queue (187 packets) without
losing packets early unlike earlier runs. CUBIC's standing queue raises both flows' RTT to
74 ms, while BBR's in-flight cap is still set by its min RTT estimate.
BBR's throughput is limited by in-flight data ÷ RTT: about 123 packets
in flight × 1448 B ÷ 74 ms ≈ 19.3 Mbps, exactly x_0.

The sliding Jain plot shows how this plays out over time (BBR's state from
the `ss` samples of trials 1 and 2):

- When t < 11s: CUBIC takes over, and J falls to 0.56. BBR measured min RTT =
  20 ms before the queue filled, so its cap is 2 × bw × 20 ms. Once CUBIC
  fills the queue the real RTT is about 90 ms, so the cap allows far less
  than BBR's share. BBR's delivery rate falls, which lowers its bandwidth
  estimate (down to about 3.5 Mbps), which lowers the cap further.
- When t = 11s: BBR's 10 s min RTT estimate expires. ProbeRTT can't find a
  lower RTT because CUBIC keeps the queue full, so the estimate jumps to
  about 87 ms. The cap grows about 4×, BBR's rate climbs back, and J reaches
  0.99 by 18 s.
- When t > 11s: J swings between about 0.82 and 0.98. When a loss makes
  CUBIC drain the queue, BBR can measure a min RTT near 20 ms again (seen at
  30 s and 50 s), and its cap shrinks until that estimate expires. BBR's
  share therefore rises and falls with CUBIC's loss cycle and BBR's 10 s
  min RTT window. This is also why 4 BDP has by far the widest spread across
  trials (± 3% share, vs. ± 0.2% at the shallow buffers).

At 0.1 and 1 BDP the J curves are flat from the first window onward, so the
split is set within a few seconds and never changes.

The two regimes switch over when the buffer becomes larger than what BBR
keeps queued beyond the BDP. With `cwnd_gain` = 2 that is up to 1 BDP of
packets. While BBR's own packets can fill the buffer, CUBIC's losses come
from BBR. Once the buffer has room left over, CUBIC builds a queue that BBR
doesn't account for, and BBR's in-flight cap becomes the limit. With only
three buffer sizes, the data places the switch somewhere between 1 and
4 BDP.

## E5

A single flow with random (non-congestion) loss on the bottleneck, executed
for each algorithm at five loss rates. The question is how throughput falls
with the loss probability p, compared with the Mathis model.

### How to run

Each loss rate needs its own Mininet run, because `--loss` is a
`dumbbell.py` option. In the project root, for each `<loss>` in `0.01`,
`0.1`, `0.5`, `1`, `2` (percent, so p = loss / 100):

```bash
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --buf 1 --loss <loss>
```

Then, in Mininet:

```bash
mininet> source project-cc/scripts/e5_l<loss>.mn
```

Each script:

- loads the `tcp_bbr` kernel module (it isn't loaded by default)
- runs 15 trials (Reno, CUBIC, and BBR, 5 each) and writes the raw data to
  `project-cc/data/e5/`
- records every core's CPU utilisation to `e5_l<loss>_cpu.csv` with
  `project-cc/scripts/cpumon.py`

Each script takes about 18 minutes. `exit` Mininet before starting the next
loss rate. If a run is interrupted, clean up with `sudo mn -c`.

When all five are done, regenerate the table and plot
(`project-cc/plots/e5_throughput.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
python3 project-cc/scripts/analyze_e5.py
```

### Setup

- Bottleneck C = 50 Mbps, d = 10 ms (RTT_min = 20 ms, confirmed with `ping`:
  20.1 ms), B = 1 BDP = 83 packets (`tc` shows `netem limit 83`).
- `--loss` sets netem random loss on the s1 → s2 (data) direction only, so
  ACKs are never dropped. p = 0.0001, 0.001, 0.005, 0.01 and 0.02.
- Each trial runs for 60 s, with 5 trials per algorithm and loss rate
  (75 trials in total). Steady-state values skip the first 5 s, as in E1–E4.
  Every number is the mean ± standard deviation over the 5 trials.
- Mathis prediction: x = (MSS / RTT) · √(3 / (2p)), computed per trial with
  that trial's `mss:` (1448 B) and mean steady-state `rtt:` from the `ss`
  samples, then capped at C. The plot's Mathis curve uses Reno's mean RTT.
- Run on a Multipass VM (Ubuntu 26.04.1, kernel 7.0.0-43-generic, 2 vCPUs,
  4 GB RAM). CPU: `cpumon.py` sampled every core every 0.5 s. The busiest
  core never went above 64% in any trial, so the emulator was not CPU-bound.
  It is higher than in E4 because this VM has 2 cores instead of 12.

### Results

**Reno**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| Throughput x (Mbps) | 44.76 ± 1.11 | 22.74 ± 0.99 | 9.62 ± 0.19 | 6.75 ± 0.39 | 4.46 ± 0.19 |
| Utilisation x / C (%) | 89.5 ± 2.2 | 45.5 ± 2.0 | 19.2 ± 0.4 | 13.5 ± 0.8 | 8.9 ± 0.4 |
| RTT (ms) | 26.6 ± 1.0 | 20.5 ± 0.2 | 20.9 ± 0.0 | 21.2 ± 0.1 | 21.9 ± 0.1 |
| Mathis prediction, capped at C (Mbps) | 50.00 ± 0.00 | 21.86 ± 0.20 | 9.62 ± 0.01 | 6.70 ± 0.02 | 4.59 ± 0.02 |
| Measured / Mathis | 0.90 ± 0.02 | 1.04 ± 0.06 | 1.00 ± 0.02 | 1.01 ± 0.06 | 0.97 ± 0.04 |
| Retransmits after 5 s | 39.6 ± 2.3 | 107.8 ± 4.6 | 235.4 ± 4.3 | 324.0 ± 8.1 | 447.0 ± 8.1 |
| Busiest CPU core during trial (%) | 43.8 ± 2.4 | 50.5 ± 7.4 | 47.6 ± 9.7 | 48.7 ± 10.8 | 41.3 ± 2.4 |

**CUBIC**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| Throughput x (Mbps) | 47.17 ± 0.24 | 21.01 ± 1.03 | 8.86 ± 0.36 | 6.04 ± 0.23 | 3.79 ± 0.17 |
| Utilisation x / C (%) | 94.3 ± 0.5 | 42.0 ± 2.1 | 17.7 ± 0.7 | 12.1 ± 0.5 | 7.6 ± 0.3 |
| RTT (ms) | 29.5 ± 0.5 | 20.4 ± 0.0 | 20.8 ± 0.0 | 21.3 ± 0.1 | 22.2 ± 0.2 |
| Mathis prediction, capped at C (Mbps) | 48.16 ± 0.85 | 22.03 ± 0.01 | 9.63 ± 0.02 | 6.65 ± 0.03 | 4.52 ± 0.05 |
| Measured / Mathis | 0.98 ± 0.02 | 0.95 ± 0.05 | 0.92 ± 0.04 | 0.91 ± 0.03 | 0.84 ± 0.03 |
| Retransmits after 5 s | 27.4 ± 5.9 | 104.4 ± 5.4 | 209.6 ± 3.4 | 278.2 ± 7.9 | 366.4 ± 8.3 |
| Busiest CPU core during trial (%) | 45.9 ± 4.2 | 42.8 ± 0.9 | 39.7 ± 3.1 | 42.2 ± 4.5 | 39.5 ± 1.5 |

**BBR**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| Throughput x (Mbps) | 46.81 ± 0.05 | 46.90 ± 0.15 | 46.88 ± 0.10 | 46.69 ± 0.08 | 46.22 ± 0.07 |
| Utilisation x / C (%) | 93.6 ± 0.1 | 93.8 ± 0.3 | 93.8 ± 0.2 | 93.4 ± 0.2 | 92.4 ± 0.1 |
| RTT (ms) | 23.6 ± 0.1 | 23.6 ± 0.0 | 23.1 ± 0.1 | 22.5 ± 0.0 | 21.9 ± 0.0 |
| Mathis prediction, capped at C (Mbps) | 50.00 ± 0.00 | 19.03 ± 0.04 | 8.70 ± 0.03 | 6.31 ± 0.01 | 4.58 ± 0.01 |
| Measured / Mathis | 0.94 ± 0.00 | 2.46 ± 0.01 | 5.39 ± 0.03 | 7.40 ± 0.02 | 10.09 ± 0.03 |
| Retransmits after 5 s | 21.6 ± 5.4 | 216.8 ± 23.1 | 1120.6 ± 33.6 | 2231.2 ± 19.3 | 4430.2 ± 59.8 |
| Busiest CPU core during trial (%) | 48.1 ± 3.6 | 44.0 ± 1.1 | 52.0 ± 8.2 | 49.9 ± 10.9 | 42.9 ± 1.3 |

![E5 throughput vs. random loss probability on log-log axes, with the Mathis curve](project-cc/plots/e5_throughput.png)

### Analysis

As p increases, the throughput of the loss-based algorithms drops sharply,
while BBR stays near full link utilization. At p = 0.02, Reno and CUBIC
only use 8.9% and 7.6% of the link, whereas BBR still uses 92.4%. This is
because Reno and CUBIC treat every lost packet as a sign of congestion and
cut their cwnd, even though the losses here are random and the link is
otherwise empty. In contrast, BBR does not look at loss, so random loss
barely affects it.

The plot aligns with the Mathis model, especially for Reno. For
p ≥ 0.001, Reno's throughput is within 4% of the prediction (measured /
Mathis = 0.97 to 1.04), and on the log–log plot it falls with the model's
slope of −1/2: each 10× increase in p cuts throughput by about √10 ≈ 3.2×
(22.7 Mbps at p = 0.001 vs. 6.75 Mbps at p = 0.01). The model fits because
its assumptions hold here. Losses are independent and random, Reno halves its
cwnd on each loss and adds one packet per RTT, and the RTT barely changes
(20.5 to 21.9 ms). The RTT stays close to RTT_min because Reno's cwnd
(8 to 40 packets) is below the 83-packet BDP, so the queue stays nearly
empty. The retransmissions confirm this: for p ≥ 0.001, Reno's and CUBIC's
retransmissions are within a few percent of p × the packets sent (e.g.
324 for Reno at p = 0.01, vs. 0.01 × 32,000 ≈ 320), so all of their losses
come from the random loss and none from a full buffer.

At p = 0.0001, Mathis predicts about 71 Mbps, which is more than the link
can carry, so the prediction is capped at C = 50 Mbps. Here the link, not
loss, limits throughput. Reno reaches 89.5% utilization, lower than CUBIC's
94.3% and BBR's 93.6%, because it also fills the buffer. This is reflected
in its higher RTT (26.6 ms) and retransmissions (39.6), about twice the ~21
that random loss alone would cause. After each loss, Reno needs about 80 RTTs
(≈ 2 s) to grow its cwnd back by one BDP, but a random loss arrives about
every 2 to 3 s, so its cwnd often drops again before the link is full.

CUBIC behaves similarly to Reno, but falls further below the Mathis
prediction as p increases (0.98 of the prediction at p = 0.0001, down to
0.84 at p = 0.02). Mathis is a model of Reno's AIMD (+1 packet per RTT,
halve on loss). With a 20 ms RTT and such small windows, CUBIC runs in its
Reno-friendly region, which is designed to match Reno's average throughput,
so it lands near the same curve. The gap at high p is likely caused by
retransmission timeouts, which the Mathis model ignores. At p = 0.02,
CUBIC's cwnd is only about 7 packets (Reno's is about 8). With so few
packets in flight, a loss often isn't followed by the three duplicate ACKs
needed for fast retransmit, so the sender has to wait for a timeout
(at least 200 ms in Linux). CUBIC's slightly smaller window makes this
happen more often than in Reno. We did not count timeouts directly, so this
explanation is based on the window sizes.

BBR is almost completely unaffected by random loss: its throughput is
46.8 Mbps at p = 0.0001 and still 46.2 Mbps at p = 0.02, about 10× the Mathis
prediction. BBR sets its sending rate from its estimates of the bottleneck
bandwidth and min RTT, and random loss changes neither of them much. Its
retransmissions are almost exactly p × the packets sent at every loss rate.
For example, at p = 0.02 BBR sends about 219,000 packets after slow start,
and 0.02 × 219,000 ≈ 4,390, close to the 4,430 measured. This means all of
BBR's retransmissions come from the random loss, and none from overflowing
the buffer. The small drop in throughput at p = 0.02 is the cost of those
retransmissions: 2% of the packets have to be sent twice, so throughput is
about 2% lower than at p = 0.0001 (46.9 × 0.98 ≈ 46.0 Mbps). BBR's RTT of
22 to 24 ms also shows that it keeps only a small queue (about 2 to 4 ms, or
8 to 15 packets) from its ProbeBW gain cycling, far from a full 83-packet
buffer.

Overall, this shows the main weakness of loss-based congestion control:
Reno and CUBIC cannot tell random loss apart from congestion, so they
underuse a link that has plenty of capacity. BBR does not rely on loss as a
signal, so it keeps the link full.

## E6
