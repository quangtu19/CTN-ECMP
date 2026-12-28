#!/usr/bin/env python3
"""Posterior replay of FIXED observed action sequences; never reselects real actions."""
import argparse,csv
from pathlib import Path
import model as M
import backend as B
from audit import audit_run
from experiment import load,dump

EPSILONS=(.005,.02,.05,.1)
PRIORS={'uniform':dict.fromkeys(M.HYPOTHESES,1.),
        'l3_favor':dict(zip(M.HYPOTHESES,(4.,1.,1.,1.))),
        'both_favor':dict(zip(M.HYPOTHESES,(1.,1.,1.,4.)))}

def replay_run(folder):
    audit_run(folder);md=load(folder/'metadata.json');cfg=md['config'];rows=[]
    for mode in M.METHODS:
        old=load(folder/f'baseline_{mode}.json')[0]['egress'];hold=load(folder/f'holdout_{mode}.json')
        for epsilon in EPSILONS:
            for name,prior in PRIORS.items():
                p=M.prior(prior);history=M.observation_history(old)
                for step,row in enumerate(load(folder/f'training_{mode}.json'),1):
                    p=M.update_observation(p,row,row['egress'],history,B.interfaces(cfg['k']),epsilon);history.append((row,row['egress']))
                    if step in M.BUDGETS:
                        rows.append(dict(run=folder.name,mode=mode,k=cfg['k'],profile=cfg['profile'],budget=step,
                                         epsilon=epsilon,prior=name,synthetic=md['synthetic'],
                                         design='FIXED_ACTION_REPLAY_NOT_RESELECTED',
                                         **M.scores(p,hold,old,B.interfaces(cfg['k']),M.TRUTH[cfg['profile']],history,epsilon)))
    return rows

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
    source=Path(a.run).resolve();out=Path(a.output).resolve()
    if out.exists() or out==source or source in out.parents:raise ValueError('Use new output outside input')
    rows=replay_run(source);out.mkdir(parents=True)
    with (out/'sensitivity_fixed_actions.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    dump(out/'design.json',dict(design='FIXED_ACTION_REPLAY',rows=len(rows),
        warning='This does not measure the performance of reselected EIG under alternative epsilon/prior. Requires new acquisition for that.'))
    print('SENSITIVITY REPLAY COMPLETE',len(rows))
if __name__=='__main__':main()
