#!/usr/bin/env python3
"""Audit CTN phase 5 paired 4-way ECMP experiments. Stdlib-only; plots optional."""
from __future__ import annotations
import argparse
import csv
import json
import math
import random
import statistics as st
from collections import Counter
from pathlib import Path

HYP = ('H_L3','H_SPORT','H_DPORT','H_BOTH')
PROFILES = {'l3': ('0',None,'H_L3'),
            'l4': ('1',None,'H_BOTH'),
            'sport': ('3','23','H_SPORT'),
            'dport': ('3','39','H_DPORT'),
            'both': ('3','55','H_BOTH')}

def read_csv(path):
    with path.open(newline='',encoding='utf-8') as f: return list(csv.DictReader(f))

def median(vals): return st.median(vals) if vals else None

def one(folder,threshold,profile):
    summ=json.loads((folder/'summary.json').read_text(encoding='utf-8'))
    meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
    probes=read_csv(folder/'observations.csv')
    holdout=read_csv(folder/'holdout.csv')
    policy,fields,truth=PROFILES[profile]
    if meta.get('hash_policy')!=policy or (fields is not None and meta.get('hash_fields')!=fields):
        raise ValueError(f'ground truth mismatch: expected policy={policy},fields={fields}; got '
                         f'{meta.get("hash_policy")},{meta.get("hash_fields")}')
    if len(probes)!=summ['n_probes'] or len(holdout)!=summ['holdout_n']:
        raise ValueError('CSV row count != summary count')
    steps=None;entropy=[2.0]
    seen=set();first_four=None
    for i,row in enumerate(probes,1):
        entropy.append(float(row['posterior_entropy']))
        if steps is None and float(row['posterior_entropy'])<threshold: steps=i
        if row['status']=='OK':
            seen.add(row['egress'])
            if len(seen)==4 and first_four is None: first_four=i
    good=sum(r['status']=='OK' for r in probes)
    hold_good=[r for r in holdout if r['status']=='OK']
    hold_loss=st.mean(float(r['log_loss_nats']) for r in hold_good) if hold_good else None
    empirical_switch={}
    for group in ('sport','dport','both'):
        relevant=[r for r in hold_good if r['group']==group]
        empirical_switch[group]=(sum(int(r['changed']) for r in relevant)/len(relevant)) if relevant else None
    return {'seed':str(meta['seed']),'mode':meta['mode'],'profile':profile,'policy':meta['hash_policy'],
            'hash_fields':meta.get('hash_fields',''), 'kernel':meta.get('kernel',''),
            'n_probes':len(probes),'observed':good,'missing_or_mismatch':len(probes)-good,
            'first_entropy_below_threshold':steps,'final_entropy':float(summ['final_entropy_bits']),
            'paths_discovered':len(seen),'first_all_four_paths':first_four,
            'path_counts':summ['path_counts'],'map_hypothesis':summ['map_hypothesis'],
            'ground_truth':truth,'correct_map':int(summ['map_hypothesis']==truth),
            'holdout_observed':len(hold_good),'holdout_n':len(holdout),
            'holdout_mean_logloss_nats':hold_loss,
            'holdout_empirical_switch':empirical_switch,'entropy_curve':entropy}

def bootstrap_mean_95(differences, repeats=2000):
    if len(differences)<2: return None
    rng=random.Random(29037);n=len(differences)
    estimates=sorted(sum(differences[rng.randrange(n)] for _ in range(n))/n for __ in range(repeats))
    return (estimates[int(.025*(repeats-1))],estimates[int(.975*(repeats-1))])

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',required=True)
    ap.add_argument('--threshold',type=float,default=0.1)
    args=ap.parse_args()
    root=Path(args.input)
    if not root.is_dir(): ap.error('Khong co thu muc '+str(root))
    profiles=[p for p in PROFILES if root.name==f'results_gd5_{p}_4ecmp']
    if len(profiles)!=1: ap.error('Thu muc phai co ten results_gd5_{l3|l4|sport|dport|both}_4ecmp')
    profile=profiles[0]
    records=[]
    for seed_dir in sorted(root.glob('seed_*')):
        for mode in ('eig','random'):
            folder=seed_dir/mode
            if not (folder/'summary.json').is_file():
                print('SKIP: chua co summary',folder);continue
            try: records.append(one(folder,args.threshold,profile))
            except (ValueError,KeyError,FileNotFoundError) as exc: print('INVALID:',folder,exc)
    if not records: ap.error('Khong co run hop le')
    for mode in ('eig','random'):
        rows=[r for r in records if r['mode']==mode]
        if not rows: continue
        thresholds=[r['first_entropy_below_threshold'] for r in rows if r['first_entropy_below_threshold'] is not None]
        success=sum(r['first_entropy_below_threshold'] is not None for r in rows)
        accurate=sum(r['correct_map'] for r in rows)
        loss=[r['holdout_mean_logloss_nats'] for r in rows if r['holdout_mean_logloss_nats'] is not None]
        coverage=[r['paths_discovered'] for r in rows]
        print(f'{mode.upper()}: N={len(rows)} cap={sum(r["n_probes"] for r in rows)} '
              f'observed={sum(r["observed"] for r in rows)}/{sum(r["n_probes"] for r in rows)} '
              f'MAP-gt={accurate}/{len(rows)} H<={args.threshold}: {success}/{len(rows)} '
              f'median_steps_success_only={median(thresholds)} '
              f'median_final_H={median([r["final_entropy"] for r in rows]):.4f} '
              f'median_paths_discovered={median(coverage)} '
              f'median_holdout_logloss={median(loss)}')
    pairs={}
    for r in records: pairs.setdefault(r['seed'],{})[r['mode']]=r
    pairs=[(x['eig'],x['random']) for x in pairs.values() if set(x)=={'eig','random'}]
    if pairs:
        # Avoid survivorship bias by censoring no-convergence runs at budget+1.
        stepdiff=[(b['first_entropy_below_threshold'] or (b['n_probes']+1))-
                  (a['first_entropy_below_threshold'] or (a['n_probes']+1)) for a,b in pairs]
        losspairs=[(b['holdout_mean_logloss_nats']-a['holdout_mean_logloss_nats']) for a,b in pairs
                   if a['holdout_mean_logloss_nats'] is not None and b['holdout_mean_logloss_nats'] is not None]
        print('PAIRED:',len(pairs),'median(random_steps - eig_steps) censored=',median(stepdiff),
              'mean_random_minus_eig_steps=',st.mean(stepdiff),'95% bootstrap=',bootstrap_mean_95(stepdiff))
        if losspairs:
            print('PAIRED holdout logloss: mean(random - eig)=',st.mean(losspairs),
                  '95% bootstrap=',bootstrap_mean_95(losspairs),
                  '(positive means EIG better)')
    fields=['seed','mode','profile','policy','hash_fields','kernel','n_probes','observed','missing_or_mismatch',
            'first_entropy_below_threshold','final_entropy','paths_discovered','first_all_four_paths',
            'path_counts','map_hypothesis','ground_truth','correct_map',
            'holdout_observed','holdout_n','holdout_mean_logloss_nats','holdout_empirical_switch']
    with (root/'audit_gd5.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader()
        for r in records: w.writerow({k:r[k] for k in fields})
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        fig,ax=plt.subplots(figsize=(9,5))
        for mode in ('eig','random'):
            rows=[r for r in records if r['mode']==mode]
            if rows:
                cap=min(len(r['entropy_curve']) for r in rows)
                ys=[st.mean(r['entropy_curve'][i] for r in rows) for i in range(cap)]
                ax.plot(range(cap),ys,marker='.',label=f'{mode.upper()} (N={len(rows)})')
        ax.set(title=f'CTN GD5 4-way ECMP: {profile}',xlabel='So probe',ylabel='Mean posterior entropy (bits)')
        ax.grid(True,alpha=.4);ax.legend()
        fig.tight_layout();fig.savefig(root/'entropy_gd5.png',dpi=170);plt.close(fig)
        print('PLOT:',root/'entropy_gd5.png')
    except ImportError:
        print('De tao bieu do: sudo apt install python3-matplotlib')
    print('CSV:',root/'audit_gd5.csv')
    print('CAUTION: entropy is internal model uncertainty. Report MAP accuracy + independent holdout, too.')

if __name__=='__main__':main()
