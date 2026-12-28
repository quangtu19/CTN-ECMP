"""Compare paired transport, configuration and checkpoint variants on G7."""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / 'G7_CAI_TIEN_06'))
from config_trial import IdempotentLive, G, T, E, M, C, lab_state, lock, ident

ARMS = ('baseline', 'combined', 'compact')
ORDERS = ((0, 1, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0), (1, 0, 2), (0, 2, 1))


def plan():
    configs = [dict(k=k, profile=p, hash_seed=h, flow_seed=s, epsilon=.02, budget=32)
               for k in (2, 4) for p in M.PROFILES
               for h, s in ((56789, 19001), (67890, 19002), (78901, 19003))]
    random.Random(72028).shuffle(configs)
    return [dict(cfg=cfg, arms=[ARMS[i] for i in ORDERS[n % len(ORDERS)]])
            for n, cfg in enumerate(configs)]


def sources():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (
        Path(__file__), ROOT.parent / 'G7_CAI_TIEN_06/config_trial.py')}


def compact_dump(path, value):
    if path.name.startswith('training_'):
        temp = path.with_suffix(path.suffix + '.tmp')
        text = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        temp.write_text(text + chr(10))
        temp.replace(path)
    else:
        STANDARD_DUMP(path, value)


STANDARD_DUMP = E.dump


def execute(output, limit):
    out = output.resolve()
    if out.exists() or (ROOT.parent / 'CTN_GD7_EIG_TOI_UU_V3') in out.parents:
        raise ValueError('Use a new output outside the package')
    code = G.verify_package(ROOT.parent / 'CTN_GD7_EIG_TOI_UU_V3', E.hashes)
    recorded_sources = sources()
    with lock():
        T.preflight()
        initial = lab_state()
        out.mkdir(parents=True)
        E.dump(out/'plan.json', dict(blocks=plan()[:limit], snapshot=initial,
                                    code=code, driver_sha256=recorded_sources))
        C.install_interrupt_handling()
        signature = None
        try:
            for block in plan()[:limit]:
                cfg = block['cfg']
                for arm in block['arms']:
                    if lab_state() != initial or sources() != recorded_sources:
                        raise ValueError('Lab or source differs from original snapshot')
                    folder = out / ident(cfg) / arm
                    cls = T.adapter('oneshot_buffered') if arm == 'baseline' else IdempotentLive
                    print(cfg['k'], cfg['profile'], cfg['hash_seed'], arm, flush=True)
                    try:
                        E.dump = compact_dump if arm == 'compact' else STANDARD_DUMP
                        E.run(folder, cfg, expected_code=code, expected_environment=signature, live_adapter=cls)
                    finally:
                        E.dump = STANDARD_DUMP
                    if signature is None:
                        signature = G.signature(E.load(folder/'environment.json'), False)
        finally:
            state = lab_state()
            E.dump(out/'lab_after.json', state)
            if state != initial:
                raise ValueError('Lab was not restored')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--limit', type=int, choices=range(1,25), default=24, metavar='1..24')
    args = parser.parse_args()
    execute(args.output, args.limit)


if __name__ == '__main__':
    main()
