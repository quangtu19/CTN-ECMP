"""Isolated Linux lab adapter, and labeled software-test simulator."""
import hashlib
import json
import platform
import time
import model as M
import packet_core as C
import restoration as R

def interfaces(k):
    return C.IFACES[:k]

def route_get():
    return json.loads(C.docker('r1', 'ip', '-j', '-4', 'route', 'show', C.DST_IP + '/32'))

def hops(route):
    if len(route) != 1:
        raise ValueError('Expected one /32 experiment route')
    return [dict(dev=x['dev'], gateway=x['gateway'], weight=int(x.get('weight', 1)))
            for x in route[0].get('nexthops', [])]

def expected_hops(k):
    return [dict(dev=i, gateway=C.VIA[i], weight=1) for i in interfaces(k)]

def route_cmd(rows):
    command = ['ip', '-4', 'route', 'replace', C.DST_IP + '/32']
    for row in rows:
        command += ['nexthop', 'via', row['gateway'], 'dev', row['dev'], 'weight', str(row['weight'])]
    return command

def sys_get(name):
    return C.docker('r1', 'sysctl', '-n', 'net.ipv4.' + name).strip()

def sys_set(name, value):
    C.docker('r1', 'sysctl', '-w', 'net.ipv4.' + name + '=' + str(value))
    if sys_get(name) != str(value):
        raise ValueError('sysctl readback mismatch: ' + name)

class Live:
    def __init__(self, out, cfg, preflight=None):
        if preflight is None:
            C.check_tools()
            preflight = C.check_lab
        source_route = preflight()
        if 'src 10.0.1.2' not in source_route or 'via 10.0.1.1' not in source_route:
            raise ValueError('Unexpected source route: ' + source_route)
        self.cfg = cfg; self.out = out; self.prober = None
        self.original_route = route_get(); R.canonical_route(self.original_route)
        self.original_hops = hops(self.original_route)
        self.original = {x: sys_get(x) for x in ('fib_multipath_hash_policy', 'fib_multipath_hash_fields', 'fib_multipath_hash_seed')}
        R.validate_sysctls(self.original)
        self.environment = dict(kernel=platform.release(), python=platform.python_version(), source_route=source_route,
                                route=self.original_route, sysctls=self.original,
                                docker=C.sh(['docker','version','--format','{{json .}}']).stdout,
                                containerlab=C.sh(['containerlab','version']).stdout,
                                nodes={n: json.loads(C.sh(['docker','inspect',C.PREFIX+n]).stdout)
                                       for n in ('s','r1','r2','r3','r4','r5','d')})
        node=self.environment['nodes']['r1'][0]
        R.durable_dump(out/'recovery_snapshot.json',dict(format='CTN-G7-T03-RECOVERY',prefix=C.PREFIX,
                       r1_id=node['Id'],r1_image=node['Image'],kernel=self.environment['kernel'],
                       route=self.original_route,sysctls=self.original))
    def start(self):
        self.prober = C.Prober(self.out, 2.0)
    def configure(self):
        C.docker('r1', *route_cmd(expected_hops(self.cfg['k'])))
        sys_set('fib_multipath_hash_fields', M.PROFILES[self.cfg['profile']])
        sys_set('fib_multipath_hash_seed', self.cfg['hash_seed'])
        sys_set('fib_multipath_hash_policy', 3)
        state = self.inspect_state()
        for n in ('r1','r2','r3','r4','r5'):
            if C.docker(n,'sysctl','-n','net.ipv4.ip_forward').strip() != '1':
                raise ValueError('Forwarding disabled: ' + n)
        time.sleep(.2)
        return state
    def inspect_state(self):
        state = dict(route=route_get(), policy=sys_get('fib_multipath_hash_policy'),
                     fields=sys_get('fib_multipath_hash_fields'), hash_seed=int(sys_get('fib_multipath_hash_seed')))
        if (hops(state['route']) != expected_hops(self.cfg['k']) or state['policy']!='3'
                or state['fields']!=str(M.PROFILES[self.cfg['profile']]) or state['hash_seed']!=self.cfg['hash_seed']):
            raise ValueError('Experiment configuration drift: '+str(state))
        return state
    def probe(self, flow):
        self.last_probe=dict(send_state='UNKNOWN',stage='adapter',observation=None)
        try:
            observation = self.prober.probe(flow)
        finally:
            self.last_probe=dict(getattr(self.prober,'last_probe',self.last_probe))
        if observation['egress'] and observation['egress'] not in interfaces(self.cfg['k']):
            observation=dict(observation,status='INACTIVE_BRANCH')
        self.last_probe['observation']=observation
        return observation
    def close(self):
        return R.restore_snapshot(self.original_route,self.original,route_get,sys_get,sys_set,
                                  lambda *args:C.docker('r1',*args),
                                  close_capture=self.prober.close if self.prober else None,
                                  report_path=self.out/'restoration.json')

class Simulated:
    def __init__(self, out, cfg):
        self.cfg=cfg; self.environment={'SYNTHETIC':True, 'model':'SHA256 software checks only',
                                       'kernel':platform.release(),'python':platform.python_version()}
    def start(self): pass
    def configure(self):
        return dict(route=[{'nexthops':expected_hops(self.cfg['k'])}], policy='3',
                    fields=str(M.PROFILES[self.cfg['profile']]), hash_seed=self.cfg['hash_seed'])
    def inspect_state(self): return self.configure()
    def probe(self, flow):
        self.last_probe=dict(send_state='SIMULATED',stage='simulation',observation=None)
        mask=M.PROFILES[self.cfg['profile']]
        key=f"{self.cfg['hash_seed']}:{flow['sport'] if mask & 16 else 0}:{flow['dport'] if mask & 32 else 0}"
        value=int.from_bytes(hashlib.sha256(key.encode()).digest()[:8],'big')
        branch=interfaces(self.cfg['k'])[value % self.cfg['k']]
        observation=dict(egress=branch, ingress=C.D_INGRESSES[branch], status='OK')
        self.last_probe['observation']=observation
        return observation
    def close(self): return {'restored':True,'synthetic':True}
