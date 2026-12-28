"""Supported lab-route contract and durable recovery evidence, no shell strings."""
import contextlib
import json
import os
from pathlib import Path
import re
import signal
import threading
import audit_schema as S
import packet_core as C

SYSCTLS=('fib_multipath_hash_fields','fib_multipath_hash_seed','fib_multipath_hash_policy')
ROUTE_KEYS={'dst','type','table','protocol','scope','flags','nexthops'}

def canonical_route(routes):
    S.require(type(routes) is list and len(routes)==1,'Expected exactly one experiment route')
    route=routes[0]
    S.shape(route,('dst','nexthops'),'route',exact=False)
    S.require(set(route)<=ROUTE_KEYS,'Unsupported route attributes: '+str(set(route)-ROUTE_KEYS))
    S.require(route['dst'] in (C.DST_IP,C.DST_IP+'/32'),'Unexpected destination')
    S.require(route.get('type','unicast')=='unicast','Unsupported route type')
    S.require(route.get('table','main') in ('main',254),'Only main routing table supported')
    S.require(route.get('scope','global') in ('global','universe'),'Only global route scope supported')
    S.require(route.get('flags',[])==[],'Unsupported route flags')
    proto=route.get('protocol','boot')
    S.require(type(proto) is str and re.fullmatch(r'[A-Za-z0-9_-]+',proto) is not None,'Unsupported protocol representation')
    # iproute2 names the common numeric protocol identifiers on readback.
    proto={'0':'unspec','1':'redirect','2':'kernel','3':'boot','4':'static'}.get(proto,proto)
    S.require(proto in ('boot','static'),'Only boot/static lab route protocol supported')
    hops=route['nexthops']
    S.require(type(hops) is list and len(hops) in (2,4),'Expected two or four next hops')
    result=[]
    for hop in hops:
        S.shape(hop,('dev','gateway'),'nexthop',exact=False)
        S.require(set(hop)<={'dev','gateway','weight','flags'},'Unsupported nexthop attributes')
        dev=hop['dev'];S.require(type(dev) is str and dev in C.IFACES,'Unsupported nexthop interface')
        S.require(hop['gateway']==C.VIA[dev],'Unexpected nexthop gateway')
        S.require(hop.get('flags',[])==[],'Unsupported nexthop flags')
        weight=hop.get('weight',1);S.integer(weight,'nexthop.weight',1,256)
        result.append(dict(dev=dev,gateway=hop['gateway'],weight=weight))
    S.require(len({h['dev'] for h in result})==len(result),'Duplicate nexthop interface')
    return dict(dst=C.DST_IP+'/32',type='unicast',table='main',protocol=proto,scope='global',nexthops=result)

def restore_command(routes):
    r=canonical_route(routes)
    args=['ip','-4','route','replace','unicast',r['dst'],'table','main','proto',r['protocol'],'scope','global']
    for hop in r['nexthops']:
        args+=['nexthop','via',hop['gateway'],'dev',hop['dev'],'weight',str(hop['weight'])]
    return args

def validate_sysctls(values):
    S.shape(values,SYSCTLS,'snapshot sysctls')
    for name,value in values.items():
        S.require(type(value) is str and value.isascii() and value.isdigit(),'Invalid snapshot sysctl '+name)
        limit=3 if name.endswith('policy') else (511 if name.endswith('fields') else 2**32-1)
        S.require(0<=int(value)<=limit,'Snapshot sysctl outside supported range '+name)

def durable_dump(path,value):
    path=Path(path);temp=path.with_suffix(path.suffix+'.tmp')
    with temp.open('w') as handle:
        json.dump(value,handle,ensure_ascii=False,indent=2,allow_nan=False);handle.write('\n')
        handle.flush();os.fsync(handle.fileno())
    temp.replace(path)
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)

class RestoreError(RuntimeError):
    def __init__(self,report):
        self.report=report
        super().__init__('Restoration incomplete; see restoration report: '+str(report['errors']))

@contextlib.contextmanager
def deferred_signals(record):
    """Finish bounded cleanup after a second SIGINT/SIGTERM; retain the request."""
    previous={}
    def defer(signum,frame):record.append(signal.Signals(signum).name)
    if threading.current_thread() is threading.main_thread():
        for sig in (signal.SIGINT,signal.SIGTERM):
            previous[sig]=signal.getsignal(sig);signal.signal(sig,defer)
    try:yield
    finally:
        for sig,handler in previous.items():signal.signal(sig,handler)

def restore_snapshot(route,sysctls,route_get,sys_get,sys_set,run_route,close_capture=None,report_path=None):
    canonical=canonical_route(route);validate_sysctls(sysctls)
    report=dict(restored=False,configuration_restored=False,steps=[],errors=[],deferred_signals=[],route=None,sysctls={})
    def action(name,call):
        try:
            result=call();report['steps'].append(dict(step=name,ok=True));return result
        except BaseException as error:
            detail=dict(step=name,type=type(error).__name__,message=str(error))
            report['steps'].append(dict(step=name,ok=False));report['errors'].append(detail)
            return None
    with deferred_signals(report['deferred_signals']):
        if close_capture:action('capture.close',close_capture)
        action('route.restore',lambda:run_route(*restore_command(route)))
        # Each knob is attempted even when route restore or another knob fails.
        for name in SYSCTLS:action('sysctl.restore.'+name,lambda n=name:sys_set(n,sysctls[n]))
        report['route']=action('route.readback',route_get)
        for name in SYSCTLS:report['sysctls'][name]=action('sysctl.readback.'+name,lambda n=name:sys_get(n))
        def route_matches():
            S.require(canonical_route(report['route'])==canonical,'Restored route mismatch (all supported attributes)')
            return True
        route_ok=action('route.compare',route_matches)
        sys_ok=report['sysctls']==sysctls
        if not sys_ok:report['errors'].append(dict(step='sysctl.compare',type='ValueError',message='Restored sysctl mismatch'))
        report['configuration_restored']=bool(route_ok and sys_ok)
        report['restored']=report['configuration_restored'] and not report['errors'] and not report['deferred_signals']
        if report_path:durable_dump(report_path,report)
    if not report['restored']:raise RestoreError(report)
    return report
