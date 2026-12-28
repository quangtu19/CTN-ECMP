#!/usr/bin/env python3
"""CTN V6 CLI: check, run, analyze, calibrate, assess, archive, verify."""
import argparse,contextlib,csv,fcntl,hashlib,itertools,json,math,os,random,statistics,sys,tarfile
from pathlib import Path
import model_v6 as M
import backend_v6 as B
from experiment_v6 import run,load,dump,code_hashes
from audit_v6 import audit_run
ROOT=Path(__file__).resolve().parent

def configs(name):
    c=load(ROOT/'campaigns'/f'{name}.json');out=[]
    for hs,fs,target,eps,prior,mask in itertools.product(c['hash_seeds'],range(c['seed_start'],c['seed_start']+c['n']),c['targets'],c['epsilons'],c['priors'],c.get('mask_rates',[0])):
        out.append(dict(kind=c.get('kind','fixed'),hash_seed=hs,flow_seed=fs,target=target,epsilon=eps,prior=prior,mask_rate=mask,
                        catalog=c.get('catalog',120),holdout=c.get('holdout',24),budget=12,map_flows=c.get('map_flows',256),timeout=2.0))
    return out

def ident(c):return hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest()[:20]
def write_csv(p,rows):
    if not rows:p.write_text('');return
    cols=list(dict.fromkeys(k for r in rows for k in r))
    with p.open('w',newline='') as f:
        w=csv.DictWriter(f,cols);w.writeheader();w.writerows(rows)
@contextlib.contextmanager
def lock():
    fd=os.open(os.environ.get('CTN_V6_LOCK','/tmp/ctn_gd6_v6.lock'),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
    finally:os.close(fd)
def all_scores(root):
    manifest=load(root/'campaign.json');rows=[];issues=[];seen=set()
    if manifest['code']!=code_hashes():raise ValueError('Analysis code differs from campaign; use the archived code version')
    for c in manifest['configs']:
        d=root/ident(c)
        try:
            m=load(d/'metadata.json')
            if m['config']!=c or m['code']!=manifest['code'] or m['synthetic']!=manifest['synthetic']:raise ValueError('config/code/synthetic mismatch')
            key=ident(c)
            if key in seen:raise ValueError('duplicate experiment')
            seen.add(key);rows+=audit_run(d)
        except Exception as e:issues.append({'run':d.name,'error':str(e)})
    unexpected=[d.name for d in root.iterdir() if d.is_dir() and d.name not in {ident(c) for c in manifest['configs']}]
    issues += [{'run':d,'error':'unexpected folder; isolate interrupted outputs outside campaign'} for d in unexpected]
    return manifest,rows,issues

def boot_pair(group,nboot=3000):
    """Resample hash-seed clusters, then paired flow sets within selected cluster.
    With only three hash seeds this is exploratory, not a population guarantee.
    """
    by={}
    for h,d in group:by.setdefault(h,[]).append(d)
    hs=sorted(by);rng=random.Random(66291);est=[]
    for _ in range(nboot):
        selected=rng.choices(hs,k=len(hs));means=[]
        for h in selected:means.append(statistics.mean(rng.choices(by[h],k=len(by[h]))))
        est.append(statistics.mean(means))
    est.sort();return est[int(.025*(nboot-1))],est[int(.975*(nboot-1))]
def analyze(root,out):
    if out.exists():raise ValueError('Analysis output exists; choose NEW path')
    out.mkdir(parents=True);manifest,rows,issues=all_scores(root)
    write_csv(out/'integrity_issues.csv',issues);write_csv(out/'scores.csv',rows)
    dump(out/'audit_summary.json',{'planned':len(manifest['configs']),'valid':len({x['run'] for x in rows}),'issues':issues,'synthetic':manifest['synthetic']})
    if issues:raise ValueError('Incomplete/invalid campaign: audit saved, inferential summaries intentionally NOT generated')
    grouped={};paired=[]
    for r in rows:
        if r['kind']=='fixed':
            key=(r['hash_seed'],r['flow_seed'],r['target'],r['epsilon'],r['prior'],r['mask_rate'],r['budget'])
            grouped.setdefault(key,{})[r['mode']]=r
    for key,m in grouped.items():
        if set(m)!=set(M.METHODS):raise ValueError('unpaired methods')
        for baseline in M.METHODS[:-1]:
            e=m['eig'];b=m[baseline]
            paired.append(dict(hash_seed=key[0],flow_seed=key[1],target=key[2],epsilon=key[3],prior=key[4],mask_rate=key[5],budget=key[6],baseline=baseline,
                               delta_logloss=b['logloss']-e['logloss'],delta_brier=b['brier']-e['brier']))
    write_csv(out/'paired_differences.csv',paired)
    metric_groups={}
    for r in rows:
        if r['kind']=='fixed':
            key=tuple(r[k] for k in ('target','epsilon','prior','mask_rate','mode','budget'))
            metric_groups.setdefault(key,[]).append(r)
    metric_summary=[]
    for key,rr in sorted(metric_groups.items()):
        record=dict(zip(('target','epsilon','prior','mask_rate','mode','budget'),key));record['n']=len(rr)
        for metric in ('logloss','brier','correct','confidence','oracle_logloss','oracle_brier','elapsed_s','observed'):
            values=[r[metric] for r in rr if r[metric] is not None]
            record['mean_'+metric]=statistics.mean(values) if values else None
        metric_summary.append(record)
    write_csv(out/'metric_summary.csv',metric_summary)
    groups={}
    for r in paired:
        key=tuple(r[k] for k in ('target','epsilon','prior','mask_rate','budget','baseline'));groups.setdefault(key,[]).append(r)
    summary=[]
    for key,rr in sorted(groups.items()):
        row=dict(zip(('target','epsilon','prior','mask_rate','budget','baseline'),key));row['n_pairs']=len(rr);row['n_hash_seeds']=len({r['hash_seed'] for r in rr})
        for metric in ('logloss','brier'):
            vals=[(r['hash_seed'],r['delta_'+metric]) for r in rr];lo,hi=boot_pair(vals)
            row.update({f'mean_delta_{metric}':statistics.mean(x[1] for x in vals),f'{metric}_ci_low':lo,f'{metric}_ci_high':hi})
        summary.append(row)
    write_csv(out/'paired_ci.csv',summary)
    maps=[r for r in rows if r['kind']=='map'];write_csv(out/'mapping.csv',maps)
    if maps:
        vals=[(r['hash_seed'],r['rate']) for r in maps];lo,hi=boot_pair(vals)
        dump(out/'mapping_summary.json',dict(n=len(maps),mean=statistics.mean(x[1] for x in vals),ci=[lo,hi],reference=1/3,scope='sampled flow sets and selected hash seeds, not all Linux kernels'))
    cost=[]
    for c in manifest['configs']:
        d=root/ident(c);md=load(d/'metadata.json')
        cost.append({'run':d.name,'kind':c['kind'],'baseline':c['catalog'] if c['kind']=='fixed' else 0,'sanity':32 if c['kind']=='fixed' else 0,
                     'training':48 if c['kind']=='fixed' else 0,'holdout':4*c['holdout'] if c['kind']=='fixed' else 0,'physical_total':md['physical_probe_count']})
    write_csv(out/'cost.csv',cost)
    try:plots(rows,summary,out,manifest['synthetic'])
    except ImportError:print('matplotlib absent: CSV/JSON still complete')
    (out/'READ_ME.txt').write_text('SYNTHETIC TEST ONLY\n' if manifest['synthetic'] else 'REAL CAPTURE DATA\n')
    print('Analysis complete:',out)
def plots(rows,summary,out,synthetic):
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    prefix='SYNTHETIC — ' if synthetic else ''
    keys=sorted({(r['target'],r['epsilon'],r['prior'],r['mask_rate']) for r in rows if r['kind']=='fixed'})
    for target,eps,prior,mask in keys:
        sub=[r for r in rows if r['kind']=='fixed' and (r['target'],r['epsilon'],r['prior'],r['mask_rate'])==(target,eps,prior,mask)]
        fig,ax=plt.subplots(figsize=(9,5))
        for mode in M.METHODS:
            ys=[statistics.mean(r['logloss'] for r in sub if r['mode']==mode and r['budget']==b) for b in (2,4,8,12)]
            ax.plot((2,4,8,12),ys,'o-',label=mode)
        oracle=[r['oracle_logloss'] for r in sub if r['oracle_logloss'] is not None]
        if oracle:ax.axhline(statistics.mean(oracle),ls='--',color='gray',label='Known-state model reference')
        ax.set(title=prefix+f'{target}; eps={eps}; prior={prior}; mask={mask}',xlabel='Sent post-change training probes',ylabel='Holdout egress log-loss (nats)');ax.set_xticks([2,4,8,12]);ax.grid(alpha=.2);ax.legend();fig.tight_layout();fig.savefig(out/f'loss_{target}_{eps}_{prior}_{mask}.png',dpi=160);plt.close(fig)
        fig,ax=plt.subplots(figsize=(9,5))
        for j,baseline in enumerate(M.METHODS[:-1]):
            rr=sorted([r for r in summary if (r['target'],r['epsilon'],r['prior'],r['mask_rate'],r['baseline'])==(target,eps,prior,mask,baseline)],key=lambda r:r['budget'])
            xs=[r['budget']+(j-1)*.12 for r in rr];ys=[r['mean_delta_logloss'] for r in rr]
            ax.plot(xs,ys,'o',label=baseline+' − EIG')
            ax.vlines(xs,[r['logloss_ci_low'] for r in rr],[r['logloss_ci_high'] for r in rr])
        ax.axhline(0,color='black',lw=.8);ax.set(title=prefix+f'{target}: paired differences, exploratory 95% CI',xlabel='Training budget',ylabel='Baseline − EIG log-loss');ax.set_xticks([2,4,8,12]);ax.legend();ax.grid(alpha=.2);fig.tight_layout();fig.savefig(out/f'delta_{target}_{eps}_{prior}_{mask}.png',dpi=160);plt.close(fig)
    maps=[r for r in rows if r['kind']=='map']
    if maps:
        fig,ax=plt.subplots(figsize=(9,5));ax.scatter(range(1,len(maps)+1),[r['rate']*100 for r in maps]);ax.axhline(100/3,ls='--',label='Idealized 1/3 reference');ax.set(title=prefix+'Remapping across sampled flow sets',xlabel='Replicate index (not time)',ylabel='Remapped flows (%)');ax.legend();fig.tight_layout();fig.savefig(out/'remapping.png',dpi=160);plt.close(fig)

def signature(c):return (c['hash_seed'],c['epsilon'],c['prior'],c['mask_rate'])
def calibrate(root,path):
    if path.exists():raise ValueError('Threshold file exists')
    manifest,rows,issues=all_scores(root)
    if issues:raise ValueError('Calibration has invalid runs')
    if any(c['target'] not in M.STATES or c['kind']!='fixed' for c in manifest['configs']):raise ValueError('Calibration must contain only supported states')
    thresholds={}
    for mode,budget in itertools.product(M.METHODS,(2,4,8,12)):
        values=sorted(r['mean_surprise'] for r in rows if r['mode']==mode and r['budget']==budget and r['mean_surprise'] is not None)
        # Conservative empirical 95% upper quantile; no distribution-free claim for adaptive sequences.
        rank=math.ceil(.95*(len(values)+1))
        if rank>len(values):raise ValueError('Need at least 19 calibration runs for empirical threshold')
        thresholds[f'{mode}:{budget}']=values[rank-1]
    dump(path,{'synthetic':manifest['synthetic'],'code':manifest['code'],'signatures':[list(x) for x in sorted({signature(c) for c in manifest['configs']})],
               'calibration_flow_seeds':sorted({c['flow_seed'] for c in manifest['configs']}),'thresholds':thresholds,'rule':'reject if mean prequential surprisal > empirical95; otherwise abstain if confidence < .95; else identify. Exploratory, not conformal guarantee.'})
    print('Frozen thresholds:',path)
def assess(root,threshold_file,out):
    if out.exists():raise ValueError('Output exists')
    manifest,rows,issues=all_scores(root);t=load(threshold_file)
    if issues:raise ValueError('Assessment campaign invalid')
    if t['code']!=manifest['code'] or t['synthetic']!=manifest['synthetic']:raise ValueError('Calibration code/data type mismatch')
    for c in manifest['configs']:
        if c['flow_seed'] in t['calibration_flow_seeds']:raise ValueError('Calibration/test seed overlap')
        if list(signature(c)) not in t['signatures']:raise ValueError('Uncalibrated hash/epsilon/prior/mask configuration')
    result=[]
    for r in rows:
        if r['kind']!='fixed':continue
        surprise=r['mean_surprise'];reject=surprise is not None and surprise>t['thresholds'][f"{r['mode']}:{r['budget']}"]
        decision='REJECT_MODEL' if reject else 'ABSTAIN' if r['confidence']<.95 else 'IDENTIFY'
        result.append({**r,'decision':decision,'ood':r['target'] not in M.STATES,'confident_wrong':decision=='IDENTIFY' and r['correct']!=1})
    out.mkdir(parents=True);write_csv(out/'decisions.csv',result);groups={}
    for r in result:groups.setdefault((r['target'],r['mode'],r['budget']),[]).append(r)
    summary=[]
    for (target,mode,budget),rr in groups.items():
        summary.append(dict(target=target,mode=mode,budget=budget,n=len(rr),reject_rate=statistics.mean(r['decision']=='REJECT_MODEL' for r in rr),abstain_rate=statistics.mean(r['decision']=='ABSTAIN' for r in rr),confident_wrong_rate=statistics.mean(r['confident_wrong'] for r in rr)))
    write_csv(out/'decision_summary.csv',summary);print('Assessment:',out)
def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    sub.add_parser('verify');sub.add_parser('check')
    q=sub.add_parser('run');q.add_argument('campaign',choices=[x.stem for x in (ROOT/'campaigns').glob('*.json')]);q.add_argument('--output',required=True);q.add_argument('--simulate',action='store_true');q.add_argument('--limit',type=int,help='Run only first N planned jobs now; resume same command later')
    for name in ('analyze','calibrate'):
        q=sub.add_parser(name);q.add_argument('--input',required=True);q.add_argument('--output',required=True)
    q=sub.add_parser('assess');q.add_argument('--input',required=True);q.add_argument('--thresholds',required=True);q.add_argument('--output',required=True)
    q=sub.add_parser('archive');q.add_argument('--input',required=True);q.add_argument('--output',required=True)
    a=p.parse_args()
    if a.cmd=='verify':
        manifest=load(ROOT/'PACKAGE_MANIFEST.json')
        for name,sha in manifest.items():
            if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=sha:raise ValueError('Package changed: '+name)
        print('PACKAGE CHECK PASS');return
    if a.cmd=='check':
        B.C.check_tools();B.C.check_lab();print('route',B.route_json());print('hash seed',B.seed_get())
        print('CHECK PASS: only prerequisite check; pilot must validate real captures');return
    if a.cmd=='run':
        if not a.simulate and os.geteuid()!=0:raise ValueError('Use sudo for real run')
        root=Path(a.output).expanduser().resolve()
        if root==ROOT or ROOT in root.parents:raise ValueError('Output must be outside package directory')
        if a.simulate and 'SYNTHETIC' not in str(root):raise ValueError('Simulator output path MUST contain SYNTHETIC')
        conf=configs(a.campaign);manifest={'campaign':a.campaign,'synthetic':a.simulate,'configs':conf,'code':code_hashes()}
        root.mkdir(parents=True,exist_ok=True)
        old=root/'campaign.json'
        if old.exists():
            if load(old)!=manifest:raise ValueError('Campaign/code changed: choose a new output root')
        else:
            if any(root.iterdir()):raise ValueError('Output nonempty without campaign manifest')
            dump(old,manifest)
        total=sum(4*c['map_flows'] if c['kind']=='map' else c['catalog']+32+4*(12+c['holdout']) for c in conf)
        print(f'Plan: {len(conf)} runs, {total} physical UDP probes; synthetic={a.simulate}',flush=True)
        if not a.simulate:B.C.install_interrupt_handling()
        with lock():
            for i,c in enumerate(conf):
                if a.limit is not None and i>=a.limit:break
                dest=root/ident(c)
                if dest.exists():
                    md=load(dest/'metadata.json')
                    if md['config']!=c or md['code']!=manifest['code'] or md['synthetic']!=a.simulate:raise ValueError('Existing run mismatch')
                    audit_run(dest);print('SKIP verified',i+1,flush=True);continue
                print(f'RUN {i+1}/{len(conf)} {c}',flush=True);run(dest,c,a.simulate)
        return
    root=Path(a.input).expanduser().resolve();out=Path(a.output).expanduser().resolve()
    if out==root or root in out.parents:raise ValueError('Output must be outside input')
    if a.cmd=='analyze':analyze(root,out)
    elif a.cmd=='calibrate':calibrate(root,out)
    elif a.cmd=='assess':assess(root,Path(a.thresholds).expanduser(),out)
    elif a.cmd=='archive':
        if out.exists():raise ValueError('Archive exists')
        with tarfile.open(out,'w:gz') as tar:tar.add(root,arcname=root.name)
        print('Archived:',out)
if __name__=='__main__':
    try:main()
    except (Exception,KeyboardInterrupt) as e:print('STOP:',e,file=sys.stderr);sys.exit(1)
