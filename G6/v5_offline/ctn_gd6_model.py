#!/usr/bin/env python3
"""A declared hash-threshold transition model, not a recovered Linux hash.

Conditional on observing a flow in the equal-weight old bucket b, assume the
hash is uniform within that bucket. The fraction of overlap with each new
bucket gives P(new egress | old egress=b, candidate network state). Small
contamination epsilon makes model robust to capture noise/misspecification.
"""
from __future__ import annotations
import math
from ctn_gd6_core import IFACES,STATES,WEIGHTS

def intervals(state):
    if state not in WEIGHTS:raise ValueError(state)
    ws=WEIGHTS[state];total=sum(ws.values());s=0.;ans={}
    for name in IFACES:
        if name not in ws:continue
        stop=s+ws[name]/total
        ans[name]=(s,stop)
        s=stop
    if not math.isclose(s,1.,abs_tol=1e-12):raise AssertionError('Invalid weights')
    return ans

def categorical(old_iface,state,epsilon=.02):
    if old_iface not in IFACES:raise ValueError(old_iface)
    if not 0<epsilon<1:raise ValueError('epsilon must be in (0,1)')
    a,b=intervals('equal4')[old_iface]
    new=intervals(state)
    raw={out:(max(0., min(b,v)-max(a,u))/(b-a) if out in new else 0.)
         for out in IFACES for u,v in [new[out] if out in new else (0.,0.)]}
    result={out:(1-epsilon)*raw[out]+epsilon/len(IFACES) for out in IFACES}
    assert abs(sum(result.values())-1.)<1e-10,(old_iface,state,result)
    return result

def entropy(ps):
    return -sum(v*math.log2(v) for v in ps if v>0)

def predict(posterior,old):
    return {out:sum(posterior[s]*categorical(old,s)[out] for s in STATES)
            for out in IFACES}

def info_gain(posterior,old):
    predictive=predict(posterior,old)
    expected=sum(posterior[s]*entropy(categorical(old,s).values()) for s in STATES)
    return max(0.,entropy(predictive.values())-expected)

def update(posterior,old,observed):
    if observed not in IFACES: raise ValueError(observed)
    weights={s:posterior[s]*categorical(old,s)[observed] for s in STATES}
    denominator=sum(weights.values())
    if denominator<=0:raise RuntimeError('Zero likelihood')
    return {s:v/denominator for s,v in weights.items()}

def uniform_prior():return {s:1/len(STATES) for s in STATES}

if __name__=='__main__':
    for s in STATES:
        for old in IFACES:
            print(s,old,categorical(old,s),f'IG={info_gain(uniform_prior(),old):.4f}')
