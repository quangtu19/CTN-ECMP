#!/usr/bin/env python3
"""Compare captured ECMP egress paths by UDP source port."""
import argparse
import collections
from scapy.all import rdpcap, IP, UDP

parser = argparse.ArgumentParser()
parser.add_argument("--a", required=True, help="R1 interface toward R2 capture")
parser.add_argument("--b", required=True, help="R1 interface toward R3 capture")
args = parser.parse_args()
paths = {}
counts = {}
for label, path in (("R2", args.a), ("R3", args.b)):
    per_port = collections.Counter()
    for pkt in rdpcap(path):
        if IP in pkt and UDP in pkt and pkt[IP].dst == "10.0.99.2" and pkt[UDP].dport == 33434:
            per_port[int(pkt[UDP].sport)] += 1
    paths[label] = per_port
    counts[label] = sum(per_port.values())
print("Forwarded probe packets:", counts)
ports = sorted(set(paths['R2']) | set(paths['R3']))
split = []
for port in ports:
    a, b = paths['R2'][port], paths['R3'][port]
    if a and b:
        split.append(port)
print("Distinct source ports observed:", len(ports))
print("Distinct branches used:", sum(counts[b] > 0 for b in counts))
print("Same source port observed on both branches:", split)
print("First 12 source ports: port -> R2 count / R3 count")
for port in ports[:12]:
    print(f"  {port}: {paths['R2'][port]} / {paths['R3'][port]}")
if not ports:
    print("ERROR: No matching UDP packets; check forwarding, routing, capture startup")
elif split:
    print("WARNING: Some nominally identical flows switched branches; inspect routing and packet fields")
else:
    print("No observed per-flow path changes (in captured packets)")
