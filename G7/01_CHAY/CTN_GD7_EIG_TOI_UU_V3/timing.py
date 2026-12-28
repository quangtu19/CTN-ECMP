"""Nested monotonic spans. Parents include children; add only siblings."""
from contextlib import contextmanager
import time
import audit_schema as S

SCHEMA='CTN-G7-T04-TIMING'
ATOL=1e-9

class Timeline:
    def __init__(self,clock=None):
        self.clock=clock or time.perf_counter_ns
        self.origin=self.clock();self.spans=[];self.stack=[]
    def now(self):return self.clock()-self.origin
    @contextmanager
    def span(self,label,mode=None,step=None):
        item=dict(id=len(self.spans),parent=self.stack[-1] if self.stack else None,
                  label=label,mode=mode,step=step,start_ns=self.now(),end_ns=None)
        self.spans.append(item);self.stack.append(item['id'])
        try:yield item
        finally:
            if item['end_ns'] is None:
                item['end_ns']=self.now()
            if self.stack and self.stack[-1]==item['id']:self.stack.pop()
    def call(self,label,fn,*args,mode=None,step=None,**kwargs):
        with self.span(label,mode,step) as item:result=fn(*args,**kwargs)
        return result,seconds(item)
    def document(self):
        return dict(schema=SCHEMA,clock='perf_counter_ns',unit='ns',scope='run entry through cleanup; excludes final evidence writes, offline audit, analysis',spans=self.spans)

def seconds(span):return (span['end_ns']-span['start_ns'])/1e9

def close(a,b,message):
    import math
    S.require(math.isclose(a,b,rel_tol=0.,abs_tol=ATOL),message)

def validate(document):
    S.shape(document,('schema','clock','unit','scope','spans'),'timing')
    S.require(document['schema']==SCHEMA and document['clock']=='perf_counter_ns' and document['unit']=='ns','Unsupported timing format')
    spans=document['spans'];S.require(type(spans) is list and bool(spans),'Empty timing spans')
    children={}
    for index,item in enumerate(spans):
        S.shape(item,('id','parent','label','mode','step','start_ns','end_ns'),'timing span')
        for key in ('id','start_ns','end_ns'):S.integer(item[key],'span.'+key)
        S.require(item['id']==index and item['end_ns']>=item['start_ns'],'Invalid timing span order/duration')
        S.require(type(item['label']) is str and bool(item['label']),'Invalid span label')
        S.require(item['mode'] is None or item['mode'] in ('sequential','random','eig'),'Invalid span method')
        if item['step'] is not None:S.integer(item['step'],'span.step',1,32)
        parent=item['parent']
        if index==0:S.require(parent is None and item['label']=='run','Invalid root span')
        else:
            S.integer(parent,'span.parent',0,index-1)
            p=spans[parent]
            S.require(p['start_ns']<=item['start_ns']<=item['end_ns']<=p['end_ns'],'Child outside parent span')
        siblings=children.setdefault(parent,[])
        if siblings:S.require(siblings[-1]['end_ns']<=item['start_ns'],'Overlapping sibling spans')
        siblings.append(item)
    return spans

def one(spans,label,mode=None,step=None):
    matches=[s for s in spans if (s['label'],s['mode'],s['step'])==(label,mode,step)]
    S.require(len(matches)==1,'Missing/duplicate timing span: '+str((label,mode,step)))
    return matches[0]

def cost_contract(n_runs,synthetic):
    return dict(runs=n_runs,data_type='SYNTHETIC_SOFTWARE_ONLY' if synthetic else 'REAL',
                per_method=dict(baseline=3,sanity=6,training=32,holdout=24,total=65),
                per_paired_unit=195,planned_acquisition_probes=n_runs*195,
                real_packets_represented=0 if synthetic else n_runs*195,
                training_prefix_cost='3 baseline + 6 sanity + B training; 24 holdout acquired separately after all 32 training probes',
                budget_prefixes=[dict(budget=b,inference_plus_validation_prefix=9+b,including_offline_holdout=33+b) for b in (2,4,8,16,32)],
                primary_runtime='training_elapsed_s includes selection, update, adapter I/O, journal fsync, validation and current training checkpoint',
                algorithm_runtime='algorithm_total_s = selection_total_s + update_total_s; excludes packet I/O and recording',
                wall_scope='measured_run_s spans run entry through cleanup; excludes timing.json/final metadata writes and offline audit/analysis',
                aggregation='Parent spans include children. Do not add phase totals to their nested components or shared setup to every method.',
                historical_timing='Legacy V3/T01–T03 timers retain their old definitions and are not comparable as end-to-end time.')
