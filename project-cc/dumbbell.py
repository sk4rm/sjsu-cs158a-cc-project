#!/usr/bin/env python3
"""
Dumbbell topology for the TCP congestion control project.

    snd0 --[delay d ]--+                                         +-- rcv0
                       |-- s1 ==[bottleneck: C, buffer B]== s2 --|
    snd1 --[delay d1]--+                                         +-- rcv1

Usage:
    sudo python3 dumbbell.py [--bw 50] [--delay 10ms] [--delay1 40ms]
                             [--buf 1] [--loss 0] [--n 2]

Addresses: snd<i> = 10.0.0.<1+i>, rcv<i> = 10.0.0.<101+i>
Bottleneck queue: s1-eth1 (s1 -> s2 direction)

Complete every TODO. Keep the command-line options, host names, and
addresses unchanged: the commands in the handout depend on them.
"""

import argparse
import os
import re

from mininet.cli import CLI
from mininet.link import TCLink
from mininet.log import setLogLevel
from mininet.net import Mininet
from mininet.node import OVSBridge
from mininet.topo import Topo

MTU = 1500  # bytes
ACCESS_QUEUE_PKTS = 10000  # large enough that sender links never drop

# Seconds per unit for the delay strings accepted by --delay and --delay1
DELAY_UNITS = {"us": 1e-6, "ms": 1e-3, "s": 1.0}


def delay_to_seconds(delay):
    """Convert a tc-style delay string such as '10ms' to seconds."""
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(us|ms|s)", delay.strip())
    if match is None:
        raise ValueError(f"invalid delay {delay!r}: expected e.g. '10ms'")
    value, unit = match.groups()
    return float(value) * DELAY_UNITS[unit]


class Dumbbell(Topo):
    def build(self, n=2, bw=50, delay="10ms", delay1=None, q=83, loss=0):
        """n:      number of sender/receiver pairs
        bw:     bottleneck capacity C in Mbps
        delay:  one-way delay d on each sender link (e.g. '10ms')
        delay1: one-way delay d1 for snd1 only (E3); None = same as delay
        q:      bottleneck buffer B in packets
        loss:   random loss on the bottleneck in percent (E5)"""
        s1, s2 = self.addSwitch("s1"), self.addSwitch("s2")

        # Bottleneck link. Added first so it gets s1-eth1/s2-eth1. It carries
        # no delay: netem counts packets in its delay line against the queue
        # limit, so delay here would silently shrink B. params1 configures
        # the s1 egress (data direction), so only that side gets random loss.
        self.addLink(
            s1,
            s2,
            params1=dict(bw=bw, max_queue_size=q, loss=loss),
            params2=dict(bw=bw, max_queue_size=q),
        )

        for i in range(n):
            snd = self.addHost(f"snd{i}", ip=f"10.0.0.{1 + i}/24")
            rcv = self.addHost(f"rcv{i}", ip=f"10.0.0.{101 + i}/24")

            # Propagation delay lives on the sender's access link. TCLink
            # applies it in each direction, so RTT_min = 2 * delay. The large
            # queue ensures that drops only ever happen at the bottleneck.
            snd_delay = delay1 if i == 1 and delay1 is not None else delay
            self.addLink(snd, s1, delay=snd_delay, max_queue_size=ACCESS_QUEUE_PKTS)
            self.addLink(rcv, s2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "--bw",
        type=float,
        default=50,
        help="bottleneck capacity C in Mbps (default 50)",
    )
    p.add_argument(
        "--delay",
        default="10ms",
        help="one-way delay d on each sender link; RTT_min = 2d (default 10ms)",
    )
    p.add_argument(
        "--delay1",
        default=None,
        help="one-way delay d1 for snd1 only, for E3 (default: same as --delay)",
    )
    p.add_argument(
        "--buf",
        type=float,
        default=1,
        help="bottleneck buffer B in units of BDP (default 1)",
    )
    p.add_argument(
        "--loss",
        type=float,
        default=0,
        help="random loss on the bottleneck in percent, for E5 (default 0)",
    )
    p.add_argument(
        "--n",
        type=int,
        default=2,
        help="number of sender/receiver pairs, for E6 (default 2, max 154)",
    )
    a = p.parse_args()
    # rcv<i> = 10.0.0.<101+i> must stay inside the /24
    if not 1 <= a.n <= 154:
        p.error("--n must be between 1 and 154")

    # Size the buffer from snd0's path: BDP = C x RTT_min, converted from bits
    # to packets because max_queue_size counts packets, not bytes.
    rtt = 2 * delay_to_seconds(a.delay)
    bdp_pkts = a.bw * 1e6 * rtt / (MTU * 8)
    q = max(1, round(a.buf * bdp_pkts))
    print(
        f"*** RTT_min = {rtt * 1000:.0f} ms, BDP = {bdp_pkts:.0f} pkts, "
        f"B = {a.buf} x BDP = {q} pkts, N = {a.n} senders"
    )

    topo = Dumbbell(n=a.n, bw=a.bw, delay=a.delay, delay1=a.delay1, q=q, loss=a.loss)
    # Standalone learning switches: no OpenFlow controller needed
    net = Mininet(topo=topo, link=TCLink, switch=OVSBridge, controller=None)
    net.start()

    # Clean cwnd traces: no TCP/Generic Segmentation Offload (TSO/GSO) or
    # Generic Receive Offload (GRO) anywhere, so the queue
    # limit counts real 1500 B packets rather than 64 KB super-packets
    for node in net.hosts + net.switches:
        for intf in node.intfNames():
            if intf != "lo":
                node.cmd(f"ethtool -K {intf} tso off gso off gro off")

    for h in net.hosts:
        # Don't reuse cached ssthresh from the previous trial
        h.cmd("sysctl -w net.ipv4.tcp_no_metrics_save=1")
        if h.name.startswith("rcv"):
            h.cmd("iperf3 -s -D")

    CLI(net)

    os.system('pkill -f "iperf3 -s"')
    net.stop()


if __name__ == "__main__":
    setLogLevel("info")
    main()
