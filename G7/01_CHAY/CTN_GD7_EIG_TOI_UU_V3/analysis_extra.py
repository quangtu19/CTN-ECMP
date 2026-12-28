"""Pure diagnostics computed after auditing, never used to change selection."""
import collections
import math
import statistics
import model as M

def first_hit_summary(hits, budget):
    """Administrative censoring: E[min(T,budget)], retaining non-achievers."""
    if not hits:raise ValueError('No trials')
    if any(h is not None and (h<1 or h>budget) for h in hits):raise ValueError('Hit outside observed horizon')
    observed=[h for h in hits if h is not None]
    return dict(n_runs=len(hits),n_reached=len(observed),n_not_reached=len(hits)-len(observed),
                reached_fraction=len(observed)/len(hits),
                restricted_mean_probes=statistics.mean(budget if h is None else h for h in hits),
                reached_only_mean=statistics.mean(observed) if observed else None,
                interpretation='Retrospective first-hit; unreached runs contribute full observed budget. Not a deployed early-stopping experiment.')

def evidence_reuse(flow,history,hypothesis):
    key=M.effective_key(hypothesis,flow)
    return sum(M.effective_key(hypothesis,previous)==key for previous,y in history)

def diagnostics(trials, cfg, interfaces):
    """Training prequential checks and marginal heldout checks under known truth."""
    truth=M.TRUTH[cfg['profile']]
    output=[]
    for mode,baseline,training,holdout in trials:
        history=M.observation_history(baseline)
        for row in training:
            probability=M.conditional(truth,row,history,interfaces)
            output.append(dict(k=cfg['k'],profile=cfg['profile'],hash_seed=cfg['hash_seed'],flow_seed=cfg['flow_seed'],
                               mode=mode,phase='training',step=row['step'],group=row['group'],
                               key_previous_observations=evidence_reuse(row,history,truth),
                               predicted_switch=1-probability[baseline],observed_switch=int(row['egress']!=baseline),
                               probability_observed=probability[row['egress']],surprisal=-math.log(probability[row['egress']])))
            history.append((row,row['egress']))
        for row in holdout:
            # Each held-out marginal uses training only. Holdout outcomes never update this history.
            probability=M.conditional(truth,row,history,interfaces)
            output.append(dict(k=cfg['k'],profile=cfg['profile'],hash_seed=cfg['hash_seed'],flow_seed=cfg['flow_seed'],
                               mode=mode,phase='holdout',step=0,group=row['group'],
                               key_previous_observations=evidence_reuse(row,history,truth),
                               predicted_switch=1-probability[baseline],observed_switch=int(row['egress']!=baseline),
                               probability_observed=probability[row['egress']],surprisal=-math.log(probability[row['egress']])))
    return output

def grouped_diagnostics(rows):
    groups=collections.defaultdict(list)
    for row in rows:
        key=tuple(row[k] for k in ('k','profile','hash_seed','flow_seed','mode','phase','group'))
        groups[key].append(row)
    result=[]
    for key,values in sorted(groups.items()):
        record=dict(zip(('k','profile','hash_seed','flow_seed','mode','phase','group'),key))
        record.update(n=len(values),observed_switch=statistics.mean(r['observed_switch'] for r in values),
                      predicted_switch=statistics.mean(r['predicted_switch'] for r in values),
                      mean_surprisal=statistics.mean(r['surprisal'] for r in values),
                      repeated_key_fraction=statistics.mean(r['key_previous_observations']>0 for r in values))
        record['observed_minus_predicted']=record['observed_switch']-record['predicted_switch']
        result.append(record)
    return result
