#!/usr/bin/env python3
"""CTN phase 5: 4-way ECMP active probing with host-netns captures and basic Bayesian EIG.

Hypotheses denote which L4 fields influence flow hashing. This is *not* a
model of the exact kernel hash algorithm. Outcomes are the four R1 egresses.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import ipaddress
import json
import math
import os
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

HYP = ('H_L3', 'H_SPORT', 'H_DPORT', 'H_BOTH')
GROUPS = ('sport', 'dport', 'both')
EGRESSES = ('eth2', 'eth3', 'eth4', 'eth5')
D_INGRESSES = {'eth2': 'eth1', 'eth3': 'eth2', 'eth4': 'eth3', 'eth5': 'eth4'}
# Illustrative, calibrated only against approximately balanced independent hash buckets.
P_SWITCH_RELEVANT = 0.75
P_SWITCH_IRRELEVANT = 0.01
PAT_IP = re.compile(r'\bIP\s+(?P<src>\d+(?:\.\d+){3})\.(?P<sport>\d+)\s+>\s+(?P<dst>\d+(?:\.\d+){3})\.(?P<dport>\d+):')
PAT_IF = re.compile(r'(?:^|\s)(?P<iface>\S+)\s+(?:Out|In)\s+IP\s+')
SEND = r'''
import socket,sys
ip,sport,dport=sys.argv[1],int(sys.argv[2]),int(sys.argv[3])
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
s.bind(("10.0.1.2",sport))
s.sendto(b"CTN-GD5-UDP",(ip,dport));s.close()
'''


def sh(args, *, check=True, timeout=12):
    return subprocess.run(args, capture_output=True, text=True, check=check, timeout=timeout)


def pid_of(name):
    pid = int(sh(['docker', 'inspect', '-f', '{{.State.Pid}}', name]).stdout.strip())
    if pid <= 0: raise RuntimeError(f'Container {name} dang tat')
    return pid


def ns(pid, *args):
    return ['nsenter', '-t', str(pid), '-n', '--', *args]


def entropy(ps):
    return -sum(p * math.log2(p) for p in ps if p > 0)


def relevant(h, group):
    if h == 'H_L3': return False
    if h == 'H_SPORT': return group in ('sport', 'both')
    if h == 'H_DPORT': return group in ('dport', 'both')
    return group in GROUPS


def outcome_prob(h, group, observed, baseline):
    switched = P_SWITCH_RELEVANT if relevant(h, group) else P_SWITCH_IRRELEVANT
    return (1 - switched) if observed == baseline else (switched / 3)


def information_gain(posterior, group, baseline):
    # Mutual information I(H;four-way egress), under the declared likelihood.
    outcomes = [baseline] + [x for x in EGRESSES if x != baseline]
    predictive = [sum(posterior[h] * outcome_prob(h, group, out, baseline) for h in HYP)
                  for out in outcomes]
    mean_likelihood_entropy = sum(posterior[h] * entropy(
        [outcome_prob(h, group, out, baseline) for out in outcomes]) for h in HYP)
    return max(0., entropy(predictive) - mean_likelihood_entropy)


def bayes_update(posterior, group, observed, baseline):
    factors = {h: posterior[h] * outcome_prob(h, group, observed, baseline) for h in HYP}
    normal = sum(factors.values())
    if normal <= 0: raise RuntimeError('Posterior likelihood = 0')
    return {h: factors[h]/normal for h in HYP}


class Capture:
    def __init__(self, pid, direction, ifaces, log, dst):
        self.events = queue.Queue()
        self.ready = threading.Event()
        self.allowed = set(ifaces)
        self.log = open(log, 'w', encoding='utf-8', buffering=1)
        self.proc = subprocess.Popen(ns(pid,'tcpdump','-nn','-l','-U','-i','any','-Q',direction,
                                        f'udp and src host 10.0.1.2 and dst host {dst}'),
                                     text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     bufsize=1)
        self.t1 = threading.Thread(target=self._stdout, daemon=True)
        self.t2 = threading.Thread(target=self._stderr, daemon=True)
        self.t1.start(); self.t2.start()

    def _stdout(self):
        for line in self.proc.stdout:
            self.log.write(line)
            a,b = PAT_IF.search(line),PAT_IP.search(line)
            if a and b and a.group('iface') in self.allowed:
                self.events.put({'iface':a.group('iface'),**b.groupdict()})

    def _stderr(self):
        for line in self.proc.stderr:
            self.log.write('# '+line)
            if 'listening on' in line: self.ready.set()

    def start(self):
        if not self.ready.wait(8):
            raise RuntimeError('tcpdump khong san sang; xem file tcpdump*.log')
        if self.proc.poll() is not None:
            raise RuntimeError('tcpdump thoat; xem file tcpdump*.log')

    def drain(self):
        while True:
            try: self.events.get_nowait()
            except queue.Empty: return

    def wait(self, sport, dport, dst, timeout):
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            try: item=self.events.get(timeout=max(.001,deadline-time.monotonic()))
            except queue.Empty: return None
            if int(item['sport'])==sport and int(item['dport'])==dport and item['dst']==dst:
                return item
        return None

    def close(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait(timeout=3)
        self.t1.join(timeout=1);self.t2.join(timeout=1)
        self.log.close()


def send(source_pid, sport, dport, dst):
    sh(ns(source_pid, sys.executable,'-c',SEND,dst,str(sport),str(dport)))


def tuples_by_group(rng, count=400):
    sports=rng.sample(range(40001,61000),count*2)
    dports=rng.sample(range(34001,57000),count*2)
    return {
        'sport': [(sports[i],33434) for i in range(count)],
        'dport': [(40000,dports[i]) for i in range(count)],
        'both': [(sports[i+count],dports[i+count]) for i in range(count)]}


def main():
    ap=argparse.ArgumentParser(description='CTN-GD5 4-way ECMP empirical probing')
    ap.add_argument('--mode',choices=['eig','random'],required=True)
    ap.add_argument('--seed',type=int,default=1)
    ap.add_argument('--probes',type=int,default=36)
    ap.add_argument('--holdout-per-group',type=int,default=12)
    ap.add_argument('--timeout',type=float,default=2.0)
    ap.add_argument('--output',required=True)
    ap.add_argument('--source',default='clab-ctn-ecmp4-s')
    ap.add_argument('--router',default='clab-ctn-ecmp4-r1')
    ap.add_argument('--destination',default='clab-ctn-ecmp4-d')
    ap.add_argument('--dst-ip',default='10.0.99.2')
    args=ap.parse_args()
    if os.geteuid()!=0: ap.error('Can sudo python3 ...')
    for cmd in ('docker','nsenter','tcpdump','ip'):
        if not shutil.which(cmd): ap.error(f'Ubuntu host thieu {cmd}')
    if args.probes < 1 or args.probes>180: ap.error('probes 1..180')
    if args.holdout_per_group < 0 or args.holdout_per_group>60: ap.error('holdout-per-group 0..60')
    if not (0.05 <= args.timeout <= 15): ap.error('timeout 0.05..15')
    if str(ipaddress.IPv4Address(args.dst_ip)) != '10.0.99.2':
        ap.error('Lab GD5 su dung duy nhat loopback 10.0.99.2')
    source_pid,router_pid,dest_pid=map(pid_of,(args.source,args.router,args.destination))
    sroute=sh(ns(source_pid,'ip','-4','route','get',args.dst_ip)).stdout
    if re.search(r'\bdev eth0\b',sroute): ap.error('Source dinh tuyen qua eth0 management')
    route=sh(ns(router_pid,'ip','-4','route','show','10.0.99.2/32')).stdout
    if route.count('nexthop via')!=4 or any(f'dev {x} weight 1' not in route for x in EGRESSES):
        ap.error('R1 khong co du 4 nexthop ECMP; chay ctn_gd5_check_4ecmp.sh')
    policy=sh(ns(router_pid,'sysctl','-n','net.ipv4.fib_multipath_hash_policy')).stdout.strip()
    fields=sh(ns(router_pid,'sysctl','-n','net.ipv4.fib_multipath_hash_fields'),check=False).stdout.strip()
    seed_value=sh(ns(router_pid,'sysctl','-n','net.ipv4.fib_multipath_hash_seed'),check=False).stdout.strip()
    output=Path(args.output).absolute()
    if output.exists() and any(output.iterdir()):
        ap.error(f'Output da ton tai (tranh ghi de): {output}')
    output.mkdir(parents=True,exist_ok=True)
    topo_file=Path(__file__).with_name('ctn-gd5-4ecmp.clab.yml')
    metadata={'timestamp':dt.datetime.now(dt.timezone.utc).isoformat(), 'mode':args.mode,'seed':args.seed,
              'n_probes_requested':args.probes,'holdout_per_group':args.holdout_per_group,
              'source':args.source,'router':args.router,'destination':args.destination,
              'dst_ip':args.dst_ip,'ecmp_route':route,'source_route':sroute,
              'hash_policy':policy,'hash_fields':fields,'hash_seed_setting':seed_value,'kernel':os.uname().release,
              'lab_yaml_sha256':hashlib.sha256(topo_file.read_bytes()).hexdigest() if topo_file.exists() else 'unavailable',
              'model_note':'4-way categorical illustration. Relevant port change -> P(switch)=0.75; '
                           'irrelevant change -> P(switch)=0.01. Not an actual kernel hash reconstruction.',
              'model_switch_relevant':P_SWITCH_RELEVANT,'model_switch_irrelevant':P_SWITCH_IRRELEVANT}
    (output/'metadata.json').write_text(json.dumps(metadata,indent=2,ensure_ascii=False),encoding='utf-8')
    cap_r=Capture(router_pid,'out',EGRESSES,output/'tcpdump_router.log',args.dst_ip)
    cap_d=Capture(dest_pid,'in',D_INGRESSES.values(),output/'tcpdump_destination.log',args.dst_ip)
    rng=random.Random(args.seed)
    pools=tuples_by_group(rng)
    valpools=tuples_by_group(random.Random(900000+args.seed),count=max(60,args.holdout_per_group*2))
    used={(40000,33434)}
    posterior={h:.25 for h in HYP}
    baseline=[]; rows=[]; holdout=[]
    try:
        cap_r.start(); cap_d.start()
        def probe(sport,dport):
            cap_r.drain();cap_d.drain()
            send(source_pid,sport,dport,args.dst_ip)
            r=cap_r.wait(sport,dport,args.dst_ip,args.timeout)
            d=cap_d.wait(sport,dport,args.dst_ip,args.timeout)
            if r is None or d is None: return r,d,'MISSING'
            if D_INGRESSES.get(r['iface'])!=d['iface']: return r,d,'MISMATCH'
            return r,d,'OK'
        for i in range(3):
            r,d,status=probe(40000,33434)
            baseline.append({'attempt':i+1,'status':status,
                             'router_egress':r['iface'] if r else None,
                             'dest_ingress':d['iface'] if d else None})
        (output/'baseline.json').write_text(json.dumps(baseline,indent=2),encoding='utf-8')
        if any(x['status']!='OK' for x in baseline) or len({x['router_egress'] for x in baseline})!=1:
            raise RuntimeError('Baseline khong on dinh / khong den D. Dung, kiem tra baseline.json va tcpdump logs')
        base=baseline[0]['router_egress']
        print(f'Router R1 policy={policy} fields={fields}; baseline 3/3: {base}; source={args.source}; dst={args.dst_ip}',flush=True)
        for i in range(1,args.probes+1):
            scores={g:information_gain(posterior,g,base) for g in GROUPS}
            if args.mode=='eig':
                top=max(scores.values()); groups=[g for g in GROUPS if abs(scores[g]-top)<1e-12]
                group=rng.choice(groups)
            else: group=rng.choice(GROUPS)
            # Distinct flow tuples: no training reuse and no repeated baseline.
            while pools[group]:
                sport,dport=pools[group].pop()
                if (sport,dport) not in used: break
            else: raise RuntimeError('Het ung vien probe')
            used.add((sport,dport))
            r,d,status=probe(sport,dport)
            eg=r['iface'] if r else ''
            ingress=d['iface'] if d else ''
            if status=='OK': posterior=bayes_update(posterior,group,eg,base)
            record={'probe_id':i,'mode':args.mode,'group':group,'sport':sport,'dport':dport,
                    'egress':eg,'dest_ingress':ingress,'status':status,
                    'changed':int(eg!=base) if status=='OK' else '',
                    'eig_for_selected_group':scores[group],
                    'posterior_entropy':entropy(posterior.values()),
                    **posterior}
            rows.append(record)
            print(f'[{i:02}/{args.probes}] {group:5s} {sport:5}->{dport:<5} '
                  f'R1={eg or "MISSING":4} D={ingress or "MISSING":4} {status:8} '
                  f'H={record["posterior_entropy"]:.3f} bits',flush=True)
        # Independent data, never updates Bayesian posterior. Both modes use identical seed schedule.
        for group in GROUPS:
            c=0
            while c<args.holdout_per_group:
                if not valpools[group]: raise RuntimeError('Holdout candidates exhausted')
                sport,dport=valpools[group].pop()
                if (sport,dport) in used: continue
                used.add((sport,dport))
                r,d,status=probe(sport,dport)
                eg=r['iface'] if r else ''
                switched=int(eg!=base) if status=='OK' else ''
                pred=sum(posterior[h]*(P_SWITCH_RELEVANT if relevant(h,group) else
                                           P_SWITCH_IRRELEVANT) for h in HYP)
                # Log loss evaluates switch event, distinct from training entropy.
                loss=(-(math.log(pred) if switched else math.log1p(-pred))) if status=='OK' else ''
                holdout.append({'group':group,'sport':sport,'dport':dport,
                                'egress':eg,'dest_ingress':d['iface'] if d else '',
                                'status':status,'changed':switched,
                                'predicted_switch_probability':pred,'log_loss_nats':loss})
                c+=1
        def to_csv(fname,items):
            if not items: return
            with (output/fname).open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=list(items[0]))
                w.writeheader();w.writerows(items)
        to_csv('observations.csv',rows)
        to_csv('holdout.csv',holdout)
        n_ok=sum(x['status']=='OK' for x in rows)
        hold_ok=[x for x in holdout if x['status']=='OK']
        summary={'mode':args.mode,'seed':args.seed,'n_probes':args.probes,'n_observed_valid':n_ok,
                 'n_missing_or_mismatch':args.probes-n_ok,
                 'path_counts':{iface:sum(x['egress']==iface and x['status']=='OK' for x in rows) for iface in EGRESSES},
                 'paths_discovered':len({x['egress'] for x in rows if x['status']=='OK'}),
                 'baseline_egress':base,'posterior':posterior,
                 'map_hypothesis':max(posterior,key=posterior.get),
                 'final_entropy_bits':entropy(posterior.values()),
                 'holdout_n':len(holdout),'holdout_observed':len(hold_ok),
                 'holdout_mean_logloss_nats':(sum(x['log_loss_nats'] for x in hold_ok)/len(hold_ok)) if hold_ok else None}
        (output/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
        print('FINAL:',json.dumps(summary,ensure_ascii=False),flush=True)
        if n_ok != args.probes or len(hold_ok)!=len(holdout):
            print('CANH BAO: missing/mismatch -> khong xem la thuc nghiem hop le',file=sys.stderr)
            return 3
        return 0
    finally:
        cap_r.close();cap_d.close()


if __name__=='__main__':
    try: sys.exit(main())
    except (RuntimeError,subprocess.CalledProcessError,subprocess.TimeoutExpired,ValueError) as exc:
        print('LOI GD5:',exc,file=sys.stderr)
        sys.exit(1)
