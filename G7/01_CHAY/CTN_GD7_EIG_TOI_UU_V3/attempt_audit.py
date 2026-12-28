"""Reconcile attempt events for a FINISHED T02 run; failures are never scored."""
import audit_schema as S

IDENTITY={'seq','phase','mode','step','flow_id','group','sport','dport'}
END_FIELDS=IDENTITY | {'event','send_state','stage','observation','sender','outcome','error','attempt_elapsed_s'}

def audit_attempts(folder,md,packets):
    rows=[S.loads(line,f'attempts.jsonl:{i}') for i,line in enumerate((folder/'attempts.jsonl').read_text().splitlines(),1)]
    S.require(len(rows)==2*len(packets),'Attempt event count mismatch')
    expected=dict(attempted=len(packets),send_confirmed=0,not_sent=0,send_unknown=0,
                  simulated=0,valid_observations=len(packets),failed=0)
    state='SIMULATED' if md['synthetic'] else 'CONFIRMED'
    expected['simulated' if md['synthetic'] else 'send_confirmed']=len(packets)
    S.shape(md['probe_counts'],expected,'probe_counts')
    for key,value in md['probe_counts'].items():S.integer(value,'probe_counts.'+key)
    S.require(md['probe_counts']==expected,'Probe counters mismatch')
    S.require(md['physical_probes_basis']==('SIMULATED' if md['synthetic'] else 'SENDTO_ACK'),'Send basis mismatch')
    for i,packet in enumerate(packets):
        start,end=rows[2*i:2*i+2]
        S.shape(start,IDENTITY|{'event'},'attempt START')
        S.shape(end,END_FIELDS,'attempt END')
        S.require(start['event']=='START' and end['event']=='END','Attempt order mismatch')
        for event in (start,end):
            for key in ('seq','step','flow_id','sport','dport'):S.integer(event[key],'attempt.'+key)
            S.require({k:event[k] for k in IDENTITY}=={k:packet[k] for k in IDENTITY},'Attempt identity mismatch')
        S.require(end['send_state']==state and end['outcome']=='OK' and end['error'] is None,'Failed/unknown attempt in FINISHED run')
        S.require(type(end['stage']) is str and bool(end['stage']),'Invalid attempt stage')
        if not md['synthetic']:
            S.shape(end['sender'],('returncode','stdout','stderr'),'sender')
            S.require(type(end['sender']['returncode']) is int and end['sender']['returncode']==0,'Sender returncode mismatch')
            from packet_core import SEND_ACK
            S.require(type(end['sender']['stdout']) is str and SEND_ACK in end['sender']['stdout'].splitlines(),'Sender acknowledgement missing')
            S.require(type(end['sender']['stderr']) is str,'Invalid sender stderr')
        S.require(end['observation']=={k:packet[k] for k in ('egress','ingress','status')},'Attempt observation mismatch')
        S.nonnegative(end['attempt_elapsed_s'],'attempt elapsed')
        S.require(end['attempt_elapsed_s']>=packet['packet_elapsed_s'],'Attempt duration shorter than packet timer')
