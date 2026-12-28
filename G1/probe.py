#!/usr/bin/env python3
"""Send a controlled set of UDP IPv4 probes from S to D's loopback."""
import argparse
import csv
import os
import time
from datetime import datetime, timezone
from scapy.all import IP, UDP, Raw, send, conf

SRC = "10.0.1.2"
DST = "10.0.99.2"
DPORT = 33434

parser = argparse.ArgumentParser()
parser.add_argument("--start-port", type=int, default=40000)
parser.add_argument("--ports", type=int, default=64)
parser.add_argument("--count", type=int, default=2)
parser.add_argument("--delay", type=float, default=0.015)
parser.add_argument("--out", default="/tmp/probes.csv")
args = parser.parse_args()
if args.ports < 1 or args.count < 1 or not 1 <= args.start_port <= 65535:
    parser.error("invalid ports/count")
if args.start_port + args.ports - 1 > 65535:
    parser.error("port range exceeds 65535")

conf.verb = 0
write_header = not os.path.exists(args.out) or os.path.getsize(args.out) == 0
sent = 0
with open(args.out, "a", newline="") as f:
    writer = csv.writer(f)
    if write_header:
        writer.writerow(["timestamp_utc", "src", "dst", "ip_proto", "sport", "dport", "seq", "payload"])
    for port in range(args.start_port, args.start_port + args.ports):
        for seq in range(args.count):
            payload = f"CTN_TEST_PORT_{port}_SEQ_{seq}".encode("ascii")
            pkt = IP(src=SRC, dst=DST, ttl=64) / UDP(sport=port, dport=DPORT) / Raw(load=payload)
            send(pkt, verbose=False)
            writer.writerow([datetime.now(timezone.utc).isoformat(), SRC, DST, 17, port, DPORT, seq, payload.decode()])
            sent += 1
            time.sleep(args.delay)
print(f"Sent {sent} UDP probes to {DST}:{DPORT} (source ports {args.start_port}..{args.start_port+args.ports-1})")
