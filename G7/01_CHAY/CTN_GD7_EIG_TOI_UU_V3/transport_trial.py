"""Paired crossover benchmark of send lifecycle and capture delivery."""

import argparse
import random
from pathlib import Path

import backend as B
import campaign_guard as G
import docker_transport as T
import experiment as E
import g7
import model as M
import packet_core as C
import restoration as R
from lab_lock import lock

ARMS = tuple(T.ARMS)
ORDERS = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))


def make_plan():
    result = []
    for k in (2, 4):
        for profile in M.PROFILES:
            for hash_seed, flow_seed in ((12345, 17001), (23456, 17002)):
                cfg = dict(k=k, profile=profile, hash_seed=hash_seed, flow_seed=flow_seed,
                           epsilon=.02, budget=32)
                result.append(cfg)
    random.Random(72026).shuffle(result)
    return [dict(config=cfg, arms=[ARMS[j] for j in ORDERS[i % 4]])
            for i, cfg in enumerate(result)]


def lab_state():
    return dict(route=R.canonical_route(B.route_get()),
                sysctls={name: B.sys_get(name) for name in R.SYSCTLS})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--limit', type=int, choices=range(1, 17), default=16, metavar='1..16')
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Choose a new output directory')
    out = args.output.resolve()
    if g7.ROOT in out.parents:
        raise ValueError('Put campaign outputs outside the code package')
    plan = make_plan()
    code = G.verify_package(g7.ROOT, E.hashes)
    with lock():
        T.preflight()
        initial = lab_state()
        tooling = {node: C.sh(T.command(node, 'python3', '-V')).stdout.strip() for node in ('s', 'r1', 'd')}
        tooling.update({node + '_capture': C.sh(T.command(node, 'tcpdump', '--version')).stdout.strip()
                        for node in ('r1', 'd')})
        out.mkdir(parents=True)
        E.dump(out/'plan.json', dict(seed=72026, plan=plan, measured_pairs=args.limit,
                                    code=code, snapshot=initial, tooling=tooling))
        C.install_interrupt_handling()
        signature = None
        try:
            for condition in plan[:args.limit]:
                cfg = condition['config']
                for arm in condition['arms']:
                    if lab_state() != initial:
                        raise RuntimeError('Lab differs from original snapshot')
                    target = out / g7.ident(cfg) / arm
                    print(cfg['k'], cfg['profile'], cfg['hash_seed'], cfg['flow_seed'], arm, flush=True)
                    E.run(target, cfg, expected_code=code, expected_environment=signature,
                          live_adapter=T.adapter(arm))
                    if signature is None:
                        signature = G.signature(E.load(target/'environment.json'), False)
        finally:
            restored = lab_state()
            E.dump(out/'lab_after.json', restored)
            if restored != initial:
                raise RuntimeError('Final lab configuration differs from original snapshot')


if __name__ == '__main__':
    main()
