#!/usr/bin/env python3
"""CTN GD6: shared, standard-library-only functions for a separate 4-ECMP lab.
An empirical dataplane probe is valid only if captures on R1 and D agree.
"""
from __future__ import annotations
import csv
import datetime as dt
import json
import math
import os
import queue
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

PREFIX='clab-ctn-g7-v3-'
DST_IP='10.0.99.2'
SRC_IP='10.0.1.2'
IFACES=('eth2','eth3','eth4','eth5')
D_INGRESSES={'eth2':'eth1','eth3':'eth2','eth4':'eth3','eth5':'eth4'}
VIA={'eth2':'10.0.12.2','eth3':'10.0.13.2','eth4':'10.0.14.2','eth5':'10.0.15.2'}
STATES=('equal4','weighted4','remove_eth2','remove_eth3','remove_eth4','remove_eth5')
WEIGHTS={'equal4':dict.fromkeys(IFACES,1),
         'weighted4':dict(zip(IFACES,(4,2,1,1)))}
for _iface in IFACES:
    WEIGHTS['remove_'+_iface]={k:1 for k in IFACES if k!=_iface}

PAT_IP = re.compile(r'\bIP\s+(?P<src>\d+(?:\.\d+){3})\.(?P<sport>\d+)\s+>\s+(?P<dst>\d+(?:\.\d+){3})\.(?P<dport>\d+):')
PAT_IF = re.compile(r'(?:^|\s)(?P<iface>\S+)\s+(?:Out|In)\s+IP\s+')
SEND_ACK = 'CTN_SENDTO_OK'
SEND = '''import socket,sys\ns=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.bind(("10.0.1.2",int(sys.argv[2])));n=s.sendto(b"CTN-GD6",(sys.argv[1],int(sys.argv[3])));assert n==7;print("CTN_SENDTO_OK",flush=True);s.close()'''

def sh(args,*,timeout=20,check=True):
    return subprocess.run(args,check=check,text=True,capture_output=True,timeout=timeout)

def docker(node,*args):
    return sh(['docker','exec',PREFIX+node,*args]).stdout

def pid_of(node):
    pid=int(sh(['docker','inspect','-f','{{.State.Pid}}',PREFIX+node]).stdout.strip())
    if pid<=0: raise RuntimeError(f'Node {node} is stopped')
    return pid

def ns(pid,*args): return ['nsenter','-t',str(pid),'-n','--',*args]

def utcnow(): return dt.datetime.now(dt.timezone.utc).isoformat()

def check_tools():
    if os.geteuid()!=0: raise RuntimeError('Chay voi sudo python3 ...')
    for name in ['docker','nsenter','tcpdump','ip']:
        if shutil.which(name) is None: raise RuntimeError(f'Host thieu cong cu: {name}')

def check_lab():
    for n in ('s','r1','r2','r3','r4','r5','d'): pid_of(n)
    sroute=docker('s','ip','-4','route','get',DST_IP)
    if 'dev eth0' in sroute or 'dev eth1' not in sroute:
        raise RuntimeError('Source S khong di data-plane eth1')
    if '10.0.99.2' not in docker('d','ip','-4','addr','show','lo'):
        raise RuntimeError('D missing 10.0.99.2 loopback')
    return sroute

def route_cmd(state):
    if state not in WEIGHTS: raise ValueError(f'Bad state {state}')
    cmd=['ip','-4','route','replace',DST_IP+'/32']
    for iface,weight in WEIGHTS[state].items():
        cmd.extend(['nexthop','via',VIA[iface],'dev',iface,'weight',str(weight)])
    return cmd

def route_show(): return docker('r1','ip','-4','route','show',DST_IP+'/32')

def apply_state(state):
    if state not in WEIGHTS: raise ValueError(state)
    docker('r1',*route_cmd(state))
    route=route_show()
    for iface,w in WEIGHTS[state].items():
        if f'dev {iface} weight {w}' not in route:
            raise RuntimeError(f'R1 khong co nexthop mong muon {iface} weight={w}: {route}')
    for iface in set(IFACES)-set(WEIGHTS[state]):
        if f'dev {iface} ' in route: raise RuntimeError(f'Nexthop {iface} van con trong {route}')
    if route.count('nexthop via')!=len(WEIGHTS[state]):
        raise RuntimeError(f'Sai so nexthop state={state}: {route}')
    # Interval-overlap model assumes stable Linux FIB nexthop order.
    offsets=[route.index(f'dev {ifc} ') for ifc in WEIGHTS[state]]
    if offsets!=sorted(offsets):
        raise RuntimeError(f'Unexpected nexthop order; model assumptions fail: {route}')
    time.sleep(.20)
    return route

def policy_get():
    return docker('r1','sysctl','-n','net.ipv4.fib_multipath_hash_policy').strip()

def policy_set(val):
    return docker('r1','sysctl','-w',f'net.ipv4.fib_multipath_hash_policy={val}')

def candidates(seed,n):
    if n<1 or n>2000: raise ValueError('1 <= n <= 2000')
    rng=random.Random(seed)
    ports1=rng.sample(range(32000,61000),n)
    ports2=rng.sample(range(32000,61000),n)
    return [{'flow_id':i+1,'sport':p1,'dport':p2} for i,(p1,p2) in enumerate(zip(ports1,ports2))]

def to_csv(path,records,fieldnames=None):
    path=Path(path)
    if not records and not fieldnames: return
    names=fieldnames or list(records[0])
    with path.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=names,extrasaction='ignore')
        w.writeheader();w.writerows(records)

def dump(path,obj): Path(path).write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')

def new_output(path):
    p=Path(path).expanduser().absolute()
    p.mkdir(parents=True,exist_ok=False)
    return p

class Capture:
    def __init__(self,pid,direction,ifaces,log,launcher=None):
        self.events=queue.Queue();self.ready=threading.Event()
        self.allowed=set(ifaces)
        self.log=open(log,'w',encoding='utf-8',buffering=1)
        args = launcher if launcher is not None else ns(pid, 'tcpdump')
        self.proc=subprocess.Popen([*args,'-nn','-t','-q','-l','-U','-i','any','-Q',direction,
              f'udp and src host {SRC_IP} and dst host {DST_IP}'],
              stdin=subprocess.PIPE if launcher is not None else None, text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,bufsize=1)
        self.tout=threading.Thread(target=self._out,daemon=True)
        self.terr=threading.Thread(target=self._err,daemon=True)
        self.tout.start();self.terr.start()
    def _out(self):
        for line in self.proc.stdout:
            self.log.write(line)
            a,b=PAT_IF.search(line),PAT_IP.search(line)
            if a and b and a.group('iface') in self.allowed:
                event={'iface':a.group('iface'),**b.groupdict()}
                if event['src']==SRC_IP and event['dst']==DST_IP:
                    self.events.put(event)
    def _err(self):
        for line in self.proc.stderr:
            self.log.write('# '+line)
            if 'listening on' in line: self.ready.set()
    def start(self):
        if not self.ready.wait(8) or self.proc.poll() is not None:
            raise RuntimeError('tcpdump failed to start; check logs')
    def drain(self):
        while True:
            try:self.events.get_nowait()
            except queue.Empty:return
    def wait(self,sport,dport,timeout):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            try:item=self.events.get(timeout=max(.001,end-time.monotonic()))
            except queue.Empty:return None
            if int(item['sport'])==sport and int(item['dport'])==dport:return item
        return None
    def stop(self):
        self.proc.terminate()

    def close(self):
        errors=[]
        def attempt(label,call):
            try:return call()
            except BaseException as error:errors.append(label+': '+repr(error));return None
        if self.proc.poll() is None:
            attempt('stop',self.stop)
            attempt('wait',lambda:self.proc.wait(timeout=3))
            if self.proc.poll() is None:
                attempt('kill',self.proc.kill)
                attempt('wait_after_kill',lambda:self.proc.wait(timeout=3))
        for label,thread in (('stdout',self.tout),('stderr',self.terr)):
            attempt('join_'+label,lambda t=thread:t.join(timeout=1))
            if thread.is_alive():errors.append('capture thread still alive: '+label)
        attempt('log.close',self.log.close)
        if self.proc.poll() is None:errors.append('capture process still alive')
        if errors:raise RuntimeError('Capture cleanup incomplete: '+str(errors))

class Prober:
    def __init__(self,output,timeout=2.0):
        self.src=pid_of('s')
        self.rcap=None;self.dcap=None
        self.timeout=timeout
        try:
            self.rcap=Capture(pid_of('r1'),'out',IFACES,output/'tcpdump_r1.log')
            self.dcap=Capture(pid_of('d'),'in',D_INGRESSES.values(),output/'tcpdump_d.log')
            self.rcap.start();self.dcap.start()
        except BaseException as init_error:
            cleanup=None
            try:self.close()
            except BaseException as cleanup_error:
                cleanup=repr(cleanup_error)
            from restoration import durable_dump
            durable_dump(output/'capture_initialization_failure.json',dict(initialization_error=repr(init_error),cleanup_error=cleanup))
            raise
    def send(self, sport, dport):
        return sh(ns(self.src, sys.executable, '-c', SEND, DST_IP, str(sport), str(dport)), timeout=10)

    def probe(self,flow):
        self.last_probe = dict(send_state='NOT_SENT',stage='prepare',observation=None)
        try:
            self.rcap.drain();self.dcap.drain()
            sport,dport=int(flow['sport']),int(flow['dport'])
            self.last_probe.update(send_state='UNKNOWN',stage='send')
            try:
                result=self.send(sport, dport)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as error:
                output=error.stdout or ''
                if isinstance(output,bytes):output=output.decode(errors='replace')
                stderr=error.stderr or ''
                if isinstance(stderr,bytes):stderr=stderr.decode(errors='replace')
                self.last_probe['sender']=dict(returncode=getattr(error,'returncode',None),stdout=output,stderr=stderr)
                if SEND_ACK in output.splitlines():self.last_probe['send_state']='CONFIRMED'
                raise
            self.last_probe['sender']=dict(returncode=result.returncode,stdout=result.stdout,stderr=result.stderr)
            if SEND_ACK not in result.stdout.splitlines():
                raise RuntimeError('Sender acknowledgement missing; send outcome unknown')
            self.last_probe.update(send_state='CONFIRMED',stage='capture_r1')
            r=self.rcap.wait(sport,dport,self.timeout)
            self.last_probe['observation']=dict(egress=r['iface'] if r else '',ingress='',status='MISSING')
            self.last_probe['stage']='capture_d'
            d=self.dcap.wait(sport,dport,self.timeout)
            status=('MISSING' if not (r and d) else
                    'OK' if D_INGRESSES.get(r['iface'])==d['iface'] else 'MISMATCH')
            observation=dict(egress=r['iface'] if r else '',ingress=d['iface'] if d else '',status=status)
            self.last_probe.update(stage='observed',observation=observation)
            return observation
        except BaseException as error:
            self.last_probe['error_type']=type(error).__name__
            raise
    def close(self):
        errors=[]
        for capture in (self.rcap,self.dcap):
            if capture is not None:
                try:capture.close()
                except BaseException as error:errors.append(repr(error))
        if errors:raise RuntimeError('Capture close failed: '+str(errors))

def install_interrupt_handling():
    def sig_handler(signum,frame):
        raise KeyboardInterrupt(f'Interrupted by signal {signum}')
    signal.signal(signal.SIGTERM,sig_handler)
    signal.signal(signal.SIGINT,sig_handler)

def wilson_ci(k,n,z=1.96):
    if n==0:return (None,None)
    p=k/n;den=1+z*z/n
    c=(p+z*z/(2*n))/den
    r=z*math.sqrt((p*(1-p)+z*z/(4*n))/n)/den
    return (max(0,c-r),min(1,c+r))
