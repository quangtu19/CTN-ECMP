#!/usr/bin/env python3
"""Analyze observed next hops by 5-tuple; require exact packet count before acceptance."""
import argparse,csv,collections
from scapy.all import PcapReader,IP,UDP,Raw
p=argparse.ArgumentParser();p.add_argument('--a',required=True);p.add_argument('--b',required=True);p.add_argument('--sent',required=True);p.add_argument('--field',choices=['sport','dport'],required=True);a=p.parse_args()
with open(a.sent,newline='') as f: sent=list(csv.DictReader(f))
expected=collections.Counter((int(r['sport']),int(r['dport']),r['payload']) for r in sent)
observed=collections.Counter();branches=collections.defaultdict(set);perval=collections.defaultdict(lambda:collections.Counter())
for branch,path in [('R2',a.a),('R3',a.b)]:
    with PcapReader(path) as reader:
        for pkt in reader:
            if IP not in pkt or UDP not in pkt or pkt[IP].src!='10.0.1.2' or pkt[IP].dst!='10.0.99.2':continue
            payload=bytes(pkt[UDP].payload).decode('ascii',errors='replace')
            key=(int(pkt[UDP].sport),int(pkt[UDP].dport),payload)
            if not payload.startswith('CTN2B:') or key not in expected:continue
            observed[key]+=1
            tup=(int(pkt[UDP].sport),int(pkt[UDP].dport))
            branches[tup].add(branch)
            val=tup[0] if a.field=='sport' else tup[1]
            perval[val][branch]+=1
missing=sum(max(0,n-observed[k]) for k,n in expected.items())
duplicates=sum(max(0,n-expected.get(k,0)) for k,n in observed.items())
total=sum(observed.values())
print(f'Field varied: {a.field}')
print(f'Sent: {sum(expected.values())}; captured: {total}; missing: {missing}; extra/duplicate: {duplicates}')
print('Forwarded probe packets:',dict(collections.Counter({b:sum(x[b] for x in perval.values()) for b in ['R2','R3']})))
print('Distinct values observed:',len(perval),'of',len(set((int(r['sport']) if a.field=='sport' else int(r['dport'])) for r in sent)))
print('Distinct branches used:',len(set().union(*branches.values())) if branches else 0)
unstable=[t for t,v in branches.items() if len(v)>1]
print('5-tuples observed on both branches:',unstable[:15],f'(total {len(unstable)})')
print('First 12 tested values: value -> R2 / R3')
for val in sorted(perval)[:12]:print(f'  {val}: {perval[val]["R2"]} / {perval[val]["R3"]}')
print('STATUS:', 'PASS capture completeness' if missing==0 and duplicates==0 and total==len(sent) else 'CHECK capture completeness')
