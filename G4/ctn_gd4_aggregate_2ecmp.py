#!/usr/bin/env python3
"""Audit paired CTN phase4 runs without third-party dependencies.

Read results created by phase4.py --output OUT/seed_NNN, with eig/ and random/.
Threshold is posterior entropy (not a ground-truth accuracy guarantee).
"""
import argparse
import csv
import json
import math
import statistics as st
from collections import Counter
from pathlib import Path

HYP = ('H_L3', 'H_SPORT', 'H_DPORT', 'H_BOTH')

def ent(ps):
    return -sum(p * math.log2(p) for p in ps if p > 0)

def load(folder: Path, threshold: float):
    summ = json.loads((folder/'summary.json').read_text(encoding='utf-8'))
    meta = json.loads((folder/'metadata.json').read_text(encoding='utf-8'))
    with (folder/'observations.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    steps = None
    curves = [2.0]
    for i, r in enumerate(rows, 1):
        curve_point = ent([float(r[h]) for h in HYP])
        curves.append(curve_point)
        if steps is None and curve_point < threshold:
            steps = i
    observed = Counter(r['egress'] for r in rows)
    maxp = max(summ['posterior'], key=summ['posterior'].get)
    gt = {'0':'H_L3', '1':'H_BOTH'}.get(str(meta.get('hash_policy','')))
    return {'mode':meta['mode'], 'seed':meta['seed'], 'hash_policy':meta.get('hash_policy',''),
            'kernel':meta.get('kernel',''), 'n_probes':summ['n_probes'],
            'n_observed':summ['n_observed'], 'observed':dict(observed),
            'final_entropy':curves[-1], 'steps_to_threshold':steps,
            'map_hypothesis':maxp, 'expected_hypothesis':gt,
            'correct_map': '' if not gt else int(gt==maxp)}

def median(v):
    return 'NA' if not v else f'{st.median(v):.2f}'

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--input', default='results-phase4-repeat')
    p.add_argument('--threshold', type=float, default=0.1)
    args=p.parse_args()
    root=Path(args.input)
    if not root.is_dir():
        p.error(f'Khong tim thay thu muc {root}')
    records=[]
    for folder in sorted(root.glob('seed_*')):
        for mode in ('eig','random'):
            d=folder/mode
            if (d/'summary.json').exists():
                try:
                    records.append(load(d,args.threshold))
                except (ValueError,KeyError,FileNotFoundError,ZeroDivisionError) as exc:
                    print(f'BO QUA {d}: {exc}')
    if not records:
        p.error('Khong thay run hop le')
    outfile=root/'audit_runs.csv'
    with outfile.open('w', encoding='utf-8',newline='') as f:
        fields=['seed','mode','hash_policy','kernel','n_probes','n_observed','observed','final_entropy',
                'steps_to_threshold','map_hypothesis','expected_hypothesis','correct_map']
        writer=csv.DictWriter(f,fieldnames=fields)
        writer.writeheader();writer.writerows(records)
    policies={r['hash_policy'] for r in records}
    if len(policies)>1:
        print('CANH BAO: ket qua gom nhieu hash policy; khong nen gop de ket luan.')
    for mode in ('eig','random'):
        rs=[r for r in records if r['mode']==mode]
        if not rs: continue
        hit=[r['steps_to_threshold'] for r in rs if r['steps_to_threshold'] is not None]
        missing=sum(r['n_probes']-r['n_observed'] for r in rs)
        correct=[r['correct_map'] for r in rs if r['correct_map']!='']
        print(f'{mode.upper()}: {len(rs)} lan; cap={sum(r["n_probes"] for r in rs)}; ' 
              f'missing={missing}; H cuoi median={st.median(r["final_entropy"] for r in rs):.4f} bit; '
              f'dat nguong {args.threshold} bit: {len(hit)}/{len(rs)}; '
              f'so probe trung vi (chi lan dat nguong)={median(hit)}; '
              f'MAP dung so voi policy={"NA" if not correct else f"{sum(correct)}/{len(correct)}"}')
    paired={}
    for r in records:
        paired.setdefault(r['seed'],{})[r['mode']]=r
    diffs=[]
    for seed,mm in paired.items():
        if 'eig' in mm and 'random' in mm:
            e=mm['eig']['steps_to_threshold'];rnd=mm['random']['steps_to_threshold']
            if e is not None and rnd is not None: diffs.append(rnd-e)
    print(f'Cap cung dat nguong: {len(diffs)}; median(random_steps - eig_steps)={median(diffs)}; ' 
          f'so cap EIG it probe hon={sum(d>0 for d in diffs)}')
    print('Luu:',outfile)
    print('Luu y: Entropy la tu tin cua mo hinh, KHONG PHAI do chinh xac tu dong.')
if __name__ == '__main__':main()
