"""Re-audit real transport runs and reproduce the paired analysis."""

import argparse
import collections
import csv
import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT.parent / 'CTN_GD7_EIG_TOI_UU_V3'
sys.path.insert(0, str(PACKAGE))
from audit import audit_run
from experiment import hashes, load
from g7 import ident
from history_analysis import fingerprint
from transport_trial import ARMS, make_plan

BUDGETS = (2, 4, 8, 16, 32)
METHODS = ('sequential', 'random', 'eig')
BASELINE = 'oneshot_buffered'
CANDIDATE = 'persistent_immediate'
TIME_FIELDS = ('training_elapsed_s', 'capture_total_s', 'recording_total_s',
               'algorithm_total_s', 'training_other_s', 'method_total_s', 'configure_s',
               'capture_start_shared_s', 'adapter_init_shared_s', 'cleanup_s', 'measured_run_s')
PACKET_FIELDS = ('seq', 'phase', 'mode', 'step', 'flow_id', 'group', 'sport', 'dport',
                 'egress', 'ingress', 'status')
RESULT_FIELDS = ('correct', 'state_map', 'map_tie_count', 'logloss', 'brier', 'coverage',
                 'n_branches', 'first_all_branches', 'retrospective_first95', 'correct_at_first95',
                 'confidence', 'entropy_bits')
CONTRASTS = ((BASELINE, CANDIDATE), (BASELINE, 'persistent_buffered'),
             (BASELINE, 'oneshot_immediate'), ('oneshot_immediate', CANDIDATE),
             ('persistent_buffered', CANDIDATE))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def csv_write(path, rows):
    with path.open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def project(data, names):
    return tuple(data[n] for n in names)


def run_data(folder, arm, code, cfg, snapshot):
    md = load(folder / 'metadata.json')
    check(md['code'] == code and md['config'] == cfg and md['synthetic'] is False,
          f'Unexpected run provenance at {folder}')
    env = load(folder / 'environment.json')
    check(env['transport'] == arm, f'Incorrect transport metadata at {folder}')
    report = load(folder / 'restoration.json')
    from restoration import canonical_route
    check(canonical_route(report['route']) == snapshot['route'] and report['sysctls'] == snapshot['sysctls'],
          f'Restoration mismatch at {folder}')
    packets = [json.loads(line) for line in (folder / 'packets.jsonl').read_text().splitlines()]
    attempts = [json.loads(line) for line in (folder / 'attempts.jsonl').read_text().splitlines()]
    for packet, attempt in zip(packets, attempts[1::2], strict=True):
        expected_ack = f"CTN_SENDTO_OK {packet['seq']} {packet['sport']} {packet['dport']}"
        check(attempt['sender']['stdout'].splitlines() == ['CTN_SENDTO_OK', expected_ack],
              f'Missing exact sequence/ports acknowledgement at {folder}')
    scores = {(r['mode'], r['budget']): r for r in audit_run(folder)}
    check(set(scores) == {(m, b) for m in METHODS for b in BUDGETS}, f'Invalid score matrix at {folder}')
    traces = {m: load(folder / f'training_{m}.json') for m in METHODS}
    posterior_trace = [(m, t['step'], t['posterior']) for m, trace in traces.items() for t in trace]
    return [project(p, PACKET_FIELDS) for p in packets], posterior_trace, scores


def describe(values, clusters):
    median = statistics.median(values)
    if len(values) < 2:
        q1 = q3 = median
    else:
        q1, _, q3 = statistics.quantiles(values, n=4, method='inclusive')
    rng = random.Random(72026)
    levels = sorted(set(clusters))
    by_cluster = [[value for value, label in zip(values, clusters, strict=True) if label == k]
                  for k in levels]
    draws = sorted(statistics.median(value for group in by_cluster
                                     for value in rng.choices(group, k=len(group)))
                   for _ in range(4000))
    return dict(median=median, q1=q1, q3=q3,
                descriptive_bootstrap_low=draws[99], descriptive_bootstrap_high=draws[3899])


def end_to_end(paired, results):
    grouped = collections.defaultdict(list)
    for row in paired:
        key = (row['k'], row['mode'], row['budget'], row['metric'], row['reference'], row['candidate'])
        grouped[key].append(row)
    summary = []
    for key, subset in sorted(grouped.items()):
        ratios = [r['speedup'] for r in subset]
        times_a = [r['reference_s'] for r in subset]
        times_b = [r['candidate_s'] for r in subset]
        # Each observed block supplies exactly one paired timing contrast.
        summary.append(dict(zip(('k','mode','budget','metric','reference','candidate'),key),
                            n_pairs=len(subset), reference_median_s=statistics.median(times_a),
                            candidate_median_s=statistics.median(times_b),
                            faster_pairs=sum(r > 1 for r in ratios),
                            **describe(ratios, [r['hash_seed'] for r in subset])))
    csv_write(results/'paired_summary.csv', summary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--snapshot', action='store_true',
                        help='Analyze the prefix of completed blocks while the trial is running')
    args = parser.parse_args()
    source, output = args.source.resolve(), args.output.resolve()
    check(output != source and source not in output.parents, 'Choose an output outside the trial')
    plan = load(source/'plan.json')
    check(plan['code'] == hashes() and plan['plan'] == make_plan(), 'Trial manifest mismatch')
    check(type(plan['measured_pairs']) is int and 1 <= plan['measured_pairs'] <= len(plan['plan']),
          'Invalid block count')
    if not args.snapshot:
        check(plan['snapshot'] == load(source/'lab_after.json'), 'Original lab not restored')
        evidence_before = fingerprint(source)
    scores_out, paired, complete = [], [], []
    for block in plan['plan'][:plan['measured_pairs']]:
        cfg = block['config']
        label = ident(cfg)
        paths = {arm: source/label/arm for arm in ARMS}
        if args.snapshot and not all((path/'FINISHED').is_file() for path in paths.values()):
            break
        check(set(block['arms']) == set(ARMS), 'Unexpected arm assignment')
        runs = {arm: run_data(path, arm, plan['code'], cfg, plan['snapshot']) for arm, path in paths.items()}
        ref_packets, ref_trace, ref_scores = runs[BASELINE]
        complete.append(label)
        for arm, (packets, trace, scores) in runs.items():
            check(packets == ref_packets and trace == ref_trace, f'Packet or posterior disagreement in {label}/{arm}')
            for (mode, budget), row in scores.items():
                check(project(row, RESULT_FIELDS) == project(ref_scores[mode,budget], RESULT_FIELDS),
                      f'Inconsistent outcomes in {label}/{arm}/{mode}/{budget}')
                scores_out.append(dict(block=label, arm=arm, arm_order=block['arms'].index(arm)+1, **row))
        for a,b in CONTRASTS:
            for mode in METHODS:
                for budget in BUDGETS:
                    for metric in ('training_elapsed_s', 'capture_total_s', 'recording_total_s',
                                   'algorithm_total_s', 'training_other_s'):
                        va, vb = (runs[arm][2][mode,budget][metric] for arm in (a,b))
                        if va > 0 and vb > 0:
                            paired.append(dict(block=label, k=cfg['k'], profile=cfg['profile'],
                                               hash_seed=cfg['hash_seed'], flow_seed=cfg['flow_seed'],
                                               mode=mode, budget=budget, metric=metric, reference=a,
                                               candidate=b, reference_s=va, candidate_s=vb, speedup=va/vb))
                va, vb = (runs[arm][2][mode,32]['method_total_s'] for arm in (a,b))
                paired.append(dict(block=label, k=cfg['k'], profile=cfg['profile'], hash_seed=cfg['hash_seed'],
                                   flow_seed=cfg['flow_seed'], mode=mode, budget=32, metric='method_total_s',
                                   reference=a, candidate=b, reference_s=va, candidate_s=vb, speedup=va/vb))
            va, vb = (runs[arm][2]['eig',32]['measured_run_s'] for arm in (a,b))
            paired.append(dict(block=label, k=cfg['k'], profile=cfg['profile'], hash_seed=cfg['hash_seed'],
                               flow_seed=cfg['flow_seed'], mode='all_methods', budget=32, metric='measured_run_s',
                               reference=a, candidate=b, reference_s=va, candidate_s=vb, speedup=va/vb))
    check(bool(complete), 'No complete blocks')
    if not args.snapshot:
        directories = {p.name for p in source.iterdir() if p.is_dir()}
        check(set(complete) == directories, 'Unexpected run directory')
        check(len(complete) == plan['measured_pairs'], 'Incomplete trial')
        check(evidence_before == fingerprint(source), 'Trial data changed during analysis')
    output.mkdir(parents=True, exist_ok=False)
    csv_write(output/'scores.csv', scores_out)
    csv_write(output/'paired_differences.csv', paired)
    end_to_end(paired, output)
    conclusion = dict(status='PRELIMINARY' if args.snapshot else 'PASS', complete_blocks=len(complete),
                      audited_runs=len(scores_out)//15, packets=len(scores_out)//15*195,
                      score_rows=len(scores_out), identical_packet_trace=True,
                      identical_posterior_trace=True, identical_outcomes=True,
                      original_lab_restored=None if args.snapshot else True)
    (output/'audit.json').write_text(json.dumps(conclusion, indent=2)+chr(10))
    if not args.snapshot:
        (output/'raw_sha256.json').write_text(json.dumps(evidence_before, indent=2)+chr(10))
    print(json.dumps(conclusion, indent=2))


if __name__ == '__main__':
    main()
