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
- [E6. Many senders and BDP/√N buffers](#e6)

## Environment

The experiments were run by different group members on four Linux machines.
Every machine used iperf 3.20, Mininet with Open vSwitch, and the kernel's
built-in Reno and CUBIC plus the `tcp_bbr` module (BBRv1). The kernel strings
below come from the `system_info` field that iperf3 writes into every JSON log.

| Experiments | Platform | Kernel | Arch | CPU cores |
|---|---|---|---|---|
| E1, E2 | WSL2 on a Windows PC | 6.18.33.2-microsoft-standard-WSL2 | x86_64 | TODO |
| E3, E4 | WSL2 on a second Windows PC | 6.18.33.2-microsoft-standard-WSL2 | x86_64 | 12 |
| E5 | Ubuntu VM (TODO: hypervisor) | 7.0.0-43-generic | x86_64 | TODO |
| E6 | Ubuntu 26.04 VM in UTM on a MacBook, 3 GB RAM | 7.0.0-44-generic | arm64 | 4 vCPUs |

Notes:

- Because the machines differ, absolute numbers are only compared within an
  experiment. The payload ceiling is the same everywhere: at C = 50 Mbps a
  1514 B frame carries 1448 B of payload, so at most 50 × 1448 / 1514 =
  47.8 Mbps (95.6% of C) reaches the receiver.
- CPU was checked for every experiment: with `top` during E1, by rerunning
  the same load with per-core sampling for E3, and with
  `project-cc/scripts/cpumon.py` (per-core `/proc/stat` every 0.5 s) during E2,
  E4, E5 and E6. In the recorded runs no core came near 100%. E2's machine
  did saturate a core at 50 Mbps, so E2 was run at C = 35 Mbps instead (see E2).
- The analysis scripts need Python ≥ 3.10 with `matplotlib` and `numpy`.
  They also run with `uv run project-cc/scripts/analyze_eN.py`, which reads the
  dependencies from each script's header.
- Raw data for every trial is in `project-cc/data/eN/`. E6's `ss` sampler
  files are 3.7 GB uncompressed, so they are committed xz-compressed
  (`*_ss.txt.xz`, about 180 MB). `ccdata.load_ss` reads either form, so no
  manual decompression is needed.
- The "Busiest CPU core" rows come from the `*_cpu.csv` logs. If a log is
  missing, the scripts still regenerate every other number and print `n/a` in
  that row.

## Validation

We checked the emulated network against the theory with the handout's
configuration (`--bw 50 --delay 10ms --buf 1`), where RTT_min = 20 ms and
BDP = 50 Mbps × 20 ms / (1500 B × 8) = 83 packets:

```bash
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --buf 1
```

```bash
mininet> sh tc qdisc show dev s1-eth1
mininet> snd0 ping -c 10 10.0.0.101
mininet> snd0 iperf3 -c 10.0.0.101 -C cubic -t 30
```

- **Buffer.** `dumbbell.py` converts `--buf` to packets
  (`round(buf × BDP)`), prints `B = 1 x BDP = 83 pkts` at startup, and passes it
  as `max_queue_size`, so `tc` shows an `htb` rate limiter with a
  `netem limit 83` queue under it. TODO: paste the `tc` output here.
- **RTT_min.** `ping` gave 20.2 ms (see E3), the configured 2 × 10 ms plus
  about 0.2 ms of switching and ICMP processing. The `ss` samples agree: the
  lowest `minrtt` in every E1 trial is 20.0–20.1 ms, so the netem delay
  timers fired on time. TODO: paste the `ping` output here.
- **Throughput.** The five 60 s CUBIC runs of E1 use this exact configuration.
  Their iperf3 `receiver` line averaged 47.62 ± 0.03 Mbps, inside the
  handout's expected 47–48 Mbps. The gap to C = 50 Mbps is header overhead: each
  1514 B frame (14 B Ethernet, 20 B IP, 20 B TCP, 12 B TCP timestamp option)
  carries only 1448 B of data (the `mss:` in `ss`), so the payload ceiling is
  50 × 1448 / 1514 = 47.82 Mbps. The remaining 0.2 Mbps (0.4%) comes from
  the start of the run, which iperf3's whole-run average includes: during
  slow start the window is still below the BDP and the link is partly idle.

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
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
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
loss more cautiously, while Cubic is more aggressive, and BBR does not reduce its
rate on loss at all (BBRv1 only holds its window during loss recovery).

That is also what drives BBR's retransmission count (53.6 ± 81.0) and its very
high standard deviation: losses only happen when a ProbeBW probe briefly
overflows the queue, which happens in some trials and not others, and BBR does
not back off afterwards. Reno has a
similarly high retransmission rate (74.6 ± 30.1), because it raises its cwnd at a constant rate
after the end of slow-start. Therefore, it will continuously raise its cwnd until
loss occurs. In contrast, CUBIC has a much lower retransmission rate (39.4 ± 7.3), since
it slows down its cwnd increase upon approaching `W_max`.

The plot aligns with the models. To check them quantitatively, we found every
window cut in the `ss` traces (cwnd falling more than 15% within 0.1 s) after
slow start.

- **Reno** shows an AIMD sawtooth. The median cut happens at cwnd = 166
  packets, which is exactly BDP + B = 83 + 83: the window grows until the
  pipe and the buffer are both full, then loses a packet. After the cut the
  window is a median 0.50 of its peak, the multiplicative decrease of ½. Climbing
  back from 83 to 166 at one packet per RTT (about 31 ms) takes 83 × 31 ms ≈
  2.6 s, and the measured median time between cuts is 2.6 s. The mean trace
  becomes less regular after about 25 s because the five trials drift out of
  phase, not because any single trial changes shape.
- **CUBIC** also cuts at a median W_max = 166 packets (BDP + B), and falls to a
  median 0.70 of W_max, which matches Linux's β = 0.7. The model then gives
  K = ∛(166 × 0.3 / 0.4) ≈ 5.0 s to return to W_max. The measured median time
  between cuts is shorter, 3.4 s. The reason is the flat top of the cubic: at
  t = 3.4 s, W(t) = 166 − 0.4 × (5.0 − 3.4)³ ≈ 164 packets, within two packets
  of a full buffer. Packets leave the sender in small bursts, so a burst
  overflows the queue before the curve reaches its plateau. Because CUBIC
  spends most of each cycle near W_max and cuts less deeply, its mean cwnd
  (144) is higher than Reno's (128).
- **BBR** has the highest mean cwnd, about 181 packets ≈ 2.2 × BDP. BBRv1 sets
  cwnd to `cwnd_gain` × BtlBw × RTprop = 2 × BDP plus a small allowance for
  delayed ACKs. cwnd is only a cap; the amount actually in flight is set by
  pacing at the bandwidth estimate, which is why its RTT (28.1 ms) is the
  lowest. Every 10 s cwnd drops sharply: that is ProbeRTT, which shrinks the
  window to 4 packets for about 200 ms to re-measure RTprop. The small dips
  between them are the ProbeBW gain cycle (1.25× then 0.75× pacing).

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
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
python3 project-cc/scripts/analyze_e2.py
```

### Setup

- Bottleneck C = 35 Mbps. RTT_min = 20 ms and BDP = 58 packets.
  B = 0.1, 1 and 4 BDP = 6, 58 and 233 packets.
- C was reduced to 35, from the usual 50, due to issues with CPU exhaustion.
- Each trial runs for 60 s, and each algorithm runs 5 trials, totaling 15 trials
  per script, and 45 trials across all 3 scripts.
- Steady-state values skip the first 5 s, as in E1. Every number is the
  mean ± standard deviation over the 5 trials.
- CPU: `cpumon.py` samples `/proc/stat` every 0.5 s during every trial. The
  busiest core reached 62.4% in any trial, so the emulator was not CPU-bound.
- Queueing delay = average `rtt` from the `ss` samples − RTT_min (20 ms). The
  predicted peak is B / C = buf × RTT_min = 2, 20 and 80 ms.
- At 35 Mbps the payload ceiling is 95.6% of C (1448 B of data per 1514 B
  frame), so U ≈ 95% means the link is full.

### Results

**Reno**

| Metric | B = 0.1 BDP | B = 1 BDP | B = 4 BDP |
|---|---|---|---|
| x (Mbps) | 24.3 ± 0.3 | 33.3 ± 0.1 | 33.4 ± 0.2 |
| Link utilisation (%) | 69.5 ± 1.0 | 95.2 ± 0.2 | 95.4 ± 0.5 |
| Queueing delay (ms) | 0.8 ± 0.1 | 11.1 ± 0.1 | 58.2 ± 0.7 |
| Predicted peak queueing delay B / C (ms) | 2 | 20 | 80 |
| RTT (ms) | 20.8 ± 0.1 | 31.1 ± 0.1 | 78.2 ± 0.7 |
| cwnd (packets) | 44.4 ± 0.6 | 90.1 ± 0.2 | 225.8 ± 2.1 |
| Retransmits after 5 s | 341.4 ± 62.1 | 96.0 ± 32.4 | 13.4 ± 7.7 |

**CUBIC**

| Metric | B = 0.1 BDP | B = 1 BDP | B = 4 BDP |
|---|---|---|---|
| x (Mbps) | 26.5 ± 0.8 | 33.4 ± 0.0 | 33.4 ± 0.0 |
| Link utilisation (%) | 75.7 ± 2.2 | 95.4 ± 0.0 | 95.3 ± 0.1 |
| Queueing delay (ms) | 0.8 ± 0.0 | 14.4 ± 0.2 | 66.7 ± 0.4 |
| Predicted peak queueing delay B / C (ms) | 2 | 20 | 80 |
| RTT (ms) | 20.8 ± 0.0 | 34.4 ± 0.2 | 86.7 ± 0.4 |
| cwnd (packets) | 48.6 ± 1.1 | 99.7 ± 0.6 | 250.4 ± 1.1 |
| Retransmits after 5 s | 318.4 ± 85.4 | 54.8 ± 13.1 | 21.4 ± 4.8 |

**BBR**

| Metric | B = 0.1 BDP | B = 1 BDP | B = 4 BDP |
|---|---|---|---|
| x (Mbps) | 32.3 ± 0.0 | 32.7 ± 0.1 | 32.8 ± 0.0 |
| Link utilisation (%) | 92.2 ± 0.1 | 93.4 ± 0.3 | 93.7 ± 0.0 |
| Queueing delay (ms) | 1.0 ± 0.0 | 6.8 ± 0.7 | 6.9 ± 0.5 |
| Predicted peak queueing delay B / C (ms) | 2 | 20 | 80 |
| RTT (ms) | 21.0 ± 0.0 | 26.8 ± 0.7 | 26.9 ± 0.5 |
| cwnd (packets) | 116.5 ± 0.3 | 127.9 ± 0.2 | 127.4 ± 0.2 |
| Retransmits after 5 s | 5974.0 ± 78.7 | 5.0 ± 9.6 | 0.0 ± 0.0 |

![E2 link utilisation and queueing delay for each buffer size, with the predicted peak B / C](project-cc/plots/e2_delay.png)

![E2 cwnd over time for each buffer size](project-cc/plots/e2_cwnd.png)

### Analysis

**The trade-off.** For Reno and CUBIC, a bigger buffer buys utilisation with
delay. At B = 0.1 BDP they leave the link idle 24–30% of the time (U = 69.5%
and 75.7%) but add under 1 ms of queueing. At 1 BDP the link is full (95%, the
payload ceiling) and the queue adds 11–14 ms. At 4 BDP the link is no fuller,
but the queue adds 58–67 ms: the extra buffer only adds bufferbloat. BBR
avoids the trade-off. It reaches 92–94% at every buffer size, and its queueing
delay stays at 7 ms or less even when the buffer could hold 80 ms.

**Queueing delay vs. B / C.** The loss-based flows stay below the predicted
peak B / C (2, 20 and 80 ms) at every buffer size, as expected, because B / C
is the delay of a *full* queue and the sawtooth refills it only at the end of
each cycle. The sawtooth also predicts the average. A loss happens when
cwnd = BDP + B, and the queue holds cwnd − BDP:

- **Reno, 1 BDP:** cwnd falls from 2 BDP to 1 BDP, so the queue ramps
  linearly from empty to full and averages half of B / C, 10 ms. We measured
  11.1 ms.
- **Reno, 4 BDP:** cwnd falls from 5 BDP to 2.5 BDP, so the queue never
  empties. It ramps from 1.5 to 4 BDP and averages 2.75 BDP, or 55 ms. We
  measured 58.2 ms.
- **CUBIC** cuts only to 70% and then spends most of its cycle near W_max (see
  E1), so its queue stays fuller than Reno's. At 1 BDP the queue swings between
  0.4 and 1 BDP (14.4 ms measured, vs. 11.1 ms for Reno), and at 4 BDP between
  2.5 and 4 BDP (66.7 ms vs. 58.2 ms).
- **0.1 BDP:** the 6-packet queue holds only 2 ms of data and is empty most
  of the time, so the measured 0.8 ms is small for all three.

**Why small buffers waste link for Reno and CUBIC.** With B = 0.1 BDP, a loss
happens at cwnd ≈ 1.1 BDP. Reno halves to 0.55 BDP and CUBIC cuts to 0.77 BDP,
both below the BDP, so the link idles until cwnd climbs back past 1 BDP. This is
the reason the classic rule sizes B = BDP for one Reno flow: then the halved
window is still 1 BDP and the link never idles. CUBIC idles less than Reno
because its cut is shallower. Both still do worse than this simple model
predicts (about 82% and 92% of the payload ceiling for a pure sawtooth): their
mean cwnd (44 and 49 packets) is below the sawtooth average, because a burst of
packets overflows a 6-packet queue before cwnd reaches BDP + B, so losses come
earlier and more often (318–341 retransmits vs. 55–96 at 1 BDP).

**BBR.** BBR's queue does not depend on the buffer size because BBR does
not fill the buffer: it paces at its BtlBw estimate and aims to keep about
BtlBw × RTprop = 1 BDP in flight. Its 7 ms (about 20 packets) of queueing at 1
and 4 BDP is the ProbeBW cycle. Every 8 RTTs BBR paces at 1.25× BtlBw for one
RTT, which queues 0.25 BDP, and the following 0.75× phase does not fully drain
it before the cycle repeats. Its cwnd (about 128 packets = 2.2 BDP) is only a
cap set by `cwnd_gain` = 2. At 0.1 BDP that cap is above BDP + B = 1.1 BDP,
so the ProbeBW phases overflow the 6-packet queue. Since BBR does not lower
its rate on loss, it keeps sending and retransmits about 6000 packets per
trial (vs. 0–5 with larger buffers). It still loses only 1–2% of the link,
because its pacing keeps the pipe full.

**cwnd over time.** The cwnd plot shows the same story. At 0.1 BDP Reno and
CUBIC saw back and forth below 1.1 BDP (64 packets). At 1 and 4 BDP their
sawtooths move up toward BDP + B (117 and 291 packets; the 4 BDP peaks reach
270–290), with the extra window sitting in the queue. BBR's cwnd stays near 2 × BDP at every buffer size, interrupted only by
ProbeRTT every 10 s.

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
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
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
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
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

A single flow with a varying random loss rate (0.01, 0.1, 0.5, 1, and 2%),
executed for each algorithm. The question is how throughput changes depending
on the algorithm and loss rate, compared with the Mathis model.

### How to run

Each loss rate needs its own Mininet run, because `--loss` is a
`dumbbell.py` option. In the project root, for each `<loss>` in `0.01`,
`0.1`, `0.5`, `1`, `2`:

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
loss rate.

If a run is interrupted, clean up with:

```bash
sudo mn -c
```

```bash
sudo pkill iperf3; sudo pkill -f cpumon.py
```

Then regenerate the tables and plot (`project-cc/plots/e5_throughput.png`):

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
python3 project-cc/scripts/analyze_e5.py
```

### Setup

- Bottleneck C = 50 Mbps. RTT_min = 20 ms and BDP = 83 packets.
  B = 1 BDP = 83 packets.
- Random loss is applied only to data packets (s1 → s2), with
  p = loss / 100 = 0.0001, 0.001, 0.005, 0.01 and 0.02.
- Each trial runs for 60 s, and each algorithm runs 5 trials, totaling 15 trials
  per script, and 75 trials across all 5 scripts.
- Steady-state values skip the first 5 s, as in E1. Every number is the
  mean ± standard deviation over the 5 trials.
- The Mathis prediction x ≈ (MSS / RTT) · √(3 / (2p)) uses MSS = 1448 B and
  each trial's average RTT from the `ss` samples, and is capped at C.
- CPU: `cpumon.py` samples `/proc/stat` every 0.5 s during every trial. The
  table reports the busiest single core during each trial. The busiest CPU
  core was at 64.0%, preventing CPU usage from affecting the results.

### Results

**Reno**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| x (Mbps) | 44.8 ± 1.1 | 22.7 ± 1.0 | 9.6 ± 0.2 | 6.7 ± 0.4 | 4.5 ± 0.2 |
| Link utilisation (%) | 89.5 ± 2.2 | 45.5 ± 2.0 | 19.2 ± 0.4 | 13.5 ± 0.8 | 8.9 ± 0.4 |
| Mathis prediction, capped at C (Mbps) | 50.0 ± 0.0 | 21.9 ± 0.2 | 9.6 ± 0.0 | 6.7 ± 0.0 | 4.6 ± 0.0 |
| x / Mathis | 0.90 ± 0.02 | 1.04 ± 0.06 | 1.00 ± 0.02 | 1.01 ± 0.06 | 0.97 ± 0.04 |
| RTT (ms) | 26.6 ± 1.0 | 20.5 ± 0.2 | 20.9 ± 0.0 | 21.2 ± 0.1 | 21.9 ± 0.1 |
| cwnd (packets) | 105.7 ± 6.1 | 40.5 ± 2.5 | 17.3 ± 0.2 | 12.2 ± 0.6 | 8.3 ± 0.3 |
| Retransmits after 5 s | 39.6 ± 2.3 | 107.8 ± 4.6 | 235.4 ± 4.3 | 324.0 ± 8.1 | 447.0 ± 8.1 |
| Busiest CPU core during trial (%) | 43.8 ± 2.4 | 50.5 ± 7.4 | 47.6 ± 9.7 | 48.7 ± 10.8 | 41.3 ± 2.4 |

**CUBIC**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| x (Mbps) | 47.2 ± 0.2 | 21.0 ± 1.0 | 8.9 ± 0.4 | 6.0 ± 0.2 | 3.8 ± 0.2 |
| Link utilisation (%) | 94.3 ± 0.5 | 42.0 ± 2.1 | 17.7 ± 0.7 | 12.1 ± 0.5 | 7.6 ± 0.3 |
| Mathis prediction, capped at C (Mbps) | 48.2 ± 0.8 | 22.0 ± 0.0 | 9.6 ± 0.0 | 6.6 ± 0.0 | 4.5 ± 0.0 |
| x / Mathis | 0.98 ± 0.02 | 0.95 ± 0.05 | 0.92 ± 0.04 | 0.91 ± 0.03 | 0.84 ± 0.03 |
| RTT (ms) | 29.5 ± 0.5 | 20.4 ± 0.0 | 20.8 ± 0.0 | 21.3 ± 0.1 | 22.2 ± 0.2 |
| cwnd (packets) | 121.7 ± 2.3 | 36.9 ± 1.8 | 15.8 ± 0.6 | 11.0 ± 0.4 | 7.1 ± 0.3 |
| Retransmits after 5 s | 27.4 ± 5.9 | 104.4 ± 5.4 | 209.6 ± 3.4 | 278.2 ± 7.9 | 366.4 ± 8.3 |
| Busiest CPU core during trial (%) | 45.9 ± 4.2 | 42.8 ± 0.9 | 39.7 ± 3.1 | 42.2 ± 4.5 | 39.5 ± 1.5 |

**BBR**

| Metric | p = 0.0001 | p = 0.001 | p = 0.005 | p = 0.01 | p = 0.02 |
|---|---|---|---|---|---|
| x (Mbps) | 46.8 ± 0.0 | 46.9 ± 0.2 | 46.9 ± 0.1 | 46.7 ± 0.1 | 46.2 ± 0.1 |
| Link utilisation (%) | 93.6 ± 0.1 | 93.8 ± 0.3 | 93.8 ± 0.2 | 93.4 ± 0.2 | 92.4 ± 0.1 |
| Mathis prediction, capped at C (Mbps) | 50.0 ± 0.0 | 19.0 ± 0.0 | 8.7 ± 0.0 | 6.3 ± 0.0 | 4.6 ± 0.0 |
| x / Mathis | 0.94 ± 0.00 | 2.46 ± 0.01 | 5.39 ± 0.03 | 7.40 ± 0.02 | 10.09 ± 0.03 |
| RTT (ms) | 23.6 ± 0.1 | 23.6 ± 0.0 | 23.1 ± 0.1 | 22.5 ± 0.0 | 21.9 ± 0.0 |
| cwnd (packets) | 181.8 ± 0.2 | 175.0 ± 0.6 | 153.0 ± 1.1 | 143.1 ± 0.9 | 148.8 ± 1.0 |
| Retransmits after 5 s | 21.6 ± 5.4 | 216.8 ± 23.1 | 1120.6 ± 33.6 | 2231.2 ± 19.3 | 4430.2 ± 59.8 |
| Busiest CPU core during trial (%) | 48.1 ± 3.6 | 44.0 ± 1.1 | 52.0 ± 8.2 | 49.9 ± 10.9 | 42.9 ± 1.3 |

![E5 throughput vs. random loss probability on log-log axes, with the Mathis curve](project-cc/plots/e5_throughput.png)

### Analysis

Throughput drops sharply as p increases for Reno and CUBIC, while BBR stays
nearly constant. At p = 0.02, Reno and CUBIC only reach 4.5 ± 0.2 and
3.8 ± 0.2 Mbps (under 9% utilization), whereas BBR still reaches
46.2 ± 0.1 Mbps (92.4%). This is a byproduct of the algorithms' controls:
Reno and CUBIC cut their cwnd on every loss, since they cannot tell random
loss apart from congestion, while BBR sets its rate from its bandwidth and RTT
estimates and does not cut it on loss.

The plot aligns with the Mathis model, especially for Reno. For p ≥ 0.001,
Reno's throughput is within 4% of the prediction, and each 10× increase in p
lowers its throughput by about 3×, as the model expects. The model fits
because the losses are random and Reno's RTT stays nearly constant (about
21 ms), since its cwnd is too small to fill the queue. At p = 0.0001, Mathis
predicts about 71 Mbps, which is more than the link can carry, so the link
limits throughput instead of loss. Reno has the lowest utilization here
(89.5%) because it recovers slowly after each loss, and its cwnd is often cut
again before the link is full.

CUBIC follows the same curve as Reno, since it behaves like Reno at small
windows, but it falls further below Mathis as p increases (0.84 of the
prediction at p = 0.02). This is likely a consequence of timeouts, which the
model does not account for. At p = 0.02, CUBIC's cwnd is only about 7
packets, so a loss often can't be recovered by fast retransmit, and the
sender has to wait for a timeout instead.

In contrast, BBR's throughput stays high at every loss rate, about 10× the
Mathis prediction at p = 0.02. However, this comes at the cost of
extraordinarily high retransmissions (4430.2 ± 59.8 at p = 0.02), almost
exactly p × the packets it sends, which means all of BBR's losses come from
the random loss and none from a full buffer. The slight throughput drop at
p = 0.02 is the cost of resending 2% of its packets. Since BBR does not rely
on loss, it leaves almost none of the link idle, while Reno and CUBIC use
less than a tenth of it at the highest loss rate.

## E6

N senders of one algorithm (Reno, CUBIC or BBR) share the 50 Mbps
bottleneck, sweeping N and the buffer B, to test the BDP/√N buffer-sizing
rule (Appenzeller, Keslassy and McKeown, "Sizing Router Buffers", SIGCOMM
2004). The question is how much buffer each algorithm needs to keep the link
full as N grows, and what that costs in delay, loss and fairness.

Hypotheses:

- **Reno:** the √N model assumes Reno's halve-on-loss sawtooth. At
  B = BDP/√N utilisation should stay close to the B = 1 BDP run as N grows,
  unless the flows synchronize at the drop-tail queue.
- **CUBIC:** it cuts to 70% instead of 50%, so each flow swings less. It
  should hold up at least as well as Reno at B = BDP/√N.
- **BBR:** it has no sawtooth, so the model doesn't apply. Utilisation should
  stay high even at tiny buffers, but retransmits should climb with N.

### How to run

The scripts are generated by `project-cc/scripts/gen_e6.py` (rerun it with
`--interval 0.2` if the pilot shows a busy core). Each (N, B) cell needs its
own Mininet run, because `--n` and `--buf` are `dumbbell.py` options.

First, the CPU pilot (N = 64, B = 0.125 BDP, one BBR trial, about 2 minutes):

```bash
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --n 64 --buf 0.125
```

```bash
mininet> source project-cc/scripts/e6_pilot.mn
```

`analyze_e6.py` prints the pilot's busiest core. If it is above 90%, use
`--bw 35` for every cell and set `LINK_MBPS = 35` in `analyze_e6.py`.

Then, for each cell `(<N>, <buf>)` in (1, 1), (1, 4), (4, 0.5), (4, 1),
(4, 4), (16, 0.25), (16, 1), (16, 4), (64, 0.125), (64, 1), (64, 4):

```bash
sudo python3 project-cc/dumbbell.py --bw 50 --delay 10ms --n <N> --buf <buf>
```

```bash
mininet> source project-cc/scripts/e6_n<N>_b<buf>.mn
```

Each script:

- loads the `tcp_bbr` kernel module
- runs 5 trials per algorithm; in each, starts one `ss` sampler (every 100 ms)
  and one iperf3 client per sender, writing
  `project-cc/data/e6/e6_n<N>_b<buf>_<alg>_t<k>_snd<i>.json` and `..._ss.txt`
- records every core's CPU utilisation to `e6_n<N>_b<buf>_cpu.csv`

Each script takes about 18 minutes. `exit` Mininet before the next cell. If
time is short, skip the `b4` cells. If `analyze_e6.py` stops on an iperf3
error (a sender whose server quit before the test, seen at N = 64 with
10 packets of buffer), rerun just that trial: build a script from that
trial's lines in the `.mn` file, with `cpumon.py` writing to
`e6_n<N>_b<buf>_rerun_cpu.csv` so the cell's CPU log is kept. If a run is interrupted, clean up with:

```bash
sudo mn -c
```

```bash
sudo pkill iperf3; sudo pkill -f cpumon.py
```

Then regenerate the tables and plots (`project-cc/plots/e6_util.png`,
`e6_delay.png`, `e6_jain.png`, `e6_sigma.png`, `e6_cwnd_traces.png`). Cells
that haven't run yet are skipped:

```bash
python3 -m venv .venv && . .venv/bin/activate && pip install matplotlib numpy
python3 project-cc/scripts/analyze_e6.py
```

### Setup

- Bottleneck C = 50 Mbps, d = 10 ms on every sender link, so RTT_min = 20 ms
  and BDP = 83 packets for every flow.
- N = 1, 4, 16, 64. B = BDP/√N (42, 21, 10 packets at N = 4, 16, 64),
  1 BDP (83 packets) and 4 BDP (332 packets). At N = 1, BDP/√N is the 1 BDP
  cell.
- All N senders run the same algorithm and start together. Each trial runs
  60 s, with 12 s between trials; 5 trials per algorithm per cell.
- All windows start when the last sender has started, plus a warm-up of 5 s
  (10 s at N = 64), and end when the first sender ends.
- Throughput comes from each receiver's acknowledged bytes (`bytes_acked` in
  the `ss` samples), not iperf3's sender intervals. iperf3 counts bytes
  written into the socket, and at N = 64 the send buffers grow by megabytes
  during the window, pushing BBR's sum to 103% of the link. 47.8 Mbps
  (95.6%) is the payload ceiling: 50 Mbps × 1448 / 1514 bytes per packet.
- Synchronization: a cut is a sender's cwnd falling by more than 20% from
  one 100 ms bin to the next. For each cut we count the fraction of the N
  senders that also cut in that bin, and compare it with the value for
  independent senders (1/N + (N−1)/N · p, where p is the chance a sender
  cuts in any bin). For BBR the cuts are mostly ProbeRTT, not losses.
- Loss rates below are retransmitted segments as a share of all segments
  sent in the window.
- Machine: an Ubuntu 26.04 VM in UTM (Linux 7.0, arm64, 4 vCPUs, 3 GB RAM)
  on a MacBook. Docker Desktop's VM was tried first, but its kernel has no
  `tcp_bbr`, and its idle vCPUs delayed the HTB/netem timers, so a single
  CUBIC flow reached only 31.7 Mbps of the 50.
- CPU: the pilot's busiest core peaked at 58% (PASS), so C stayed at
  50 Mbps. Launching and stopping 128 processes pins a core for about 5 s at
  the start and end of each N = 64 trial, but both fall outside the measured
  window. Inside it, the busiest core averaged at most 57%, and only one
  0.5 s sample reached 90% (N = 64, 1 BDP, Reno trial 5; median 46%).
- Reruns: at N = 64, B = 0.125 BDP (10 packets), handshake losses made
  iperf3's server for one sender quit before the test began, in BBR trials
  2–5. Those trials were rerun on a fresh topology; their CPU logs are
  `e6_n64_b0.125_rerun*_cpu.csv`.

### Results

**Reno**

| Metric | N=1, B=1 (83 pkts) | N=1, B=4 (333 pkts) | N=4, B=0.5 (42 pkts) | N=4, B=1 (83 pkts) | N=4, B=4 (333 pkts) | N=16, B=0.25 (21 pkts) | N=16, B=1 (83 pkts) | N=16, B=4 (333 pkts) | N=64, B=0.125 (10 pkts) | N=64, B=1 (83 pkts) | N=64, B=4 (333 pkts) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Aggregate x (Mbps) | 47.6 ± 0.1 | 47.8 ± 0.0 | 46.9 ± 0.1 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.0 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.1 | 47.8 ± 0.0 |
| Link utilisation (%) | 95.1 ± 0.3 | 95.6 ± 0.0 | 93.9 ± 0.3 | 95.6 ± 0.0 | 95.6 ± 0.0 | 94.1 ± 0.1 | 95.6 ± 0.0 | 95.7 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.2 | 95.6 ± 0.0 |
| Queueing delay (ms) | 10.6 ± 0.2 | 58.1 ± 0.1 | 6.2 ± 0.1 | 14.1 ± 0.2 | 63.7 ± 0.6 | 6.1 ± 0.0 | 18.7 ± 0.1 | 70.0 ± 0.4 | 6.9 ± 0.3 | 26.1 ± 0.2 | 81.4 ± 0.1 |
| Jain's index | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.997 ± 0.002 | 0.998 ± 0.001 | 0.990 ± 0.007 | 0.997 ± 0.000 | 0.995 ± 0.001 | 0.991 ± 0.002 | 0.982 ± 0.027 | 0.995 ± 0.002 | 0.993 ± 0.002 |
| Retransmits after warm-up, total | 97 ± 59 | 7 ± 3 | 803 ± 51 | 453 ± 9 | 76 ± 6 | 9893 ± 72 | 4976 ± 29 | 1068 ± 18 | 42067 ± 804 | 26489 ± 253 | 9036 ± 42 |
| Retransmits after warm-up, per flow | 97.0 ± 58.6 | 6.8 ± 2.9 | 200.7 ± 12.8 | 113.2 ± 2.3 | 19.1 ± 1.4 | 618.3 ± 4.5 | 311.0 ± 1.8 | 66.8 ± 1.1 | 657.3 ± 12.6 | 413.9 ± 3.9 | 141.2 ± 0.7 |
| cwnd per flow (packets) | 127.0 ± 0.8 | 321.6 ± 1.5 | 26.7 ± 0.2 | 35.3 ± 0.2 | 85.7 ± 0.7 | 6.8 ± 0.0 | 10.1 ± 0.0 | 23.2 ± 0.1 | 2.7 ± 0.3 | 3.5 ± 0.0 | 6.7 ± 0.0 |
| σ_W / mean summed cwnd | 0.195 ± 0.006 | 0.194 ± 0.016 | 0.149 ± 0.005 | 0.142 ± 0.005 | 0.161 ± 0.017 | 0.114 ± 0.004 | 0.111 ± 0.002 | 0.112 ± 0.003 | 0.044 ± 0.001 | 0.061 ± 0.019 | 0.097 ± 0.001 |
| Synchronization (fraction cutting together) | n/a | n/a | 0.685 ± 0.021 | 0.662 ± 0.024 | 0.571 ± 0.060 | 0.491 ± 0.006 | 0.517 ± 0.008 | 0.420 ± 0.009 | 0.317 ± 0.007 | 0.393 ± 0.002 | 0.334 ± 0.003 |
| Synchronization if independent | n/a | n/a | 0.402 ± 0.002 | 0.346 ± 0.001 | 0.270 ± 0.001 | 0.440 ± 0.002 | 0.335 ± 0.003 | 0.143 ± 0.001 | 0.319 ± 0.007 | 0.384 ± 0.001 | 0.189 ± 0.001 |
| Start-up skew (s) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.03 ± 0.01 | 0.03 ± 0.01 | 0.04 ± 0.02 |
| Busiest CPU core in the window (%) | 12.2 ± 1.5 | 12.1 ± 2.1 | 28.1 ± 16.7 | 20.8 ± 0.9 | 20.5 ± 0.7 | 16.7 ± 2.3 | 16.2 ± 0.9 | 15.6 ± 0.2 | 46.6 ± 0.9 | 57.4 ± 18.3 | 52.1 ± 5.3 |

**CUBIC**

| Metric | N=1, B=1 (83 pkts) | N=1, B=4 (333 pkts) | N=4, B=0.5 (42 pkts) | N=4, B=1 (83 pkts) | N=4, B=4 (333 pkts) | N=16, B=0.25 (21 pkts) | N=16, B=1 (83 pkts) | N=16, B=4 (333 pkts) | N=64, B=0.125 (10 pkts) | N=64, B=1 (83 pkts) | N=64, B=4 (333 pkts) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Aggregate x (Mbps) | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 | 47.8 ± 0.0 |
| Link utilisation (%) | 95.5 ± 0.1 | 95.5 ± 0.1 | 95.6 ± 0.1 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 | 95.6 ± 0.0 |
| Queueing delay (ms) | 14.9 ± 0.3 | 66.4 ± 1.4 | 8.0 ± 0.0 | 17.2 ± 0.2 | 73.1 ± 0.5 | 6.9 ± 0.0 | 20.9 ± 0.0 | 76.9 ± 0.3 | 8.0 ± 0.3 | 27.8 ± 0.8 | 85.3 ± 0.1 |
| Jain's index | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.996 ± 0.003 | 0.997 ± 0.002 | 0.986 ± 0.011 | 0.996 ± 0.002 | 0.993 ± 0.003 | 0.986 ± 0.005 | 0.981 ± 0.030 | 0.984 ± 0.023 | 0.992 ± 0.001 |
| Retransmits after warm-up, total | 63 ± 26 | 33 ± 14 | 519 ± 46 | 316 ± 25 | 96 ± 23 | 6118 ± 42 | 3124 ± 21 | 780 ± 29 | 34982 ± 1114 | 19750 ± 738 | 6463 ± 45 |
| Retransmits after warm-up, per flow | 62.8 ± 25.7 | 33.4 ± 13.5 | 129.7 ± 11.5 | 79.0 ± 6.2 | 24.1 ± 5.7 | 382.4 ± 2.6 | 195.2 ± 1.3 | 48.8 ± 1.8 | 546.6 ± 17.4 | 308.6 ± 11.5 | 101.0 ± 0.7 |
| cwnd per flow (packets) | 145.3 ± 1.2 | 356.7 ± 5.4 | 28.9 ± 0.1 | 38.5 ± 0.2 | 95.9 ± 0.6 | 6.9 ± 0.0 | 10.5 ± 0.0 | 25.0 ± 0.1 | 2.6 ± 0.3 | 3.5 ± 0.2 | 6.9 ± 0.0 |
| σ_W / mean summed cwnd | 0.104 ± 0.005 | 0.105 ± 0.014 | 0.072 ± 0.003 | 0.067 ± 0.004 | 0.074 ± 0.018 | 0.042 ± 0.002 | 0.041 ± 0.002 | 0.047 ± 0.003 | 0.050 ± 0.017 | 0.036 ± 0.008 | 0.036 ± 0.001 |
| Synchronization (fraction cutting together) | n/a | n/a | 0.548 ± 0.012 | 0.514 ± 0.027 | 0.464 ± 0.080 | 0.280 ± 0.004 | 0.313 ± 0.007 | 0.241 ± 0.007 | 0.310 ± 0.006 | 0.298 ± 0.007 | 0.187 ± 0.002 |
| Synchronization if independent | n/a | n/a | 0.361 ± 0.001 | 0.316 ± 0.001 | 0.264 ± 0.001 | 0.280 ± 0.003 | 0.252 ± 0.002 | 0.110 ± 0.001 | 0.311 ± 0.006 | 0.296 ± 0.008 | 0.139 ± 0.000 |
| Start-up skew (s) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.03 ± 0.01 | 0.03 ± 0.01 | 0.03 ± 0.01 |
| Busiest CPU core in the window (%) | 12.9 ± 1.2 | 14.4 ± 2.7 | 18.9 ± 2.6 | 20.2 ± 1.7 | 19.4 ± 2.5 | 15.7 ± 0.2 | 17.3 ± 2.6 | 17.7 ± 3.9 | 47.6 ± 2.5 | 49.7 ± 5.3 | 47.1 ± 0.1 |

**BBR**

| Metric | N=1, B=1 (83 pkts) | N=1, B=4 (333 pkts) | N=4, B=0.5 (42 pkts) | N=4, B=1 (83 pkts) | N=4, B=4 (333 pkts) | N=16, B=0.25 (21 pkts) | N=16, B=1 (83 pkts) | N=16, B=4 (333 pkts) | N=64, B=0.125 (10 pkts) | N=64, B=1 (83 pkts) | N=64, B=4 (333 pkts) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Aggregate x (Mbps) | 46.8 ± 0.0 | 46.8 ± 0.0 | 47.1 ± 0.2 | 47.0 ± 0.1 | 47.0 ± 0.0 | 47.6 ± 0.0 | 47.6 ± 0.0 | 47.6 ± 0.0 | 47.8 ± 0.1 | 47.8 ± 0.0 | 47.8 ± 0.0 |
| Link utilisation (%) | 93.7 ± 0.0 | 93.6 ± 0.1 | 94.2 ± 0.5 | 93.9 ± 0.1 | 94.0 ± 0.1 | 95.2 ± 0.1 | 95.1 ± 0.0 | 95.2 ± 0.0 | 95.6 ± 0.2 | 95.6 ± 0.0 | 95.6 ± 0.1 |
| Queueing delay (ms) | 4.1 ± 0.1 | 4.2 ± 0.1 | 10.3 ± 0.0 | 20.0 ± 0.0 | 32.0 ± 0.1 | 5.2 ± 0.0 | 19.8 ± 0.0 | 64.8 ± 0.1 | 8.9 ± 9.0 | 23.6 ± 0.1 | 81.8 ± 0.1 |
| Jain's index | 1.000 ± 0.000 | 1.000 ± 0.000 | 0.765 ± 0.074 | 0.990 ± 0.007 | 1.000 ± 0.000 | 0.971 ± 0.011 | 0.974 ± 0.007 | 1.000 ± 0.000 | 0.940 ± 0.034 | 0.984 ± 0.004 | 0.989 ± 0.002 |
| Retransmits after warm-up, total | 0 ± 0 | 0 ± 0 | 29292 ± 1568 | 27828 ± 664 | 0 ± 0 | 54779 ± 848 | 41664 ± 447 | 0 ± 0 | 89845 ± 1818 | 60089 ± 1088 | 37192 ± 358 |
| Retransmits after warm-up, per flow | 0.0 ± 0.0 | 0.0 ± 0.0 | 7322.9 ± 392.1 | 6956.9 ± 165.9 | 0.0 ± 0.0 | 3423.7 ± 53.0 | 2604.0 ± 27.9 | 0.0 ± 0.0 | 1403.8 ± 28.4 | 938.9 ± 17.0 | 581.1 ± 5.6 |
| cwnd per flow (packets) | 180.4 ± 1.0 | 180.8 ± 0.6 | 54.5 ± 0.8 | 57.9 ± 0.3 | 55.0 ± 0.1 | 16.9 ± 0.1 | 19.4 ± 0.1 | 22.4 ± 0.0 | 7.3 ± 0.2 | 9.2 ± 0.1 | 12.3 ± 0.0 |
| σ_W / mean summed cwnd | 0.153 ± 0.017 | 0.148 ± 0.010 | 0.179 ± 0.008 | 0.153 ± 0.011 | 0.141 ± 0.004 | 0.144 ± 0.004 | 0.129 ± 0.002 | 0.122 ± 0.002 | 0.072 ± 0.004 | 0.073 ± 0.003 | 0.115 ± 0.001 |
| Synchronization (fraction cutting together) | n/a | n/a | 0.455 ± 0.022 | 0.473 ± 0.036 | 0.935 ± 0.065 | 0.353 ± 0.004 | 0.301 ± 0.004 | 0.758 ± 0.060 | 0.266 ± 0.012 | 0.290 ± 0.003 | 0.258 ± 0.002 |
| Synchronization if independent | n/a | n/a | 0.368 ± 0.014 | 0.289 ± 0.004 | 0.257 ± 0.000 | 0.340 ± 0.004 | 0.278 ± 0.003 | 0.071 ± 0.000 | 0.266 ± 0.012 | 0.290 ± 0.003 | 0.234 ± 0.001 |
| Start-up skew (s) | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.00 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.01 ± 0.00 | 0.03 ± 0.01 | 0.04 ± 0.01 | 0.04 ± 0.01 |
| Busiest CPU core in the window (%) | 12.9 ± 1.4 | 11.3 ± 1.4 | 17.5 ± 1.6 | 17.4 ± 1.0 | 21.9 ± 0.7 | 15.6 ± 0.1 | 15.7 ± 0.0 | 16.5 ± 0.8 | 53.5 ± 11.7 | 51.4 ± 3.5 | 53.7 ± 6.4 |

![E6 link utilisation vs. N](project-cc/plots/e6_util.png)

![E6 queueing delay vs. N](project-cc/plots/e6_delay.png)

![E6 Jain's index vs. N](project-cc/plots/e6_jain.png)

![E6 spread of the summed cwnd vs. N, with the 1/√N reference](project-cc/plots/e6_sigma.png)

![E6 Reno cwnd traces, N = 16, B = 0.25 BDP](project-cc/plots/e6_cwnd_traces.png)

### Analysis

The BDP/√N rule holds for all three algorithms. With B = BDP/√N the link
stays within 1.7 percentage points of the 1 BDP run in every cell, and is
completely full (95.6%, the payload ceiling) at N = 64 with only
10 packets of buffer. The smaller buffer also costs much less delay:
queueing delay at B = BDP/√N stays at 5–10 ms for every algorithm at N ≥ 4,
while at 1 BDP it grows with N, from 10.6 to 26.1 ms for Reno, and at 4 BDP
it reaches 81–85 ms at N = 64 (a full 332-packet queue).

Reno, the case the model was built for, loses the most at moderate N: 93.9%
at N = 4 (42 packets) and 94.1% at N = 16 (21 packets), against 95.6% at
1 BDP. The reason is synchronization. At N = 4, 0.685 of the senders cut in
the same 100 ms as each cut, against 0.402 if they were independent, so
their sawtooths add up instead of cancelling, and the small queue drains
after a shared cut. The effect fades as N grows: 0.491 vs. 0.440 at N = 16,
and 0.317 vs. 0.319 at N = 64, where the senders are as independent as the
model assumes and the link is full again. The trace plot shows the same at
N = 16: cuts are spread across the senders rather than lined up. Large
buffers synchronize more, not less. At 4 BDP and N = 16, 0.420 cut together
against 0.143 for independent senders, because a full drop-tail queue drops
a burst that hits most flows at once.

The spread of the summed cwnd falls with N, but more slowly than the
1/√N line: Reno's σ_W / mean goes from 0.195 at N = 1 to 0.114 at N = 16
(the model predicts 0.049) and 0.044 at N = 64 (0.024). The partial
synchronization above accounts for N = 4 and 16. At N = 64 the windows
are only 2–3 packets, so a single loss or timeout changes a sender's window
by a much larger fraction than the sawtooth the model assumes.

CUBIC holds up better than Reno, as expected. It is at the 95.6% ceiling in
every cell, including both √N cells where Reno fell short. Cutting to 70%
instead of 50% roughly halves the swing: σ_W / mean is 0.104 at N = 1 and 0.042 at
N = 16, against 0.195 and 0.114 for Reno. CUBIC also desynchronizes sooner, matching
independent senders already at N = 16 (0.280 vs. 0.280).

The price of small buffers is loss, which the √N rule does not count. With
N = 64 and B = BDP/√N, every sender has a window of about 3 packets, and
17% of Reno's and 15% of CUBIC's segments are retransmissions, against 4%
and 3% at 4 BDP. The link stays full only because many senders take turns
recovering. Fairness survives for both: Jain's index stays at 0.98 or above
in every cell.

BBR keeps the link nearly full at every buffer size, since it paces at its
bandwidth estimate rather than filling the queue. Its utilisation at
N = 1 and 4 (93.6–94.2%) is set by ProbeRTT, which drops cwnd to 4 packets
for about 200 ms every 10 s, not by the buffer, and it rises to the ceiling
at N = 64. But BBR loses far more packets than Reno or CUBIC whenever the
buffer is 1 BDP or smaller: 11.6% at N = 4 with 42 packets, rising to 30% at
N = 64 with 10 packets. Each sender's window cap of 2 × its estimated BDP
adds up to more than the pipe plus buffer, and BBR does not slow down for
loss. Only at 4 BDP and N ≤ 16 does the buffer hold that overshoot, giving
zero retransmits, but then the queue fills instead (32 ms at N = 4,
65 ms at N = 16, 82 ms at N = 64). BBR is also the only algorithm that turns
unfair in small buffers: Jain's index is 0.765 ± 0.074 at N = 4 with
42 packets. Its strong synchronization at 4 BDP (0.935 at N = 4) is
ProbeRTT, not loss: once the queue empties, every sender sees the same new
minimum RTT and enters ProbeRTT together.

In summary, BDP/√N is enough buffer for throughput with any of the three
algorithms, and it removes most of the queueing delay that 1 BDP or 4 BDP
adds as N grows. The rule's assumption that senders are independent only
holds from N ≈ 16 (CUBIC) or 64 (Reno). Below that, synchronized cuts cost
Reno about 2% of the link. For BBR the rule says nothing about loss: at
B = BDP/√N it keeps the link full while 12–30% of its segments are
retransmitted.
