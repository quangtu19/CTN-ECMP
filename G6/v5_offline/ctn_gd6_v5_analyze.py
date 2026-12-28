#!/usr/bin/env python3
"""Read-only validation & inference audit for GD6 V5 empirical probe outputs.

Keeps fixed-budget evaluation separate from stopping-rule GD6 V4 comparisons.
Bootstrap resamples only seed-level PAIRS; never treats holdout flows as independent runs.
"""
from __future__ import annotations
import argparse
import collections
import csv
import json
import math
import random
import statistics
import sys
from pathlib import Path

EPS_VALUES = (.005,.02,.05,.10)
IFACES = ('eth2','eth3','eth4','eth5')
STATES = ('equal4','weighted4','remove_eth2','remove_eth3','remove_eth4','remove_eth5')
BUDGETS = (2,4,8,12)


def get_json(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def get_csv(path):
    with Path(path).open(newline='',encoding='utf-8') as f:return list(csv.DictReader(f))
def write_csv(path,rows,columns):
    with Path(path).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,columns,extrasaction='ignore');w.writeheader();w.writerows(rows)
def mean(xs):return statistics.mean(xs) if xs else None

def boot_ci(xs, nboot=4000, seed=717):
    if not xs:return None
    rng = random.Random(seed); n = len(xs)
    res = sorted(statistics.mean(rng.choices(xs,k=n)) for _ in range(nboot))
    return [res[int(.025*(nboot-1))],res[int(.975*(nboot-1))]]


def outcome_scores(p,base_egress,observed,true,model,eps=.02):
    from math import log
    probs={iface:sum(p[s]*model.categorical(base_egress,s,epsilon=eps)[iface] for s in STATES)
           for iface in IFACES}
    return {'egress_logloss_nats': -log(max(probs[observed],1e-300)),
            'egress_brier_4class':sum((probs[i]-int(i==observed))**2 for i in IFACES),
            'egress_top1_correct':int(max(probs,key=probs.get)==observed),
            'state_logloss_nats':-log(max(p[true],1e-300)),
            'state_brier_6class':sum((p[s]-int(s==true))**2 for s in STATES),
            'state_map_correct':int(max(p,key=p.get)==true),
            'state_confidence':max(p.values()),
            'state_entropy_bits':model.entropy(p.values())}


def update_epsilon(p, old, obs, model, eps):
    v={s:p[s]*model.categorical(old,s,epsilon=eps)[obs] for s in STATES}
    den=sum(v.values());return {s:v[s]/den for s in STATES}


def audit_fixed(folder,model):
    meta=get_json(folder/'metadata.json');summary=get_json(folder/'summary.json')
    if meta['status']!='FINISHED':raise ValueError('metadata status != FINISHED')
    if summary['experiment']!='fixed_budget':raise ValueError('unexpected summary experiment')
    target=summary['target'];seed=int(summary['seed']); maxbud=int(summary['n_training_each'])
    if target not in STATES or seed<0 or maxbud<12:raise ValueError('invalid state/seed/budget')
    if meta['target']!=target or int(meta['seed'])!=seed:raise ValueError('metadata mismatch')
    baserows=get_csv(folder/'baseline_catalog.csv')
    if len(baserows)!=summary['n_baseline_probes']:raise ValueError('baseline count mismatch')
    bmap={r['flow_id']:r for r in baserows}
    if len(bmap)!=len(baserows) or any(r['status']!='OK' or r['egress'] not in IFACES for r in baserows):
        raise ValueError('invalid baseline probes')
    for mode in ('eig','random'):
        route=get_json(folder/f'route_{mode}.json')
        if route.get('target')!=target or str(route.get('hash_policy'))!='1':
            raise ValueError(f'wrong route/hash policy for {mode}')
    prefixrows=get_csv(folder/'prefix_scores.csv')
    if len(prefixrows)!=2*len(summary['budgets']):raise ValueError('prefix row count mismatch')
    holdout_sets={};holdout_outcomes={};metrics=[];sensitivity=[]
    for mode in ('eig','random'):
        tr=get_csv(folder/f'training_{mode}.csv')
        ho=get_csv(folder/f'holdout_{mode}.csv')
        if len(tr)!=maxbud or len(ho)!=int(summary['n_holdout_each']):
            raise ValueError(f'{mode}: training/holdout wrong lengths')
        tids={r['flow_id'] for r in tr};hids={r['flow_id'] for r in ho}
        if len(tids)!=len(tr) or len(hids)!=len(ho) or tids & hids:
            raise ValueError(f'{mode}: duplicate or train/holdout overlap')
        if not (tids|hids).issubset(bmap):raise ValueError(f'{mode}: unknown flow IDs')
        if any(int(r['step'])!=i or r['status']!='OK' or r['new_egress'] not in IFACES
               for i,r in enumerate(tr,1)):raise ValueError(f'{mode}: invalid training series')
        if any(r['status']!='OK' or r['new_egress'] not in IFACES for r in ho):
            raise ValueError(f'{mode}: invalid holdout series')
        if any(r['baseline_egress']!=bmap[r['flow_id']]['egress'] for r in tr+ho):
            raise ValueError(f'{mode}: baseline mismatch')
        holdout_sets[mode]=hids
        holdout_outcomes[mode]={r['flow_id']:r['new_egress'] for r in ho}
        for eps in EPS_VALUES:
            p=model.uniform_prior()
            for i,r in enumerate(tr,1):
                p=update_epsilon(p,r['baseline_egress'],r['new_egress'],model,eps)
                if eps==.02:
                    for s in STATES:
                        if abs(p[s]-float(r['p_'+s]))>1e-8:
                            raise ValueError(f'{mode}: posterior replay mismatch step={i}')
                if i not in summary['budgets']:continue
                obs=[outcome_scores(p,rh['baseline_egress'],rh['new_egress'],target,model,eps)
                     for rh in ho]
                record={'run':folder.name,'seed':seed,'target':target,'mode':mode,
                        'budget':i,'epsilon':eps,'holdout_n':len(ho)}
                record.update({k:mean([row[k] for row in obs]) for k in obs[0]})
                if eps==.02:
                    provided=[x for x in prefixrows if x['mode']==mode and int(x['budget'])==i]
                    if len(provided)!=1:raise ValueError(f'{mode}: missing budget {i}')
                    for key in obs[0]:
                        if abs(record[key]-float(provided[0][key]))>1e-8:
                            raise ValueError(f'{mode}: stored metric mismatch budget={i}, {key}')
                    metrics.append(record)
                sensitivity.append(record)
    if holdout_sets['eig']!=holdout_sets['random'] or holdout_outcomes['eig']!=holdout_outcomes['random']:
        raise ValueError('EIG and Random holdout differ')
    n_expected=len(baserows)+16+2*(maxbud+len(holdout_sets['eig']))
    if int(summary['n_total_packet_probes'])!=n_expected:
        raise ValueError('total packet count mismatch')
    return metrics,sensitivity,{'kind':'fixed','run':folder.name,'seed':seed,'target':target,
        'n_catalog':len(baserows),'n_sanity':16,'training_per_method':maxbud,
        'holdout_per_method':len(holdout_sets['eig']), 'physical_probe_count':n_expected}


def audit_map(folder):
    meta=get_json(folder/'metadata.json');s=get_json(folder/'summary.json')
    obs=get_csv(folder/'observations.csv')
    states=('equal4','weighted4','remove_eth3','restored4')
    by={name:{} for name in states}
    for r in obs:
        st=r['state'];fid=r['flow_id']
        if st not in by or fid in by[st] or r['status']!='OK' or r['egress'] not in IFACES:
            raise ValueError('invalid mapping record')
        by[st][fid]=r
    ids=set(by['equal4'])
    if not ids or any(set(by[s])!=ids for s in states):raise ValueError('mapping IDs mismatch')
    for fid in ids:
        cur=by['equal4'][fid]; restored=by['restored4'][fid]
        if cur['egress']!=restored['egress']:raise ValueError('mapping restore drift')
        if any(by[st][fid]['sport']!=cur['sport'] or by[st][fid]['dport']!=cur['dport']
               for st in states):raise ValueError('flow 5-tuple differs across state')
    matrix=[[0]*4 for _ in range(4)]
    for fid in ids:
        orig=by['equal4'][fid]['egress']; new=by['remove_eth3'][fid]['egress']
        matrix[IFACES.index(orig)][IFACES.index(new)]+=1
    moved=len(ids)-sum(matrix[i][i] for i in range(4))
    check=s['comparisons']['equal4_to_remove_eth3']
    if int(check['changed'])!=moved:raise ValueError('summary remapping mismatch')
    weighted=collections.Counter(by['weighted4'][fid]['egress'] for fid in ids)
    return {'kind':'map','run':folder.name,'seed':int(meta.get('seed',0)), 'n_flow':len(ids),
            'changed':moved,'remapping_rate':moved/len(ids),'other_branch_remapped':
            moved-sum(matrix[1]),'remove_eth3_matrix':matrix,
            **{f'weighted_{i}':weighted[i]/len(ids) for i in IFACES}}


def plot(out,paired,mapruns,bootci):
    try:
        import matplotlib;matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        print('WARNING no matplotlib; wrote CSV/JSON only');return
    if paired:
        targets=sorted({r['target'] for r in paired})
        budgets=sorted({r['budget'] for r in paired})
        for target in targets:
            sub=[r for r in paired if r['target']==target]
            fig,ax=plt.subplots(figsize=(8.8,5))
            ax.plot(budgets,[mean([r['eig_egress_logloss'] for r in sub if r['budget']==b]) for b in budgets],
                    marker='o',label='EIG')
            ax.plot(budgets,[mean([r['random_egress_logloss'] for r in sub if r['budget']==b]) for b in budgets],
                    marker='s',label='Random')
            ax.set_xticks(budgets);ax.set_xlabel('Fixed post-change training-probe budget')
            ax.set_ylabel('Mean holdout egress log-loss (nats; lower is better)')
            ax.set_title(f'GD6 V5: matched-budget holdout — {target}')
            ax.grid(alpha=.2);ax.legend();fig.tight_layout()
            fig.savefig(out/f'fixed_logloss_{target}.png',dpi=180);plt.close(fig)
        fig,ax=plt.subplots(figsize=(10,5))
        for target in targets:
            entries=[r for r in bootci if r['target']==target]
            if entries:
                entries.sort(key=lambda r:r['budget'])
                ax.plot([r['budget'] for r in entries],
                        [r['mean_random_minus_eig_egress_logloss'] for r in entries],
                        marker='o',label=target)
        ax.axhline(0,linewidth=.8,color='black')
        ax.set_xlabel('Fixed training budget');ax.set_xticks(budgets)
        ax.set_ylabel('Random − EIG holdout log-loss (positive = EIG better)')
        ax.set_title('GD6 V5: paired mean holdout loss difference by budget')
        ax.grid(alpha=.2);ax.legend();fig.tight_layout()
        fig.savefig(out/'paired_fixed_budget_delta.png',dpi=180);plt.close(fig)
    if mapruns:
        rfc=1/3
        fig,ax=plt.subplots(figsize=(9,5))
        xs=range(1,len(mapruns)+1)
        ax.plot(list(xs),[x['remapping_rate']*100 for x in mapruns],marker='o',label='Observed')
        ax.axhline(rfc*100,linestyle='--',label='RFC 2992 idealized (33.33%)')
        ax.set_xlabel('Flow-set replicate (ordered by seed)');ax.set_ylabel('Remapping rate (%)')
        ax.set_title('GD6 V5: equal4 → remove_eth3 across sampled flow sets')
        ax.grid(alpha=.2);ax.legend();fig.tight_layout()
        fig.savefig(out/'remapping_replicates_vs_rfc.png',dpi=180);plt.close(fig)


def main():
    ap=argparse.ArgumentParser(description='GD6 V5 read-only audit and reporting')
    ap.add_argument('--input',required=True)
    ap.add_argument('--output',required=True,help='NEW output folder (outside input)')
    ap.add_argument('--gd6-dir',required=True)
    a=ap.parse_args()
    inputroot=Path(a.input).expanduser().resolve();out=Path(a.output).expanduser().resolve()
    if not inputroot.is_dir():ap.error('input missing')
    if out==inputroot or inputroot in out.parents:ap.error('output must be OUTSIDE input')
    if out.exists():ap.error('output already exists; choose new name')
    gd6=Path(a.gd6_dir).expanduser().resolve()
    if not (gd6/'ctn_gd6_model.py').is_file():ap.error('gd6-dir missing model')
    sys.path.insert(0,str(gd6))
    import ctn_gd6_model as model
    out.mkdir(parents=True)
    fixed=[];sens=[];mapruns=[];audit=[];issues=[]
    for folder in sorted(inputroot.iterdir()):
        if not folder.is_dir() or not folder.name.startswith(('fixed_','map_')):continue
        if not (folder/'FINISHED').is_file():
            issues.append({'path':str(folder),'problem':'no FINISHED'});continue
        try:
            if folder.name.startswith('fixed_'):
                m,s,rec=audit_fixed(folder,model);fixed.extend(m);sens.extend(s);audit.append(rec)
            elif folder.name.startswith('map_'):
                rr=audit_map(folder);mapruns.append(rr);audit.append({k:v for k,v in rr.items() if k!='remove_eth3_matrix'})
        except (OSError,ValueError,KeyError,TypeError,ZeroDivisionError,IndexError,json.JSONDecodeError) as e:
            issues.append({'path':str(folder),'problem':str(e)})
    if not (fixed or mapruns):
        print('ERROR: No valid data, see issues.csv',file=sys.stderr)
    cols=['run','seed','target','mode','budget','epsilon','holdout_n','egress_logloss_nats',
          'egress_brier_4class','egress_top1_correct','state_logloss_nats','state_brier_6class',
          'state_map_correct','state_confidence','state_entropy_bits']
    write_csv(out/'fixed_scores_verified.csv',fixed,cols)
    write_csv(out/'epsilon_sensitivity_replay.csv',sens,cols)
    mapcols=['kind','run','seed','n_flow','changed','remapping_rate','other_branch_remapped',
             *[f'weighted_{i}' for i in IFACES]]
    write_csv(out/'mapping_replicates.csv',mapruns,mapcols)
    if audit:write_csv(out/'run_cost_audit.csv',audit,sorted(set().union(*[r.keys() for r in audit])))
    joined={}
    for r in fixed:
        key=(r['target'],r['seed'],r['budget'])
        joined.setdefault(key,{})[r['mode']]=r
    paired=[]
    for (target,seed,budget),modes in sorted(joined.items()):
        if set(modes)!={'eig','random'}:
            issues.append({'path':f'{target}:{seed}:{budget}','problem':'missing mode in paired budget'});continue
        e=modes['eig'];r=modes['random']
        paired.append({'target':target,'seed':seed,'budget':budget,
                       'eig_egress_logloss':e['egress_logloss_nats'],
                       'random_egress_logloss':r['egress_logloss_nats'],
                       'delta_egress_logloss':r['egress_logloss_nats']-e['egress_logloss_nats'],
                       'eig_egress_brier':e['egress_brier_4class'],
                       'random_egress_brier':r['egress_brier_4class'],
                       'delta_egress_brier':r['egress_brier_4class']-e['egress_brier_4class'],
                       'eig_state_correct':e['state_map_correct'],
                       'random_state_correct':r['state_map_correct'],
                       'eig_state_logloss':e['state_logloss_nats'],
                       'random_state_logloss':r['state_logloss_nats']})
    paired_cols=['target','seed','budget','eig_egress_logloss','random_egress_logloss',
                 'delta_egress_logloss','eig_egress_brier','random_egress_brier',
                 'delta_egress_brier','eig_state_correct','random_state_correct',
                 'eig_state_logloss','random_state_logloss']
    write_csv(out/'paired_fixed_budget.csv',paired,paired_cols)
    write_csv(out/'integrity_issues.csv',issues,['path','problem'])
    summaryrows=[]
    for key in sorted({(r['target'],r['budget']) for r in paired}):
        sub=[r for r in paired if (r['target'],r['budget'])==key]
        ds=[r['delta_egress_logloss'] for r in sub]
        db=[r['delta_egress_brier'] for r in sub]
        summaryrows.append({'target':key[0],'budget':key[1],'n_seed_pairs':len(sub),
            'mean_random_minus_eig_egress_logloss':mean(ds),
            'bootstrap95_delta_logloss':boot_ci(ds),
            'mean_random_minus_eig_egress_brier':mean(db),
            'bootstrap95_delta_brier':boot_ci(db,seed=718),
            'eig_state_accuracy':mean([r['eig_state_correct'] for r in sub]),
            'random_state_accuracy':mean([r['random_state_correct'] for r in sub])})
    summarycsv=[]
    for r in summaryrows:
        d={k:v for k,v in r.items() if not isinstance(v,list)}
        d.update({'logloss_ci_low':r['bootstrap95_delta_logloss'][0],
                  'logloss_ci_high':r['bootstrap95_delta_logloss'][1],
                  'brier_ci_low':r['bootstrap95_delta_brier'][0],
                  'brier_ci_high':r['bootstrap95_delta_brier'][1]})
        summarycsv.append(d)
    write_csv(out/'paired_bootstrap_ci.csv',summarycsv,
              ['target','budget','n_seed_pairs','mean_random_minus_eig_egress_logloss',
               'logloss_ci_low','logloss_ci_high','mean_random_minus_eig_egress_brier',
               'brier_ci_low','brier_ci_high','eig_state_accuracy','random_state_accuracy'])
    mapruns.sort(key=lambda r:r['seed'])
    maprates=[r['remapping_rate'] for r in mapruns]
    # CI is across separately sampled flow sets, not 256*n independent networks.
    summary={'experiment':'CTN GD6 V5 read-only fixed-budget + mapping audit',
        'n_valid_fixed_runs':len({r['run'] for r in fixed}),
        'n_valid_mapping_replicates':len(mapruns),
        'n_issues':len(issues),'issues':issues,
        'fixed_budget_by_target':summaryrows,
        'mapping_remove_eth3':{'n_runs':len(mapruns),'n_flows_per_run':[r['n_flow'] for r in mapruns],
            'mean_rate':mean(maprates),'bootstrap95_across_flow_sets':boot_ci(maprates),
            'rfc2992_theoretical_equal_region':1/3,
            'mean_minus_rfc_percentage_points':100*(mean(maprates)-1/3) if maprates else None,
            'NOTE':'flow-set bootstrap NOT cross-kernel/generalization interval'},
        'limitations':['EIG selection still based on baseline egress class, not optimized port pairs',
           'Fixed-budget metrics use same held-out flow IDs; no posterior updating on holdout',
           'Budgets are dependent prefixes within each run; CI pairs seed-level rows per budget',
           'Shared kernel, topology, and hash function across seeds limit external validity',
           'Epsilon sensitivity is POST-HOC rescoring of fixed selected paths, NOT rerunning selection',
           'Results generated only from verified empirical data, never from a simulation']}
    (out/'summary_v5.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    plot(out,paired,mapruns,summaryrows)
    print('V5 ANALYSIS:',out)
    print('Verified fixed runs:',summary['n_valid_fixed_runs'],
          'Verified map flow sets:',len(mapruns),'Issues:',len(issues))
    if maprates:print('Mean remapping (across sampled flow sets):',round(100*mean(maprates),3),'%')
    if issues:print('WARNING: inspect integrity_issues.csv; do not report invalid runs')

if __name__=='__main__':main()
