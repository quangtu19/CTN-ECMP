"""Real packet adapter and explicitly labeled deterministic offline simulator."""
import hashlib,json,os,platform,time
from pathlib import Path
import ctn_gd6_core as C
import model_v6 as M
C.PREFIX='clab-ctn-ecmp6v6-'
def seed_get():return int(C.docker('r1','sysctl','-n','net.ipv4.fib_multipath_hash_seed').strip())
def seed_set(s):
    C.docker('r1','sysctl','-w',f'net.ipv4.fib_multipath_hash_seed={s}')
    if seed_get()!=s:raise RuntimeError('hash seed readback mismatch')
def expected_hops(state):
    order=M.IFACES[::-1] if state=='ood_reverse' else M.IFACES
    w=dict(zip(M.IFACES,M.WEIGHTS[state]))
    return [dict(gateway=C.VIA[i],dev=i,weight=w[i]) for i in order if w[i]]
def route_json():return json.loads(C.docker('r1','ip','-j','-4','route','show',C.DST_IP+'/32'))
def clean_hops(route):
    if len(route)!=1:raise RuntimeError('Expected exactly one experiment route')
    return [dict(gateway=h['gateway'],dev=h['dev'],weight=int(h.get('weight',1))) for h in route[0].get('nexthops',[])]
def cmd_hops(hops):
    cmd=['ip','-4','route','replace',C.DST_IP+'/32']
    for h in hops:cmd+=['nexthop','via',h['gateway'],'dev',h['dev'],'weight',str(h['weight'])]
    return cmd
class Live:
    synthetic=False
    def __init__(self,out,cfg):
        C.check_tools();C.check_lab();self.cfg=cfg;self.out=out;self.prober=None
        self.original=route_json();self.hops=clean_hops(self.original)
        if not self.hops or any(h['dev'] not in M.IFACES for h in self.hops):raise RuntimeError('Unsupported route; refusing mutation')
        # This isolated lab supports unicast multipath routes without policy-specific attributes.
        if any(k in self.original[0] for k in ('nhid','encap','metrics','expires')):raise RuntimeError('Unsupported original route attributes')
        self.policy=C.policy_get();self.seed=seed_get()
        self.env={'kernel':platform.release(),'python':platform.python_version(),'route':self.original,
                  'policy':self.policy,'hash_seed':self.seed,'source_route':C.check_lab(),
                  'docker_version':C.sh(['docker','version','--format','{{json .}}']).stdout,
                  'containerlab_version':C.sh(['containerlab','version']).stdout,
                  'nodes':{n:json.loads(C.sh(['docker','inspect',C.PREFIX+n]).stdout) for n in ('s','r1','r2','r3','r4','r5','d')}}
    def start(self):
        C.policy_set(1);seed_set(self.cfg['hash_seed']);self.prober=C.Prober(self.out,self.cfg['timeout'])
    def state(self,state):
        seed_set(self.cfg['hash_seed']+1 if state=='ood_reseed' else self.cfg['hash_seed'])
        C.docker('r1',*cmd_hops(expected_hops(state)))
        route=route_json()
        if clean_hops(route)!=expected_hops(state):raise RuntimeError('route readback mismatch')
        if C.policy_get()!='1':raise RuntimeError('hash policy drift')
        time.sleep(.2)
        return {'state':state,'route':route,'hash_seed':seed_get(),'policy':'1','utc':C.utcnow()}
    def probe(self,flow):return self.prober.probe(flow)
    def close(self):
        errors=[]
        if self.prober:
            try:self.prober.close()
            except Exception as e:errors.append(str(e))
        try:
            C.docker('r1',*cmd_hops(self.hops));C.policy_set(self.policy);seed_set(self.seed)
            if clean_hops(route_json())!=self.hops or C.policy_get()!=self.policy:raise RuntimeError('restore verification failed')
        except Exception as e:errors.append(str(e))
        if errors:raise RuntimeError('RESTORE/CAPTURE ERROR: '+'; '.join(errors))
class Simulated:
    synthetic=True
    def __init__(self,out,cfg):self.cfg=cfg;self.env={'SYNTHETIC':True};self.current='equal4'
    def start(self):pass
    def state(self,state):
        self.current=state
        return {'state':state,'synthetic':True,'hash_seed':self.cfg['hash_seed']+(state=='ood_reseed'),'policy':'1',
                'route':[{'nexthops':expected_hops(state)}]}
    def probe(self,f):
        seed=self.cfg['hash_seed']+(self.current=='ood_reseed')
        h=int.from_bytes(hashlib.sha256(f"{seed}:{f['sport']}:{f['dport']}".encode()).digest()[:8],'big')/2**64
        e=next(i for i,(a,b) in M.intervals(self.current).items() if a<=h<b)
        return {'egress':e,'ingress':C.D_INGRESSES[e],'status':'OK'}
    def close(self):pass
