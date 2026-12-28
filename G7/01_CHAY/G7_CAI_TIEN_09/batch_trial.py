"""Compare fewer Docker calls and waiting only after a configuration write."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'G7_CAI_TIEN_07'))
from integrated_trial import G, T, E, C, M, IdempotentLive, lab_state, lock, ident, sources
import backend as B
import restoration as R

ARMS = ('combined', 'batched', 'wait_on_write')
ORDERS = ((0, 1, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0), (1, 0, 2), (0, 2, 1))
KEYS = ('fib_multipath_hash_policy', 'fib_multipath_hash_fields', 'fib_multipath_hash_seed')
NODES = ('s', 'r1', 'r2', 'r3', 'r4', 'r5', 'd')
SET_AND_READ = '''import json, subprocess, sys
from pathlib import Path
route, fields, seed = json.loads(sys.argv[1])
subprocess.run(route, check=True)
for name, value in [('fib_multipath_hash_fields', fields),
                    ('fib_multipath_hash_seed', seed),
                    ('fib_multipath_hash_policy', 3)]:
    subprocess.run(['sysctl', '-w', 'net.ipv4.' + name + '=' + str(value)],
                   check=True, capture_output=True)
    if Path('/proc/sys/net/ipv4', name).read_text().strip() != str(value):
        raise ValueError('Write did not match readback: ' + name)
'''


class BatchedLive(IdempotentLive):
    configuration_mode = 'batched'
    only_wait_on_write = False

    def __init__(self, out, cfg):
        self.cfg, self.out, self.prober = cfg, out, None
        self.has_configured = False
        names = [C.PREFIX + n for n in NODES]
        nodes = {row['Name'].removeprefix('/'): row for row in
                 json.loads(C.sh(['docker', 'inspect', *names]).stdout)}
        if set(nodes) != set(names) or any(nodes[n]['State']['Pid'] <= 0 for n in names):
            raise ValueError('Expected seven running lab containers')
        if any(not row['State']['Running'] for row in nodes.values()):
            raise ValueError('Lab container is not running')
        source = C.docker('s', 'ip', '-4', 'route', 'get', C.DST_IP)
        if any(field not in source for field in ('dev eth1', 'src 10.0.1.2', 'via 10.0.1.1')) or 'dev eth0' in source:
            raise ValueError('Unexpected lab source route')
        if C.DST_IP not in C.docker('d', 'ip', '-4', 'addr', 'show', 'lo'):
            raise ValueError('Missing destination address')
        for n in ('s', 'r1', 'd'):
            C.sh(T.command(n, 'python3', '-V'))
        for n in ('r1', 'd'):
            C.sh(T.command(n, 'tcpdump', '--version'))
        state = self.read_state()
        self.original_route = state['route']
        R.canonical_route(self.original_route)
        self.original_hops = B.hops(self.original_route)
        self.original = dict(zip(KEYS, map(str, (state['policy'], state['fields'], state['hash_seed']))))
        R.validate_sysctls(self.original)
        self.environment = dict(kernel=platform.release(), python=platform.python_version(), source_route=source,
                                route=self.original_route, sysctls=self.original,
                                docker=C.sh(['docker', 'version', '--format', '{{json .}}']).stdout,
                                containerlab=C.sh(['containerlab', 'version']).stdout,
                                nodes={n: [nodes[C.PREFIX + n]] for n in NODES},
                                transport=self.transport, configuration_mode=self.configuration_mode)
        r1 = nodes[C.PREFIX + 'r1']
        R.durable_dump(out/'recovery_snapshot.json', dict(format='CTN-G7-T03-RECOVERY', prefix=C.PREFIX,
                       r1_id=r1['Id'], r1_image=r1['Image'], kernel=self.environment['kernel'],
                       route=self.original_route, sysctls=self.original))

    def configure(self):
        wrote = not self.has_configured
        if wrote:
            route = B.route_cmd(B.expected_hops(self.cfg['k']))
            args = [route, M.PROFILES[self.cfg['profile']], self.cfg['hash_seed']]
            C.docker('r1', 'python3', '-c', SET_AND_READ, json.dumps(args))
        state = self.inspect_state()
        for node in ('r1', 'r2', 'r3', 'r4', 'r5'):
            if C.docker(node, 'sysctl', '-n', 'net.ipv4.ip_forward').strip() != '1':
                raise ValueError('Forwarding disabled: ' + node)
        if wrote or not self.only_wait_on_write:
            time.sleep(.2)
        self.has_configured = True
        return state


class WaitOnWriteLive(BatchedLive):
    configuration_mode = 'wait_on_write'
    only_wait_on_write = True


ADAPTERS = dict(zip(ARMS, (IdempotentLive, BatchedLive, WaitOnWriteLive)))


def plan():
    # In each topology, every ordering is used twice. Each flow seed and
    # hash seed is new relative to the integrated timing trial.
    result = []
    for k in (2, 4):
        for i, (h, s) in enumerate(((112233, 20001), (223344, 20002), (334455, 20003))):
            for j, profile in enumerate(M.PROFILES):
                cfg = dict(k=k, profile=profile, hash_seed=h, flow_seed=s, epsilon=.02, budget=32)
                result.append(dict(cfg=cfg, arms=[ARMS[a] for a in ORDERS[(i*4+j) % 6]]))
    import random
    random.Random(72029).shuffle(result)
    return result


def driver_hashes():
    return dict(sources(), **{Path(__file__).name: sha256(Path(__file__).read_bytes()).hexdigest()})


def run(out):
    package = ROOT.parent / 'CTN_GD7_EIG_TOI_UU_V3'
    if out.exists() or package in out.parents:
        raise ValueError('Choose a fresh output path outside the code archive')
    code = G.verify_package(package, E.hashes)
    drivers = driver_hashes()
    blocks = plan()
    with lock():
        T.preflight()
        initial = lab_state()
        out.mkdir(parents=True)
        E.dump(out/'plan.json', dict(code=code, snapshot=initial, driver_sha256=drivers, blocks=blocks))
        C.install_interrupt_handling()
        environment = None
        try:
            for block in blocks:
                cfg = block['cfg']
                for arm in block['arms']:
                    if lab_state() != initial or driver_hashes() != drivers:
                        raise ValueError('Lab or driver changed during trial')
                    folder = out / ident(cfg) / arm
                    print(cfg['k'], cfg['profile'], cfg['hash_seed'], arm, flush=True)
                    E.run(folder, cfg, expected_code=code, expected_environment=environment,
                          live_adapter=ADAPTERS[arm])
                    if environment is None:
                        environment = G.signature(E.load(folder/'environment.json'), False)
        finally:
            state = lab_state()
            E.dump(out/'lab_after.json', state)
            if state != initial:
                raise ValueError('Original lab state was not restored')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    run(parser.parse_args().output.resolve())
