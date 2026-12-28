#!/usr/bin/env python3
"""Re-audit V5 scores with original model, add known-state reference and CI plot.
Read only. This supplements the original V5 audit, not a V6 dataset conversion.
"""
import argparse,csv,statistics,sys
from pathlib import Path
import ctn_gd6_model as model
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from experiment_v6 import load
from ctn_v6 import write_csv
from audit_v6 import PAT
import re
from ctn_gd6_v5_analyze import audit_fixed,outcome_scores

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
    root=Path(a.input).expanduser();out=Path(a.output).expanduser()
    if out.exists() or root.resolve() in out.resolve().parents:raise ValueError('Output must be new and outside input')
    out.mkdir(parents=True);rows=[];issues=[]
    for d in sorted(root.glob('fixed_*')):
        if not d.is_dir():continue
        try:
            if not (d/'FINISHED').is_file():raise ValueError('No FINISHED')
            metrics,_,_=audit_fixed(d,model)
            def read(name):return list(csv.DictReader((d/name).open()))
            base=read('baseline_catalog.csv');bm={r['flow_id']:r for r in base};md=load(d/'metadata.json');seq=[(r['sport'],r['dport'],r['egress']) for r in base]
            for mode in (['eig','random'] if md['seed']%2 else ['random','eig']):
                tr=read(f'training_{mode}.csv');ho=read(f'holdout_{mode}.csv')
                seq += [(r['sport'],r['dport'],r['egress']) for r in base[:8]]
                seq += [(r['sport'],r['dport'],r['new_egress']) for r in tr+ho]
                for r in tr+ho:
                    if any(r[k]!=bm[r['flow_id']][k] for k in ('sport','dport')):raise ValueError('tuple mismatch')
                    if r['destination_ingress']!='eth'+str(int(r['new_egress'][3:])-1):raise ValueError('ingress mismatch')
            for fn,direction in [('tcpdump_r1.log','Out'),('tcpdump_d.log','In')]:
                text=(d/fn).read_text();raw=[m.groups() for line in text.splitlines() if (m:=PAT.search(line))]
                expected=[(i if direction=='Out' else 'eth'+str(int(i[3:])-1),direction,sp,dp) for sp,dp,i in seq]
                if raw!=expected or re.findall(r'# (\d+) packets dropped by kernel',text)!=['0']:raise ValueError('raw capture mismatch/drop')
            for r in metrics:
                p={s:float(s==r['target']) for s in model.STATES}
                ho=read('holdout_'+r['mode']+'.csv');sc=[outcome_scores(p,h['baseline_egress'],h['new_egress'],r['target'],model) for h in ho]
                r['oracle_logloss']=statistics.mean(x['egress_logloss_nats'] for x in sc)
                r['oracle_brier']=statistics.mean(x['egress_brier_4class'] for x in sc)
                rows.append(r)
        except Exception as e:issues.append({'run':d.name,'error':str(e)})
    write_csv(out/'v5_known_state_reference.csv',rows);write_csv(out/'issues.csv',issues)
    if issues:raise ValueError('V5 invalid runs; inspect issues.csv')
    if not rows:raise ValueError('No V5 fixed runs found')
    print('V5 raw-audited runs:',len({r['run'] for r in rows}),'Output:',out)
if __name__=='__main__':main()
