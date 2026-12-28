"""Read-only strict replay, route, packet journal and tcpdump audit."""
import json,math,re,random
from pathlib import Path
import model_v6 as M
import backend_v6 as B
from experiment_v6 import load,plan,method_rng,rr_start,method_order,BUDGETS
PAT=re.compile(r'\s(eth\d+)\s+(Out|In)\s+IP 10\.0\.1\.2\.(\d+) > 10\.0\.99\.2\.(\d+): UDP, length 7')
def require(ok,msg):
    if not ok:raise ValueError(msg)
def close(a,b):return math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-10)
def audit_run(folder,allow_unfinished=False):
    d=Path(folder);meta=load(d/'metadata.json');c=meta['config'];synthetic=meta['synthetic']
    require(meta['restored'],'restore missing')
    require(meta['status'] in (('MEASURED','FINISHED') if allow_unfinished else ('FINISHED',)),'run unfinished')
    if not allow_unfinished:require((d/'FINISHED').read_text().strip()==('SYNTHETIC' if synthetic else 'REAL'),'bad marker')
    packets=[json.loads(x) for x in (d/'packets.jsonl').read_text().splitlines()]
    require(len(packets)==meta['physical_probe_count'],'physical count mismatch')
    for n,r in enumerate(packets,1):
        require(r['seq']==n and r['status']=='OK','invalid packet sequence/status')
        require(r['egress'] in M.IFACES and B.C.D_INGRESSES[r['egress']]==r['ingress'],'R1/D mismatch')
    if not synthetic:
        for fn,direction in [('tcpdump_r1.log','Out'),('tcpdump_d.log','In')]:
            text=(d/fn).read_text();raw=[m for line in text.splitlines() if (m:=PAT.search(line))]
            expected=[(r['egress'] if direction=='Out' else r['ingress'],direction,str(r['sport']),str(r['dport'])) for r in packets]
            require([m.groups() for m in raw]==expected,fn+' raw sequence mismatch')
            require(re.findall(r'# (\d+) packets dropped by kernel',text)==['0'],fn+' drops/footer')
            require(re.findall(r'# (\d+) packets captured',text)==[str(len(packets))],fn+' capture count')
    ev=load(d/'route_events.json')
    for e in ev:
        require(B.clean_hops(e['route'])==B.expected_hops(e['state']),'route content mismatch')
        require(e['hash_seed']==c['hash_seed']+(e['state']=='ood_reseed') and e['policy']=='1','hash mismatch')
    scores=[];expected=[]
    def add(rows,phase,mode='shared'):
        for idx,x in enumerate(rows,1):expected.append((phase,mode,idx if phase=='training' else 0,x['flow_id'],x['sport'],x['dport'],x['egress']))
    if c['kind']=='map':
        data=load(d/'mapping.json');states=['equal4','weighted4','remove_eth3','restored4'];flows=B.C.candidates(c['flow_seed'],c['map_flows'])
        require([e['state'] for e in ev]==['equal4','weighted4','remove_eth3','equal4'],'map route order')
        for st in states:
            rows=data[st];require(len(rows)==len(flows),'mapping length')
            for f,r in zip(flows,rows):require(all(f[k]==r[k] for k in f),'map tuple mismatch')
            add(rows,st)
        require([x['egress'] for x in data['equal4']]==[x['egress'] for x in data['restored4']],'map restore drift')
        matrix=[[0]*4 for _ in range(4)]
        for a,b in zip(data['equal4'],data['remove_eth3']):matrix[M.IFACES.index(a['egress'])][M.IFACES.index(b['egress'])]+=1
        moved=sum(a['egress']!=b['egress'] for a,b in zip(data['equal4'],data['remove_eth3']))
        scores=[{'kind':'map','hash_seed':c['hash_seed'],'flow_seed':c['flow_seed'],'n_flow':len(flows),'changed':moved,'rate':moved/len(flows),'matrix':matrix}]
    else:
        flows,held,available=plan(c);baseline=load(d/'baseline.json')
        require(len(baseline)==len(flows),'baseline length')
        for f,r in zip(flows,baseline):require(all(f[k]==r[k] for k in f),'baseline tuple mismatch')
        base={r['flow_id']:r['egress'] for r in baseline};bmap={r['flow_id']:r for r in baseline};add(baseline,'baseline')
        schedule=list(M.fixed_schedule(c['epsilon'],c['prior'],c['budget']))
        require(schedule==meta['schedule'] and meta['method_order']==method_order(c),'schedule/order mismatch')
        require([e['state'] for e in ev]==['equal4']+['equal4',c['target']]*4,'route order')
        histories=load(d/'histories.json');refs=None
        for mode in meta['method_order']:
            add([bmap[f['flow_id']] for f in available[:8]],'sanity',mode)
            tr=load(d/f'training_{mode}.json');ho=load(d/f'holdout_{mode}.json')
            require(len(tr)==c['budget'] and len(ho)==c['holdout'],'training/holdout length')
            require([{k:r[k] for k in ('flow_id','sport','dport')} for r in ho]==held,'holdout tuples differ')
            require(all(r['old']==base[r['flow_id']] for r in ho),'holdout baseline mismatch')
            holdmap=[r['egress'] for r in ho]
            if refs is not None:require(holdmap==refs,'holdout drift')
            refs=holdmap;p=M.prior(c['prior']);used=set();rng=method_rng(c,mode);mask_rng=random.Random(c['flow_seed']*99991+51);sur=0.;nv=0
            for step,r in enumerate(tr,1):
                f=M.choose(mode,[f for f in available if f['flow_id'] not in used],base,p,c['epsilon'],rng,step,schedule,rr_start(c))
                require(all(r[k]==f[k] for k in f) and r['step']==step,'selection/tuple mismatch')
                require(r['old']==base[f['flow_id']],'old egress mismatch');used.add(f['flow_id'])
                masked=mask_rng.random()<c.get('mask_rate',0);require(r['masked']==masked,'mask replay')
                if not masked:
                    sur-=math.log(M.predict(p,r['old'],c['epsilon'])[r['egress']]);nv+=1
                    p=M.update(p,r['old'],r['egress'],c['epsilon'])
                require(all(close(p[s],r['posterior'][s]) for s in M.STATES),'posterior replay')
                require(r['n_observed']==nv and (r['mean_surprise'] is None if not nv else close(r['mean_surprise'],sur/nv)),'surprise replay')
                if step in BUDGETS:
                    h=histories[mode][str(step)];require(all(close(h['posterior'][s],p[s]) for s in M.STATES),'history replay')
                    require(h['n_observed']==nv and (h['mean_surprise'] is None if not nv else close(h['mean_surprise'],sur/nv)),'history surprise')
                    metrics=M.metrics(p,ho,c['target'],c['epsilon'])
                    oracle=M.metrics({s:float(s==c['target']) for s in M.STATES},ho,c['target'],c['epsilon']) if c['target'] in M.STATES else None
                    scores.append({'kind':'fixed','hash_seed':c['hash_seed'],'flow_seed':c['flow_seed'],'target':c['target'],'epsilon':c['epsilon'],'prior':c['prior'],'mask_rate':c.get('mask_rate',0),'mode':mode,'budget':step,'observed':nv,'mean_surprise':sur/nv if nv else None,'elapsed_s':h['elapsed_s'],**metrics,'oracle_logloss':oracle['logloss'] if oracle else None,'oracle_brier':oracle['brier'] if oracle else None})
            add(tr,'training',mode);add(ho,'holdout',mode)
    actual=[(r['phase'],r['method'],r['step'],r['flow_id'],r['sport'],r['dport'],r['egress']) for r in packets]
    require(actual==expected,'packet journal differs from experiment data')
    for r in scores:r.update(run=d.name,synthetic=synthetic,physical_probes=len(packets))
    return scores
