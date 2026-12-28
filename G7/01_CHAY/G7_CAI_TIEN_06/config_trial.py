"""Measure idempotent configuration on the isolated G7 lab."""
import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent/'CTN_GD7_EIG_TOI_UU_V3'))
import backend as B
import campaign_guard as G
import docker_transport as T
import experiment as E
import model as M
import packet_core as C
import restoration as R
from audit import audit_run
from g7 import ident
from lab_lock import lock
from transport_trial import lab_state

READ_STATE = '''import json, subprocess, sys
from pathlib import Path
route = json.loads(subprocess.check_output(['ip', '-j', '-4', 'route', 'show', sys.argv[1]]))
values = [Path('/proc/sys/net/ipv4', key).read_text().strip() for key in sys.argv[2:]]
print(json.dumps([route, *values]))
'''
KEYS = ('fib_multipath_hash_policy','fib_multipath_hash_fields','fib_multipath_hash_seed')


class IdempotentLive(T.adapter('persistent_immediate')):
    def __init__(self, output, cfg):
        super().__init__(output, cfg)
        self.environment['configuration_mode'] = 'idempotent'
        self.has_configured = False

    def read_state(self):
        route, policy, fields, seed = json.loads(C.docker('r1', 'python3', '-c', READ_STATE,
                                                          C.DST_IP + '/32', *KEYS))
        return dict(route=route, policy=policy, fields=fields, hash_seed=int(seed))

    def matches(self, state):
        return (B.hops(state['route']) == B.expected_hops(self.cfg['k'])
                and state['policy'] == '3' and state['fields'] == str(M.PROFILES[self.cfg['profile']])
                and state['hash_seed'] == self.cfg['hash_seed'])

    def inspect_state(self):
        state = self.read_state()
        if not self.matches(state):
            raise ValueError('ECMP configuration does not match ground truth')
        return state

    def configure(self):
        if not self.has_configured:
            state = super().configure()
            self.has_configured = True
            return state
        # Reject drift between methods. The previous method read and verified
        # this same ground truth before returning control to the experiment.
        state = self.inspect_state()
        for node in ('r1', 'r2', 'r3', 'r4', 'r5'):
            if C.docker(node,'sysctl','-n','net.ipv4.ip_forward').strip() != '1':
                raise ValueError('Forwarding disabled: ' + node)
        time.sleep(.2)
        return state


def plan():
    configs = [dict(k=k, profile=profile, hash_seed=(34567 if i%2 else 12345),
                    flow_seed=18001+i, epsilon=.02, budget=32)
               for k in (2,4) for i,profile in enumerate(M.PROFILES)]
    random.Random(72027).shuffle(configs)
    return [dict(cfg=cfg, arms=('repeat','idempotent') if nth%2 == 0 else ('idempotent','repeat'))
            for nth,cfg in enumerate(configs)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args=parser.parse_args()
    out=args.output.resolve()
    if out.exists():
        raise ValueError('Choose a fresh output')
    code=G.verify_package(ROOT.parent/'CTN_GD7_EIG_TOI_UU_V3', E.hashes)
    with lock():
        T.preflight()
        initial=lab_state()
        out.mkdir(parents=True)
        E.dump(out/'plan.json', dict(blocks=plan(), snapshot=initial, code=code))
        C.install_interrupt_handling()
        signature=None
        try:
            for block in plan():
                cfg=block['cfg']
                for arm in block['arms']:
                    if lab_state()!=initial:
                        raise ValueError('Original lab state differs')
                    target=out/ident(cfg)/arm
                    cls=IdempotentLive if arm=='idempotent' else T.adapter('persistent_immediate')
                    print(cfg['k'], cfg['profile'], arm, flush=True)
                    E.run(target, cfg, expected_code=code, expected_environment=signature, live_adapter=cls)
                    if signature is None:
                        signature=G.signature(E.load(target/'environment.json'),False)
        finally:
            state=lab_state()
            E.dump(out/'lab_after.json',state)
            if state!=initial:
                raise ValueError('Original lab state was not restored')


if __name__=='__main__':
    main()
