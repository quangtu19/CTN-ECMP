#!/usr/bin/env python3
"""CTN stage 2B: UDP probes changing exactly one port in 5-tuple."""
import argparse, csv, time
from datetime import datetime, timezone
from scapy.all import IP, UDP, Raw, send, conf
p=argparse.ArgumentParser()
p.add_argument('--field', choices=['sport','dport'], required=True)
p.add_argument('--base', type=int, default=40000)
p.add_argument('--values', type=int, default=64)
p.add_argument('--repeat', type=int, default=3)
p.add_argument('--out', required=True)
a=p.parse_args()
if a.values < 1 or a.repeat < 2 or a.base < 1024 or a.base+a.values-1>65535: p.error('invalid range/repeat')
conf.verb=0
src,dst='10.0.1.2','10.0.99.2'
# Keep sport and dport ranges distinct.
rows=[]
for index in range(a.values):
    sport=a.base+index if a.field=='sport' else 40000
    dport=a.base+index if a.field=='dport' else 33434
    for repeat in range(a.repeat):
        payload=f'CTN2B:{a.field}:{index}:{repeat}'.encode()
        pkt=IP(src=src,dst=dst,ttl=64)/UDP(sport=sport,dport=dport)/Raw(load=payload)
        send(pkt,verbose=0)
        rows.append([datetime.now(timezone.utc).isoformat(),a.field,index,repeat,src,dst,17,sport,dport,payload.decode()])
        time.sleep(0.025)
with open(a.out,'w',newline='') as f:
    w=csv.writer(f);w.writerow(['timestamp_utc','field','value_index','repeat','src','dst','ip_proto','sport','dport','payload']);w.writerows(rows)
print(f'Sent {len(rows)} packets, varied {a.field}, {a.values} values x {a.repeat} repeats')
