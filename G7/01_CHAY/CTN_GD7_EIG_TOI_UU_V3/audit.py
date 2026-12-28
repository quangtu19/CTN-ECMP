"""Replay candidate selection, posterior, ground truth and raw capture order."""
import math
import re
from pathlib import Path
import model_reference as M
import backend as B
import audit_schema as S
from audit_schema import load, require
from likelihood_plan import ARM_EPSILONS
PAT=re.compile(r'(?:^|\s)(eth\d+)\s+(Out|In)\s+IP 10\.0\.1\.2\.(\d+) > 10\.0\.99\.2\.(\d+):')

def audit_run(folder,unfinished=False):
    d=Path(folder);md=load(d/'metadata.json');S.metadata(md);cfg=md['config'];synthetic=md['synthetic']
    epsilon = cfg['epsilon']
    require(epsilon in ARM_EPSILONS and cfg['budget']==32 and cfg['k'] in (2,4) and cfg['profile'] in M.PROFILES,'Unsupported config')
    require(md['status'] in (('MEASURED','FINISHED') if unfinished else ('FINISHED',)),'Unfinished metadata')
    if not unfinished:require((d/'FINISHED').read_text().strip()==('SYNTHETIC' if synthetic else 'REAL'),'Marker mismatch')
    restored=load(d/'restoration.json');require(restored['restored'] is True,'Missing restoration boolean')
    if synthetic:require(restored.get('synthetic') is True,'Synthetic restoration mismatch')
    env=load(d/'environment.json')
    if not synthetic:
        require(B.hops(restored['route'])==B.hops(env['route']) and restored['sysctls']==env['sysctls'],'Snapshot restoration mismatch')
        if md['version'] in ('CTN-G7-3-T03','CTN-G7-3-T04'):
            import restoration as R
            require(R.canonical_route(restored['route'])==R.canonical_route(env['route']),'Full supported route restoration mismatch')
            R.validate_sysctls(restored['sysctls'])
            require(restored.get('configuration_restored') is True and restored.get('errors')==[] and restored.get('deferred_signals')==[], 'Incomplete restoration evidence')
            expected_steps=['capture.close','route.restore']+['sysctl.restore.'+n for n in R.SYSCTLS]+['route.readback']+['sysctl.readback.'+n for n in R.SYSCTLS]+['route.compare']
            require(restored.get('steps')==[dict(step=n,ok=True) for n in expected_steps],'Missing/failed restoration steps')
            snapshot=load(d/'recovery_snapshot.json')
            require(snapshot.get('format')=='CTN-G7-T03-RECOVERY' and snapshot.get('prefix')==B.C.PREFIX,'Invalid recovery snapshot format/lab')
            node=env['nodes']['r1'][0]
            require(snapshot['r1_id']==node['Id'] and snapshot['r1_image']==node['Image'] and snapshot['kernel']==env['kernel'],'Recovery snapshot identity mismatch')
            require(R.canonical_route(snapshot['route'])==R.canonical_route(env['route']) and snapshot['sysctls']==env['sysctls'],'Recovery snapshot mismatch')
    require(md['method_order']==M.method_order(cfg['flow_seed']),'Method order mismatch')
    pool,hold=M.pools(cfg['flow_seed']);stored_pools=load(d/'pools.json')
    S.shape(stored_pools,('training','holdout'),'pools')
    for name,rows in stored_pools.items():
        require(type(rows) is list,'Pool must be array')
        for row in rows:
            S.shape(row,('flow_id','group','sport','dport'),'pool.'+name);S.flow(row,'pool.'+name)
    require(stored_pools==dict(training=pool,holdout=hold),'Candidate pools mismatch')
    require(not ({(f['sport'],f['dport']) for f in pool} & {(f['sport'],f['dport']) for f in hold}),'Train/holdout overlap')
    packets=[S.loads(line,f'packets.jsonl:{i}') for i,line in enumerate((d/'packets.jsonl').read_text().splitlines(),1)]
    require(len(packets)==md['physical_probes']==195,'Physical packet count mismatch')
    for i,row in enumerate(packets,1):
        S.packet(row,B.interfaces(cfg['k']),B.C.D_INGRESSES,f'packets.jsonl:{i}')
        require(row['seq']==i and row['status']=='OK','Packet sequence/status mismatch')
        require(row['egress'] in B.interfaces(cfg['k']) and row['ingress']==B.C.D_INGRESSES[row['egress']],'Branch/ingress mismatch')
    if md['version'] in ('CTN-G7-3-T02','CTN-G7-3-T03','CTN-G7-3-T04'):
        from attempt_audit import audit_attempts
        audit_attempts(d,md,packets)
    if not synthetic:
        for filename,direction in [('tcpdump_r1.log','Out'),('tcpdump_d.log','In')]:
            text=(d/filename).read_text();raw=[m.groups() for line in text.splitlines() if (m:=PAT.search(line))]
            expected=[(r['egress'] if direction=='Out' else r['ingress'],direction,str(r['sport']),str(r['dport'])) for r in packets]
            require(raw==expected,'Raw capture sequence mismatch '+filename)
            require(re.findall(r'# (\d+) packets dropped by kernel',text)==['0'],'Capture drops/footer '+filename)
            require(re.findall(r'# (\d+) packets captured',text)==['195'],'Capture count '+filename)
    events=load(d/'route_events.json');require([(e['mode'],e['phase']) for e in events]==[(m,p) for m in md['method_order'] for p in ('before','after')],'Route order mismatch')
    for e in events:
        S.integer(e['hash_seed'],'route_event.hash_seed',1,2**32-1)
        require(B.hops(e['route'])==B.expected_hops(cfg['k']),'Route mismatch')
        require(e['policy']=='3' and e['fields']==str(M.PROFILES[cfg['profile']]) and e['hash_seed']==cfg['hash_seed'],'Ground truth mismatch')
    timed=md['version']=='CTN-G7-3-T04'
    histories=load(d/'histories.json');S.histories(histories,timed=timed);expected=[];summary=[];reference=None;holdref=None;reference_baseline=None
    if timed:
        from timing_audit import audit_timing
        timing_scores=audit_timing(d,md,histories,packets)
    def add(rows,phase,mode):
        for position,r in enumerate(rows,1):
            require(r['phase']==phase and r['mode']==mode and r['step']==(position if phase=='training' else 0),'Phase/method/step mismatch')
            # These common fields are round-tripped from the same measured row.
            # Exact comparison is intentional, including packet_elapsed_s.
            expected.append({k:r[k] for k in S.PACKET_FIELDS})
    def phase_rows(phase,mode):
        rows=load(d/f'{phase}_{mode}.json')
        require(type(rows) is list,'Phase rows must be array')
        for i,row in enumerate(rows,1):
            S.packet(row,B.interfaces(cfg['k']),B.C.D_INGRESSES,
                     f'{phase}_{mode}.json:{i}',training=phase=='training')
        return rows
    def match(flow,row):return all(row[k]==v for k,v in flow.items())
    for mode in md['method_order']:
        base=phase_rows('baseline',mode);require(len(base)==3,'Baseline length')
        require(all(match(dict(flow_id=0,group='baseline',sport=M.BASE_SPORT,dport=M.BASE_DPORT),r) for r in base),'Baseline tuple')
        old=base[0]['egress'];require(all(r['egress']==old for r in base),'Baseline unstable')
        if reference_baseline is not None:require(old==reference_baseline,'Baseline drift between methods')
        reference_baseline=old;add(base,'baseline',mode)
        sanity=phase_rows('sanity',mode);require(len(sanity)==6 and all(match(f,r) for f,r in zip(pool[:6],sanity)),'Sanity tuples')
        mapping=[r['egress'] for r in sanity]
        if reference is not None:require(mapping==reference,'Sanity drift')
        reference=mapping;add(sanity,'sanity',mode)
        tr=phase_rows('training',mode);ho=phase_rows('holdout',mode)
        require(len(tr)==32 and len(ho)==24,'Training/holdout length')
        require(all(match(f,r) for f,r in zip(hold,ho)),'Holdout tuple mismatch')
        mapping=[r['egress'] for r in ho]
        if holdref is not None:require(mapping==holdref,'Holdout drift')
        holdref=mapping;post=M.prior();used=set();rng=M.method_rng(cfg['flow_seed'],mode);selection=update_time=capture=0.
        first95=None;first95_correct=None;seen=set();full_at=None;evidence=M.observation_history(old)
        for step,row in enumerate(tr,1):
            chosen=M.choose(mode,[f for f in pool if f['flow_id'] not in used],post,old,B.interfaces(cfg['k']),rng,evidence,epsilon)
            require(match(chosen,row) and row['step']==step and row['baseline_egress']==old,'Selection replay mismatch')
            used.add(chosen['flow_id']);seen.add(row['egress'])
            if full_at is None and len(seen)==cfg['k']:full_at=step
            post=M.update_observation(post,chosen,row['egress'],evidence,B.interfaces(cfg['k']),epsilon)
            evidence.append((chosen,row['egress']))
            require(all(math.isclose(post[h],row['posterior'][h],rel_tol=0.,abs_tol=S.POSTERIOR_ATOL) for h in post),'Posterior replay mismatch')
            if first95 is None and max(post.values())>=.95:
                first95=step;first95_correct=int(M.map_decision(post)[0]==M.TRUTH[cfg['profile']])
            for name in ('selection_s','update_s','packet_elapsed_s'):require(math.isfinite(row[name]) and row[name]>=0,'Invalid timing')
            selection+=row['selection_s'];update_time+=row['update_s'];capture+=row['packet_elapsed_s']
            if step in M.BUDGETS:
                history=histories[mode]['history'][str(step)]
                require(math.isfinite(history['training_elapsed_s']) and history['training_elapsed_s']>=0,'Invalid elapsed time')
                require(all(math.isclose(post[h],history['posterior'][h],rel_tol=0.,abs_tol=S.POSTERIOR_ATOL) for h in post),'Prefix posterior mismatch')
                for key,v in [('selection_total_s',selection),('update_total_s',update_time),('capture_total_s',capture)]:
                    require(math.isclose(history[key],v,rel_tol=0.,abs_tol=S.TIMER_SUM_ATOL),'Timing aggregate mismatch')
                score=M.scores(post,ho,old,B.interfaces(cfg['k']),M.TRUTH[cfg['profile']],evidence,epsilon)
                summary.append(dict(k=cfg['k'],profile=cfg['profile'],hash_seed=cfg['hash_seed'],flow_seed=cfg['flow_seed'],
                                    mode=mode,budget=step,n_branches=len(seen),coverage=len(seen)/cfg['k'],
                                    first_all_branches=full_at,retrospective_first95=first95,correct_at_first95=first95_correct,
                                    configure_s=histories[mode]['configure_s'],baseline_s=histories[mode]['baseline_s'],
                                    initialization_s=histories[mode]['initialization_s'],pool_preparation_shared_s=md['pool_preparation_s'],
                                    **{k:v for k,v in history.items() if k not in ('posterior','timing_end_ns')},**score,
                                    **(timing_scores[(mode,step)] if timed else {})))
        add(tr,'training',mode);add(ho,'holdout',mode)
    require(packets==expected,'Experiment/journal mismatch (all shared packet fields)')
    for r in summary:r.update(run=d.name,synthetic=synthetic,physical_probes=len(packets))
    return summary
