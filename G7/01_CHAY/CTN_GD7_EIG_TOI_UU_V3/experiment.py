"""Paired three-method experiment with online selection and raw packet journal."""
import hashlib
import json
from pathlib import Path
import time
import os
import model as M
import backend as B
import restoration as R
from audit_schema import load
from timing import Timeline,seconds

def dump(path, value):
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    temporary.replace(path)

def hashes():
    root=Path(__file__).resolve().parent
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.iterdir()) if p.is_file() and p.suffix in ('.py','.sh','.yml','.md','.json') and p.name!='MANIFEST.json'}

def run(folder,cfg,simulate=False,expected_environment=None,expected_code=None, live_adapter=None):
    epsilon = cfg['epsilon']
    timeline=Timeline();root_span=timeline.span('run');root_span.__enter__()
    current_mode=None;current_step=None
    original_dump=dump
    def record(path,value):
        return timeline.call('file.write',original_dump,path,value,mode=current_mode,step=current_step)[0]
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    metadata=dict(version='CTN-G7-3-T04',config=cfg,code=hashes(),synthetic=simulate,status='INCOMPLETE',start_utc=B.C.utcnow())
    record(folder/'metadata.json',metadata)
    adapter=None;sequence=0;events=[];results={}
    journal=(folder/'packets.jsonl').open('w',buffering=1)
    attempts=(folder/'attempts.jsonl').open('w',buffering=1)
    counts=dict(attempted=0,send_confirmed=0,not_sent=0,send_unknown=0,simulated=0,valid_observations=0,failed=0)
    def attempt_event(value):
        with timeline.span('attempt.write',current_mode,current_step):
            attempts.write(json.dumps(value,allow_nan=False)+'\n');attempts.flush();os.fsync(attempts.fileno())
    def probe(flow,phase,mode,step=0):
        nonlocal sequence
        probe_span=timeline.span('probe',mode,step if step else None);probe_span.__enter__()
        sequence+=1;counts['attempted']+=1
        identity=dict(seq=sequence,phase=phase,mode=mode,step=step,**flow)
        attempt_event(dict(event='START',**identity))
        start=timeline.now();ret=None;failure=None
        # Reset per attempt; exceptions must never inherit evidence from a prior send.
        adapter.last_probe=dict(send_state='SIMULATED' if simulate else 'UNKNOWN',stage='adapter',observation=None)
        try:
            ret,adapter_s=timeline.call('adapter.probe',adapter.probe,flow,mode=mode,step=step if step else None)
            row=dict(**identity,**ret,packet_elapsed_s=adapter_s)
            with timeline.span('packet.write',mode,step if step else None):
                journal.write(json.dumps(row,allow_nan=False)+'\n')
            from audit_schema import packet
            packet(row,B.interfaces(cfg['k']),B.C.D_INGRESSES,'probe result')
            return row
        except BaseException as error:
            failure=error
            raise
        finally:
            detail=adapter.last_probe
            send=detail.get('send_state','UNKNOWN')
            if send not in ('CONFIRMED','NOT_SENT','UNKNOWN','SIMULATED'):send='UNKNOWN'
            counts[dict(CONFIRMED='send_confirmed',NOT_SENT='not_sent',UNKNOWN='send_unknown',SIMULATED='simulated')[send]]+=1
            counts['valid_observations' if failure is None else 'failed']+=1
            attempt_event(dict(event='END',**identity,send_state=send,stage=detail.get('stage','adapter'),
                               observation=ret if ret is not None else detail.get('observation'),
                               sender=detail.get('sender'),
                               outcome='OK' if failure is None else 'FAILED',
                               error=None if failure is None else dict(type=type(failure).__name__,message=str(failure)),
                               attempt_elapsed_s=(timeline.now()-start)/1e9))
            probe_span.__exit__(None,None,None)
    try:
        adapter,_=timeline.call('adapter.init',B.Simulated if simulate else (live_adapter or B.Live),folder,cfg)
        if expected_environment is not None:
            from campaign_guard import signature,require_environment
            require_environment(expected_environment,signature(adapter.environment,simulate))
        if expected_code is not None and hashes()!=expected_code:raise ValueError('Code changed during campaign')
        record(folder/'environment.json',adapter.environment);timeline.call('capture.start',adapter.start)
        (train_pool,hold_pool),preparation=timeline.call('pool.prepare',M.pools,cfg['flow_seed'])
        record(folder/'pools.json',dict(training=train_pool,holdout=hold_pool))
        metadata['pool_preparation_s']=preparation
        metadata['method_order']=M.method_order(cfg['flow_seed']);record(folder/'metadata.json',metadata)
        reference=None;reference_baseline=None
        for mode in metadata['method_order']:
            current_mode=mode;current_step=None
            method_context=timeline.span('method',mode);method_context.__enter__()
            state,configure_s=timeline.call('configure',adapter.configure,mode=mode)
            events.append(dict(mode=mode,phase='before',**state));record(folder/'route_events.json',events)
            baseline_context=timeline.span('baseline',mode);baseline_context.__enter__()
            baseline=[probe(dict(flow_id=0,group='baseline',sport=M.BASE_SPORT,dport=M.BASE_DPORT),'baseline',mode) for _ in range(3)]
            old=baseline[0]['egress']
            if any(r['egress']!=old for r in baseline):raise ValueError('Unstable baseline')
            if reference_baseline is not None and old!=reference_baseline:raise ValueError('Baseline drift between methods')
            reference_baseline=old
            record(folder/f'baseline_{mode}.json',baseline)
            baseline_context.__exit__(None,None,None);baseline_s=seconds(next(x for x in timeline.spans if x['label']=='baseline' and x['mode']==mode))
            sanity_context=timeline.span('sanity',mode);sanity_context.__enter__()
            sanity=[probe(f,'sanity',mode) for f in train_pool[:6]]
            fingerprint=[(r['flow_id'],r['egress']) for r in sanity]
            if reference is not None and fingerprint!=reference:raise ValueError('Sanity mapping drift')
            reference=fingerprint;record(folder/f'sanity_{mode}.json',sanity)
            sanity_context.__exit__(None,None,None)
            sanity_s=seconds(next(x for x in timeline.spans if x['label']=='sanity' and x['mode']==mode))
            init_context=timeline.span('initialization',mode);init_context.__enter__();posterior=M.prior();rng=M.method_rng(cfg['flow_seed'],mode);used=set()
            init_context.__exit__(None,None,None);init_s=seconds(next(x for x in timeline.spans if x['label']=='initialization' and x['mode']==mode))
            rows=[];history={};evidence=M.observation_history(old);selection_total=0.;update_total=0.;capture_total=0.
            training_context=timeline.span('training',mode);training_item=training_context.__enter__()
            for step in range(1,33):
                current_step=step
                select_context=timeline.span('selection',mode,step);selection_item=select_context.__enter__()
                available=[f for f in train_pool if f['flow_id'] not in used]
                flow=M.choose(mode,available,posterior,old,B.interfaces(cfg['k']),rng,evidence,epsilon)
                select_context.__exit__(None,None,None);selection_s=seconds(selection_item);selection_total+=selection_s;used.add(flow['flow_id'])
                measured=probe(flow,'training',mode,step);capture_total+=measured['packet_elapsed_s']
                update_context=timeline.span('update',mode,step);update_item=update_context.__enter__();posterior=M.update_observation(posterior,flow,measured['egress'],evidence,B.interfaces(cfg['k']),epsilon)
                evidence.append((flow,measured['egress']))
                update_context.__exit__(None,None,None);update_s=seconds(update_item);update_total+=update_s
                row=dict(**measured,baseline_egress=old,posterior=dict(posterior),selection_s=selection_s,update_s=update_s)
                rows.append(row)
                record(folder/f'training_{mode}.json',rows)
                if step in M.BUDGETS:
                    history[str(step)]=dict(posterior=dict(posterior),
                                           selection_total_s=selection_total,update_total_s=update_total,capture_total_s=capture_total)
                    history[str(step)]['timing_end_ns']=timeline.now()
                    history[str(step)]['training_elapsed_s']=(history[str(step)]['timing_end_ns']-training_item['start_ns'])/1e9
            training_context.__exit__(None,None,None);current_step=None
            holdout_context=timeline.span('holdout',mode);holdout_context.__enter__()
            held=[probe(flow,'holdout',mode) for flow in hold_pool]
            record(folder/f'holdout_{mode}.json',held)
            holdout_context.__exit__(None,None,None)
            events.append(dict(mode=mode,phase='after',**adapter.inspect_state()));record(folder/'route_events.json',events)
            results[mode]=dict(history=history,configure_s=configure_s,baseline_s=baseline_s,initialization_s=init_s,sanity_s=sanity_s)
            method_context.__exit__(None,None,None)
            record(folder/'histories.json',results)
            print(f"{cfg['k']}-way {cfg['profile']} seed={cfg['flow_seed']} {mode}: 32 training + 24 holdout",flush=True)
        refs=[(r['flow_id'],r['egress']) for r in load(folder/'holdout_sequential.json')]
        for mode in M.METHODS:
            if [(r['flow_id'],r['egress']) for r in load(folder/f'holdout_{mode}.json')]!=refs:
                raise ValueError('Holdout mapping differs between methods')
        metadata['status']='MEASURED'
    except BaseException as error:
        metadata.update(status='FAILED',error=repr(error));raise
    finally:
        # Close any interrupted phase/probe spans before cleanup.
        while len(timeline.stack)>1:
            item=timeline.spans[timeline.stack.pop()]
            if item['end_ns'] is None:item['end_ns']=timeline.now()
        current_mode=None;current_step=None
        cleanup_context=timeline.span('cleanup');cleanup_context.__enter__()
        cleanup_errors=[];cleanup_signals=[]
        with R.deferred_signals(cleanup_signals):
            # Failure to flush a journal must not bypass network restoration.
            for name,handle in (('packets.close',journal),('attempts.close',attempts)):
                try:handle.close()
                except BaseException as error:cleanup_errors.append(dict(step=name,error=repr(error)))
            try:
                if adapter:
                    report,_=timeline.call('adapter.close',adapter.close)
                    timeline.call('restoration.write',R.durable_dump,folder/'restoration.json',report)
            except BaseException as error:
                cleanup_errors.append(dict(step='adapter.close',error=repr(error)))
                report=getattr(error,'report',dict(restored=False,configuration_restored=False,
                                                   errors=[dict(step='adapter.close',message=repr(error))]))
                try:timeline.call('restoration.write',R.durable_dump,folder/'restoration.json',report)
                except BaseException as write_error:cleanup_errors.append(dict(step='restoration.write',error=repr(write_error)))
            if cleanup_errors or cleanup_signals:
                metadata.update(status='RESTORE_FAILED',cleanup_errors=cleanup_errors,cleanup_deferred_signals=cleanup_signals)
            cleanup_context.__exit__(None,None,None)
            root_span.__exit__(None,None,None)
            R.durable_dump(folder/'timing.json',timeline.document())
            physical=counts['simulated'] if simulate else (None if counts['send_unknown'] else counts['send_confirmed'])
            metadata.update(physical_probes=physical,probe_counts=counts,
                            physical_probes_basis='SIMULATED' if simulate else 'SENDTO_ACK',finish_utc=B.C.utcnow());original_dump(folder/'metadata.json',metadata)
        if cleanup_errors or cleanup_signals:raise RuntimeError('Cleanup incomplete; see metadata/restoration.json')
    from audit import audit_run
    try:audit_run(folder,unfinished=True)
    except BaseException as error:
        metadata.update(status='AUDIT_FAILED',error=repr(error));original_dump(folder/'metadata.json',metadata);raise
    metadata['status']='FINISHED';original_dump(folder/'metadata.json',metadata)
    (folder/'FINISHED').write_text('SYNTHETIC\n' if simulate else 'REAL\n')
