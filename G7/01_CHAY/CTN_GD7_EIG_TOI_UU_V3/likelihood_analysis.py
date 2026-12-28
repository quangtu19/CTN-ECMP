"""Analyze complete paired campaigns, with every method and budget retained."""

from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

from likelihood_plan import ARM_EPSILONS
from model import BUDGETS, METHODS

CONDITION = ('k', 'profile', 'hash_seed', 'flow_seed')
METRICS = ('correct', 'logloss', 'brier', 'coverage', 'n_branches',
           'algorithm_total_s', 'training_elapsed_s')


def key(row, fields):
    return tuple(row[field] for field in fields)


def difference(a, b):
    result = {f'delta_{metric}': a[metric] - b[metric] for metric in METRICS}
    for label, row in (('a', a), ('b', b)):
        hit = row['retrospective_first95']
        result[f'{label}_first95_reached'] = int(hit is not None)
        result[f'{label}_first95_wrong'] = int(hit is not None and row['correct_at_first95'] == 0)
        result[f'{label}_first95_restricted'] = row['budget'] if hit is None else hit
    return result


def analyze_paired(source, output):
    from g7 import boot, campaign_scores, ident, write_csv
    from experiment import dump, load

    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists() or source in output.parents:
        raise ValueError('Choose a new output outside the input campaign')
    manifest, rows, issues = campaign_scores(source)
    output.mkdir(parents=True)
    write_csv(output / 'issues.csv', issues)
    if issues:
        raise ValueError('Campaign incomplete or audit failed')

    configurations = defaultdict(dict)
    for cfg in manifest['configs']:
        configurations[key(cfg, CONDITION)][cfg['epsilon']] = cfg
    observations = ('flow_id', 'sport', 'dport', 'egress', 'ingress')
    pair_issues = []
    for condition, arms in configurations.items():
        reference, candidate = (source / ident(arms[e]) for e in ARM_EPSILONS)
        files = ('pools.json', 'baseline_sequential.json', 'sanity_sequential.json',
                 'holdout_sequential.json', 'training_sequential.json', 'training_random.json')
        for name in files:
            a, b = load(reference / name), load(candidate / name)
            if name != 'pools.json':
                a, b = [key(row, observations) for row in a], [key(row, observations) for row in b]
            if a != b:
                pair_issues.append(dict(zip(CONDITION, condition), file=name))
        # Check any flow repeated between arms, including the two adaptive paths.
        seen = {}
        for folder in (reference, candidate):
            for phase in ('baseline', 'training', 'holdout'):
                for packet in load(folder / f'{phase}_eig.json'):
                    flow = key(packet, ('sport', 'dport'))
                    outcome = key(packet, ('egress', 'ingress'))
                    if seen.setdefault(flow, outcome) != outcome:
                        pair_issues.append(dict(zip(CONDITION, condition), file='EIG shared tuple',
                                                sport=flow[0], dport=flow[1]))
    write_csv(output / 'pair_issues.csv', pair_issues)
    if pair_issues:
        raise ValueError('Cross-arm mapping drift or baseline inconsistency; inspect pair_issues.csv')

    run_eps = {ident(cfg): cfg['epsilon'] for cfg in manifest['configs']}
    indexed = {}
    for row in rows:
        index = key(row, (*CONDITION, 'mode', 'budget'))
        epsilon = run_eps[row['run']]
        if (*index, epsilon) in indexed:
            raise ValueError('Duplicate paired score')
        indexed[(*index, epsilon)] = dict(row, epsilon=epsilon)
    write_csv(output / 'scores.csv', list(indexed.values()))
    absolute_groups = defaultdict(list)
    for row in indexed.values():
        absolute_groups[key(row, ('k', 'profile', 'epsilon', 'mode', 'budget'))].append(row)
    absolute = []
    for (k, profile, epsilon, mode, budget), records in sorted(absolute_groups.items()):
        hits = [r for r in records if r['retrospective_first95'] is not None]
        absolute.append(dict(k=k, profile=profile, epsilon=epsilon, mode=mode, budget=budget,
                             n=len(records), n_correct=sum(r['correct'] for r in records),
                             first95_reached=len(hits),
                             first95_wrong=sum(r['correct_at_first95'] == 0 for r in hits),
                             first95_restricted_mean=mean(budget if r['retrospective_first95'] is None
                                                         else r['retrospective_first95'] for r in records),
                             training_sd_s=stdev(r['training_elapsed_s'] for r in records),
                             **{f'mean_{m}': mean(r[m] for r in records) for m in METRICS}))
    write_csv(output / 'summary.csv', absolute)
    write_csv(output / 'wrong_prefixes.csv', [r for r in indexed.values() if not r['correct']])

    comparisons = []
    for condition in configurations:
        for budget in BUDGETS:
            for e_a, m_a, e_b, m_b in [
                (0.005, 'eig', 0.02, 'eig'),
                *((e, 'eig', e, mode) for e in ARM_EPSILONS for mode in ('sequential', 'random')),
            ]:
                a = indexed[(*condition, m_a, budget, e_a)]
                b = indexed[(*condition, m_b, budget, e_b)]
                comparisons.append(dict(zip(CONDITION, condition), budget=budget,
                                        epsilon_a=e_a, mode_a=m_a, epsilon_b=e_b, mode_b=m_b,
                                        **difference(a, b)))
    write_csv(output / 'paired_differences.csv', comparisons)
    groups = defaultdict(list)
    fields = ('k', 'profile', 'budget', 'epsilon_a', 'mode_a', 'epsilon_b', 'mode_b')
    for row in comparisons:
        groups[key(row, fields)].append(row)
    summary, by_seed, intervals = [], [], []
    for group, records in sorted(groups.items()):
        common = dict(zip(fields, group))
        seeds = sorted({row['hash_seed'] for row in records})
        if len(seeds) > 1:
            for metric in ('correct', 'logloss', 'coverage', 'training_elapsed_s'):
                low, high = boot([(r['hash_seed'], r[f'delta_{metric}']) for r in records])
                intervals.append(dict(common, metric=metric, n_hash_seeds=len(seeds), low=low, high=high))
        for selection, target, extra in [(records, summary, {})] + [
            ([row for row in records if row['hash_seed'] == seed], by_seed, {'hash_seed': seed})
            for seed in seeds
        ]:
            target.append(dict(common, **extra, n_pairs=len(selection),
                               a_only_correct=sum(row['delta_correct'] == 1 for row in selection),
                               b_only_correct=sum(row['delta_correct'] == -1 for row in selection),
                               **{f'mean_delta_{m}': mean(row[f'delta_{m}'] for row in selection)
                                  for m in METRICS},
                               **{f'{arm}_first95_{m}': sum(row[f'{arm}_first95_{m}'] for row in selection)
                                  for arm in ('a', 'b') for m in ('reached', 'wrong')},
                               **{f'{arm}_mean_first95_restricted': mean(row[f'{arm}_first95_restricted'] for row in selection)
                                  for arm in ('a', 'b')}))
    write_csv(output / 'paired_summary.csv', summary)
    write_csv(output / 'paired_by_hash_seed.csv', by_seed)
    write_csv(output / 'paired_intervals_descriptive.csv', intervals)
    status = dict(stage=manifest['name'], synthetic=manifest['synthetic'], pairs=len(configurations),
                  runs=len(manifest['configs']), scores=len(rows), methods=list(METHODS), same_mapping_controls=True,
                  first95='Retrospective within fixed 32 training probes')
    dump(output / 'design.json', status)
    print('PAIRED ANALYSIS COMPLETE', status)
