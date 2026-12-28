"""Sequential fixed-budget four-policy experiment with durable packet journal."""
import hashlib,json,math,random,time
from pathlib import Path
import model_v6 as M
import backend_v6 as B
import ctn_gd6_core as C
BUDGETS=(2,4,8,12)
def dump(p,x):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+'\n');tmp.replace(p)
def load(p):return json.loads(p.read_text())
def code_hashes():
    root=Path(__file__).parent
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.iterdir()) if p.suffix in ('.py','.sh','.yml')}
def plan(cfg):
    flows=C.candidates(cfg['flow_seed']+100000,cfg['catalog'])
    random.Random(cfg['flow_seed']*101+17).shuffle(flows)
    return flows,flows[:cfg['holdout']],flows[cfg['holdout']:]
def method_rng(cfg,mode):return random.Random(cfg['flow_seed']*2399+M.METHODS.index(mode)*100003+31)
def rr_start(cfg):return cfg['flow_seed']%4
def method_order(cfg):
    # Four cyclic rotations; every method occupies every position over 4 seeds.
    k=cfg['flow_seed']%4;return list(M.METHODS[k:]+M.METHODS[:k])
def validate_cfg(c):
    assert c['target'] in M.WEIGHTS
    assert 48<=c['catalog']<=1000 and 8<=c['holdout']<=c['catalog']//2
    assert c['budget']==12 and c['catalog']-c['holdout']>=12
    assert 0<c['epsilon']<1 and c['prior'] in ('uniform','stable')
    assert 0<c['hash_seed']<2**32-1 and c['flow_seed']>=0
    assert .3<=c['timeout']<=10 and 0<=c.get('mask_rate',0)<1
    assert c['kind'] in ('fixed','map')
def run(out,cfg,simulate=False):
    validate_cfg(cfg);out=Path(out);out.mkdir(parents=True,exist_ok=False)
    meta={'format':'CTN-V6.1','status':'INCOMPLETE','synthetic':simulate,'config':cfg,'code':code_hashes(),'start_utc':C.utcnow()}
    dump(out/'metadata.json',meta)
    backend=None;journal=(out/'packets.jsonl').open('w',buffering=1);events=[];seq=0
    def event(state):
        x=backend.state(state);events.append(x);dump(out/'route_events.json',events)
    def probe(f,phase,method='shared',step=0):
        nonlocal seq
        seq+=1;t=time.monotonic();obs=backend.probe(f)
        row={'seq':seq,'phase':phase,'method':method,'step':step,**f,**obs,'elapsed_s':time.monotonic()-t,'utc':C.utcnow()}
        journal.write(json.dumps(row,allow_nan=False)+'\n')
        if obs['status']!='OK':raise RuntimeError(f'Invalid probe {seq}: {obs}; run retained as FAILED, no silent exclusion')
        return {**f,**obs}
    try:
        backend=(B.Simulated if simulate else B.Live)(out,cfg)
        dump(out/'environment.json',backend.env);backend.start()
        if cfg['kind']=='map':
            flows=C.candidates(cfg['flow_seed'],cfg['map_flows']);data={}
            for state in ('equal4','weighted4','remove_eth3','restored4'):
                event('equal4' if state=='restored4' else state)
                data[state]=[probe(f,state) for f in flows]
                dump(out/'mapping.json',data)
            if [x['egress'] for x in data['equal4']]!=[x['egress'] for x in data['restored4']]:raise RuntimeError('restoration drift')
        else:
            flows,held,available=plan(cfg);event('equal4')
            baseline=[probe(f,'baseline') for f in flows];dump(out/'baseline.json',baseline)
            base={r['flow_id']:r['egress'] for r in baseline}
            if any(sum(base[f['flow_id']]==i for f in available)<3 for i in M.IFACES):raise RuntimeError('Insufficient training catalog class coverage')
            schedule=list(M.fixed_schedule(cfg['epsilon'],cfg['prior'],cfg['budget']))
            meta.update(schedule=schedule,method_order=method_order(cfg));dump(out/'metadata.json',meta)
            outputs={}
            for mode in meta['method_order']:
                event('equal4')
                # Sanity checks deliberately use only training candidates, not held-out flows.
                for f in available[:8]:
                    if probe(f,'sanity',mode)['egress']!=base[f['flow_id']]:raise RuntimeError('baseline drift')
                event(cfg['target']);p=M.prior(cfg['prior']);rng=method_rng(cfg,mode);used=set();rows=[];history={};surprise=0.;nvalid=0
                mask_rng=random.Random(cfg['flow_seed']*99991+51) # paired missingness schedule, after successful physical capture
                start=time.monotonic()
                for step in range(1,cfg['budget']+1):
                    poss=[f for f in available if f['flow_id'] not in used]
                    f=M.choose(mode,poss,base,p,cfg['epsilon'],rng,step,schedule,rr_start(cfg));used.add(f['flow_id'])
                    obs=probe(f,'training',mode,step);old=base[f['flow_id']]
                    masked=mask_rng.random()<cfg.get('mask_rate',0)
                    if not masked:
                        surprise-=math.log(M.predict(p,old,cfg['epsilon'])[obs['egress']]);nvalid+=1
                        p=M.update(p,old,obs['egress'],cfg['epsilon'])
                    row={**obs,'step':step,'old':old,'masked':masked,'posterior':dict(p),'n_observed':nvalid,'mean_surprise':surprise/nvalid if nvalid else None}
                    rows.append(row)
                    if step in BUDGETS:history[str(step)]={'posterior':dict(p),'n_observed':nvalid,'mean_surprise':surprise/nvalid if nvalid else None,'elapsed_s':time.monotonic()-start}
                    dump(out/f'training_{mode}.json',rows)
                ho=[{**probe(f,'holdout',mode),'old':base[f['flow_id']]} for f in held]
                dump(out/f'holdout_{mode}.json',ho)
                outputs[mode]={'history':history,'training':rows,'holdout':ho}
                print(f"  {cfg['target']} {mode}: 12 training + {len(ho)} holdout",flush=True)
            refs=[(x['flow_id'],x['egress']) for x in outputs['random']['holdout']]
            if any([(x['flow_id'],x['egress']) for x in v['holdout']]!=refs for v in outputs.values()):raise RuntimeError('holdout cross-method drift')
            dump(out/'histories.json',{k:v['history'] for k,v in outputs.items()})
        meta['status']='MEASURED'
    except BaseException as e:
        meta['status']='FAILED';meta['error']=repr(e);raise
    finally:
        journal.close()
        try:
            if backend:backend.close()
            meta['restored']=True
        except BaseException as e:
            meta['status']='RESTORE_FAILED';meta['restore_error']=repr(e);dump(out/'metadata.json',meta);raise
        finally:
            meta['finish_utc']=C.utcnow();meta['physical_probe_count']=seq;dump(out/'metadata.json',meta)
    # Close captures before audit: footer must be present, zero drops required.
    from audit_v6 import audit_run
    try:audit_run(out,allow_unfinished=True)
    except Exception as e:
        meta['status']='AUDIT_FAILED';meta['error']=repr(e);dump(out/'metadata.json',meta);raise
    meta['status']='FINISHED';dump(out/'metadata.json',meta);(out/'FINISHED').write_text('SYNTHETIC\n' if simulate else 'REAL\n')
