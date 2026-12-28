"""Independent reconciliation of persisted timers with monotonic span evidence."""
import math
import model as M
import audit_schema as S
from timing import validate,one,seconds,close

def audit_timing(folder,md,histories,packets):
    spans=validate(S.load(folder/'timing.json'));result={}
    root=spans[0]
    allowed={'run','method','configure','baseline','sanity','initialization','training','holdout',
             'probe','adapter.probe','selection','update','attempt.write','packet.write','file.write',
             'adapter.init','capture.start','pool.prepare','cleanup','adapter.close','restoration.write'}
    S.require(all(s['label'] in allowed for s in spans),'Unknown timing label')
    for label in ('adapter.init','capture.start','pool.prepare','cleanup'):
        S.require(one(spans,label)['parent']==0,'Shared span outside run root')
    pool=one(spans,'pool.prepare');close(md['pool_preparation_s'],seconds(pool),'Pool timer mismatch')
    cleanup=one(spans,'cleanup')
    S.require(one(spans,'adapter.close')['parent']==cleanup['id'],'Restore outside cleanup')
    probes=[s for s in spans if s['label']=='probe'];S.require(len(probes)==len(packets),'Probe timing count mismatch')
    for probe,packet in zip(probes,packets):
        phase=spans[probe['parent']]
        S.require(phase['label']==packet['phase'] and phase['mode']==packet['mode'],'Probe phase/method mismatch')
        S.require(probe['step']==(packet['step'] or None),'Probe step mismatch')
        children=[s for s in spans if s['parent']==probe['id']]
        S.require([s['label'] for s in children]==['attempt.write','adapter.probe','packet.write','attempt.write'],'Probe timing component order mismatch')
        close(packet['packet_elapsed_s'],seconds(children[1]),'Adapter timer mismatch')
    for mode in M.METHODS:
        method=one(spans,'method',mode)
        S.require(method['parent']==0,'Method outside run root')
        phases=[one(spans,label,mode) for label in ('configure','baseline','sanity','initialization','training','holdout')]
        S.require(all(p['parent']==method['id'] for p in phases),'Invalid phase ownership')
        S.require(all(a['end_ns']<=b['start_ns'] for a,b in zip(phases,phases[1:])),'Method phases out of order')
        h=histories[mode]
        for label,key in [('configure','configure_s'),('baseline','baseline_s'),('sanity','sanity_s'),('initialization','initialization_s')]:
            close(h[key],seconds(one(spans,label,mode)),'Phase timer mismatch '+key)
        training=one(spans,'training',mode)
        holdout=one(spans,'holdout',mode)
        for phase,n in [('baseline',3),('sanity',6),('training',32),('holdout',24)]:
            item=one(spans,phase,mode);S.require(sum(p['parent']==item['id'] for p in probes)==n,'Phase probe count mismatch')
        for step in range(1,33):
            for label in ('selection','update','probe','file.write'):
                S.require(one(spans,label,mode,step)['parent']==training['id'],'Invalid training component ownership')
            a,b,c,d=(one(spans,label,mode,step) for label in ('selection','probe','update','file.write'))
            S.require(a['end_ns']<=b['start_ns'] and b['end_ns']<=c['start_ns'] and c['end_ns']<=d['start_ns'],'Training step out of order')
        rows=S.load(folder/f'training_{mode}.json')
        for step,row in enumerate(rows,1):
            close(row['selection_s'],seconds(one(spans,'selection',mode,step)),'Selection row timer mismatch')
            close(row['update_s'],seconds(one(spans,'update',mode,step)),'Update row timer mismatch')
        previous=training['start_ns']
        for budget in M.BUDGETS:
            prefix=h['history'][str(budget)];end=prefix['timing_end_ns']
            checkpoint=one(spans,'file.write',mode,budget)
            S.require(previous<=end<=training['end_ns'] and checkpoint['end_ns']<=end,'Invalid/nonmonotonic prefix boundary')
            if budget<32:S.require(end<=one(spans,'selection',mode,budget+1)['start_ns'],'Prefix includes future acquisition')
            previous=end
            elapsed=(end-training['start_ns'])/1e9
            close(prefix['training_elapsed_s'],elapsed,'Training elapsed mismatch')
            leaves=[s for s in spans if s['mode']==mode and s['step'] is not None and s['step']<=budget and training['start_ns']<=s['start_ns'] and s['end_ns']<=end]
            totals={label:math.fsum(seconds(s) for s in leaves if s['label']==label) for label in ('selection','update','adapter.probe','attempt.write','packet.write','file.write')}
            for label,key in [('selection','selection_total_s'),('update','update_total_s'),('adapter.probe','capture_total_s')]:
                close(prefix[key],totals[label],'Timing aggregate mismatch')
            record=totals['attempt.write']+totals['packet.write']+totals['file.write']
            algorithm=totals['selection']+totals['update'];component=algorithm+totals['adapter.probe']+record
            S.require(component<=elapsed+1e-9,'Components exceed measured training elapsed')
            result[(mode,budget)]=dict(sanity_s=h['sanity_s'],algorithm_total_s=algorithm,recording_total_s=record,
                training_other_s=max(0.,elapsed-component),holdout_s=seconds(holdout),method_total_s=seconds(method),
                measured_run_s=seconds(root),cleanup_s=seconds(cleanup),adapter_init_shared_s=seconds(one(spans,'adapter.init')),
                capture_start_shared_s=seconds(one(spans,'capture.start')),timing_contract='T04')
    # The root and method parents account for gaps without charging them twice.
    return result
