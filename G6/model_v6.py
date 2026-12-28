"""Closed-set interval model. The truth is never passed to acquisition functions."""
import math, random
from functools import lru_cache
IFACES=('eth2','eth3','eth4','eth5')
STATES=('equal4','weighted4','remove_eth2','remove_eth3','remove_eth4','remove_eth5')
WEIGHTS={'equal4':(1,1,1,1),'weighted4':(4,2,1,1)}
for i,x in enumerate(IFACES): WEIGHTS['remove_'+x]=tuple(int(j!=i) for j in range(4))
WEIGHTS.update(ood_weight=(3,1,1,1),ood_remove2=(1,0,0,1),ood_reseed=(1,1,1,1),ood_reverse=(1,1,1,1))
METHODS=('random','round_robin','fixed_schedule','eig')
def prior(name='uniform'):
    if name=='uniform':return dict.fromkeys(STATES,1/6)
    if name=='stable':return {s:(.5 if s=='equal4' else .1) for s in STATES}
    raise ValueError(name)
def intervals(state):
    order=IFACES[::-1] if state=='ood_reverse' else IFACES
    weights=dict(zip(IFACES,WEIGHTS[state]));start=0.;ans={}
    for i in order:
        w=weights[i]
        if w:ans[i]=(start,start+w/sum(weights.values()));start=ans[i][1]
    return ans
@lru_cache(maxsize=1024)
def likelihood(old,state,eps):
    a,b=intervals('equal4')[old];new=intervals(state)
    return {x:eps/4+(1-eps)*max(0,min(b,new.get(x,(0,0))[1])-max(a,new.get(x,(0,0))[0]))/(b-a) for x in IFACES}
def predict(p,old,eps):return {x:sum(p[s]*likelihood(old,s,eps)[x] for s in STATES) for x in IFACES}
def entropy(p):return -sum(v*math.log2(v) for v in p.values() if v>0)
def update(p,old,obs,eps):
    w={s:p[s]*likelihood(old,s,eps)[obs] for s in STATES};z=sum(w.values())
    return {s:v/z for s,v in w.items()}
def gain(p,old,eps):return max(0.,entropy(predict(p,old,eps))-sum(p[s]*entropy(likelihood(old,s,eps)) for s in STATES))
def choose(mode,available,base,p,eps,rng,step,schedule,start):
    if mode=='random':return rng.choice(available)
    classes=[i for i in IFACES if any(base[f['flow_id']]==i for f in available)]
    if mode=='eig':
        gs={i:gain(p,i,eps) for i in classes};best=max(gs.values())
        allowed=[i for i in classes if abs(gs[i]-best)<1e-11]
        return rng.choice([f for f in available if base[f['flow_id']] in allowed])
    if mode=='round_robin':preferred=IFACES[(start+step-1)%4]
    else:preferred=schedule[step-1]
    # Declared deterministic fallback if an egress class has no candidates left.
    k=IFACES.index(preferred)
    selected=next(IFACES[(k+j)%4] for j in range(4) if IFACES[(k+j)%4] in classes)
    return rng.choice([f for f in available if base[f['flow_id']]==selected])
@lru_cache(maxsize=64)
def fixed_schedule(eps,prior_name,budget,particles=256):
    """Greedy open-loop Monte Carlo expected-IG schedule; generated before data.
    Each particle has a latent state from the prior and its own posterior.
    Same class at each step for every particle; no real observations enter.
    """
    rng=random.Random(638177);p0=prior(prior_name)
    truths=rng.choices(STATES,weights=list(p0.values()),k=particles)
    ps=[dict(p0) for _ in truths];schedule=[]
    for _ in range(budget):
        g={x:sum(gain(p,x,eps) for p in ps)/particles for x in IFACES}
        action=max(IFACES,key=lambda x:g[x]);schedule.append(action)
        for i,t in enumerate(truths):
            prob=likelihood(action,t,eps);y=rng.choices(IFACES,weights=list(prob.values()))[0]
            ps[i]=update(ps[i],action,y,eps)
    return tuple(schedule)
def metrics(p,hold,truth,eps):
    loss=brier=top=0.
    for h in hold:
        pr=predict(p,h['old'],eps);y=h['egress']
        loss-=math.log(pr[y]);brier+=sum((pr[i]-int(i==y))**2 for i in IFACES)
        top+=int(max(pr,key=pr.get)==y)
    return dict(logloss=loss/len(hold),brier=brier/len(hold),top1=top/len(hold),
                state_map=max(p,key=p.get),confidence=max(p.values()),
                correct=int(max(p,key=p.get)==truth) if truth in STATES else None,
                state_logloss=-math.log(max(p[truth],1e-300)) if truth in STATES else None)
