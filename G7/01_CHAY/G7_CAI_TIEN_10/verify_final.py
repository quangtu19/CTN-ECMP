"""Run or audit the final paired timing comparison in the isolated G7 lab."""
import argparse
import random
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT.parent / folder) for folder in ('G7_CAI_TIEN_09', 'G7_CAI_TIEN_05')]
from batch_trial import C, E, G, M, T, WaitOnWriteLive, driver_hashes, ident, lab_state, lock
from analyze_transport import BUDGETS, METHODS, RESULT_FIELDS, check, csv_write, end_to_end, project, run_data
from history_analysis import fingerprint

PACKAGE = ROOT.parent / 'CTN_GD7_EIG_TOI_UU_V3'
ADAPTERS = {'baseline': T.adapter('oneshot_buffered'), 'optimized': WaitOnWriteLive}


def plan():
    blocks = []
    for k in (2, 4):
        for i, (hash_seed, flow_seed) in enumerate(((445566, 21001), (556677, 21002))):
            for j, profile in enumerate(M.PROFILES):
                cfg = dict(k=k, profile=profile, hash_seed=hash_seed, flow_seed=flow_seed,
                           epsilon=.02, budget=32)
                arms = list(ADAPTERS)
                if (i + j) % 2:
                    arms.reverse()
                blocks.append(dict(cfg=cfg, arms=arms))
    random.Random(72030).shuffle(blocks)
    return blocks


def source_hashes():
    return driver_hashes() | {Path(__file__).name: sha256(Path(__file__).read_bytes()).hexdigest()}


def collect(out, demo=False):
    check(not out.exists() and out != PACKAGE and PACKAGE not in out.parents, 'Choose a fresh output outside the archive')
    blocks = plan() if not demo else [dict(cfg=plan()[0]['cfg'], arms=['optimized'])]
    code = G.verify_package(PACKAGE, E.hashes)
    drivers = source_hashes()
    with lock():
        T.preflight()
        initial = lab_state()
        out.mkdir(parents=True)
        E.dump(out/'plan.json', dict(blocks=blocks, code=code, snapshot=initial, demo=demo, driver_sha256=drivers))
        C.install_interrupt_handling()
        signature = None
        try:
            for block in blocks:
                cfg = block['cfg']
                for arm in block['arms']:
                    check(lab_state() == initial and source_hashes() == drivers, 'Lab or code changed')
                    folder = out / ident(cfg) / arm
                    print(cfg, arm, flush=True)
                    E.run(folder, cfg, expected_code=code, expected_environment=signature, live_adapter=ADAPTERS[arm])
                    if signature is None:
                        signature = G.signature(E.load(folder/'environment.json'), False)
        finally:
            state = lab_state()
            E.dump(out/'lab_after.json', state)
            check(state == initial, 'Lab was not restored')


def analyze(source, out):
    check(source != out and source not in out.parents and not out.exists(), 'Choose a fresh analysis output')
    design = E.load(source/'plan.json')
    demo = design['demo']
    blocks = plan() if not demo else [dict(cfg=plan()[0]['cfg'], arms=['optimized'])]
    check(design['blocks'] == blocks and design['driver_sha256'] == source_hashes()
          and design['code'] == G.verify_package(PACKAGE, E.hashes), 'Campaign provenance mismatch')
    check(E.load(source/'lab_after.json') == design['snapshot'], 'Lab was not restored')
    check({p.name for p in source.iterdir() if p.is_dir()} == {ident(b['cfg']) for b in blocks}, 'Unexpected blocks')
    raw = fingerprint(source)
    rows, pairs = [], []
    signature = None
    for block in blocks:
        cfg, arms = block['cfg'], block['arms']
        label = ident(cfg)
        folder = source/label
        check({p.name for p in folder.iterdir()} == set(arms), 'Unexpected arms')
        data = {}
        for arm in arms:
            path = folder/arm
            env = E.load(path/'environment.json')
            check(env.get('configuration_mode', 'repeat') == ('repeat' if arm == 'baseline' else 'wait_on_write'),
                  'Adapter mismatch')
            candidate = G.signature(env, False)
            if signature is None:
                signature = candidate
            G.require_environment(signature, candidate)
            transport = 'oneshot_buffered' if arm == 'baseline' else 'persistent_immediate'
            data[arm] = run_data(path, transport, design['code'], cfg, design['snapshot'])
            rows.extend(dict(block=label, arm=arm, arm_order=arms.index(arm)+1, **score)
                        for score in data[arm][2].values())
        if demo:
            continue
        base, fast = (data[a] for a in ADAPTERS)
        check(base[:2] == fast[:2], f'Packet or posterior mismatch in {label}')
        timing_fields = ('training_elapsed_s', 'algorithm_total_s', 'capture_total_s', 'recording_total_s')
        metrics = [(m, b, m, key) for m in METHODS for b in BUDGETS for key in timing_fields]
        metrics.append(('all_methods', 32, 'eig', 'measured_run_s'))
        for key, score in base[2].items():
            check(project(score, RESULT_FIELDS) == project(fast[2][key], RESULT_FIELDS), f'Score mismatch {label}/{key}')
        for mode, budget, lookup_mode, field in metrics:
            a, b = (d[2][lookup_mode, budget][field] for d in (base, fast))
            check(a > 0 and b > 0, f'Nonpositive timing {field}')
            pairs.append(dict(block=label, k=cfg['k'], profile=cfg['profile'], hash_seed=cfg['hash_seed'],
                              flow_seed=cfg['flow_seed'], mode=mode, budget=budget, metric=field,
                              reference='baseline', candidate='optimized', reference_s=a, candidate_s=b, speedup=a/b))
    check(raw == fingerprint(source), 'Raw evidence changed during audit')
    out.mkdir(parents=True)
    csv_write(out/'scores.csv', rows)
    if not demo:
        csv_write(out/'paired_differences.csv', pairs)
        end_to_end(pairs, out)
    runs = len(rows)//15
    result = dict(status='PASS', demo=demo, blocks=len(blocks), runs=runs, physical_probes=195*runs,
                  scores=len(rows), exact_packet_posterior_and_score_equivalence=None if demo else True,
                  lab_restored=True, environment=signature)
    E.dump(out/'raw_sha256.json', raw)
    E.dump(out/'audit.json', result)
    print(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('run', 'demo'):
        sub.add_parser(name).add_argument('output', type=Path)
    audit = sub.add_parser('audit')
    audit.add_argument('source', type=Path)
    audit.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.command == 'audit':
        analyze(args.source.resolve(), args.output.resolve())
    else:
        collect(args.output.resolve(), demo=args.command == 'demo')
