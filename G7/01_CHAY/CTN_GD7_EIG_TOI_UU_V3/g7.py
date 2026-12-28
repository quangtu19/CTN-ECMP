#!/usr/bin/env python3
"""CLI for CTN G7 paired, cross-topology hash-field evaluation."""
import argparse
import collections
import contextlib
import csv
import fcntl
import hashlib
import itertools
import json
import os
from pathlib import Path
import random
import statistics
import sys
import tarfile
import model as M
import backend as B
from experiment import dump,load,hashes,run
from audit import audit_run
import campaign_guard as G
from likelihood_plan import PAIRED_STAGES, paired_configs

ROOT=Path(__file__).resolve().parent

def configs(name):
    if name in PAIRED_STAGES:
        return paired_configs(name, M.PROFILES)
    if name=='pilot':hs=[12345];seeds=range(12001,12003)
    elif name=='full':hs=[12345,23456,34567];seeds=range(13001,13011)
    else:raise ValueError(name)
    return [dict(k=k,profile=p,hash_seed=h,flow_seed=s,epsilon=M.EPSILON,budget=32)
            for k,p,h,s in itertools.product((2,4),M.PROFILES,hs,seeds)]

def ident(cfg):return hashlib.sha256(json.dumps(cfg,sort_keys=True).encode()).hexdigest()[:20]

def write_csv(path,rows):
    if not rows:path.write_text('');return
    columns=list(dict.fromkeys(key for r in rows for key in r))
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,columns);w.writeheader();w.writerows(rows)

from lab_lock import lock

def campaign_scores(folder):
    manifest=load(folder/'campaign.json')
    if manifest['code']!=hashes():raise ValueError('Code/protocol differs from campaign. Use its archived package.')
    expected=configs(manifest['name'])
    if manifest['configs']!=expected:raise ValueError('Campaign plan changed')
    rows=[];issues=[];environments=set()
    for cfg in expected:
        d=folder/ident(cfg)
        try:
            md=load(d/'metadata.json')
            if md['config']!=cfg or md['code']!=manifest['code'] or md['synthetic']!=manifest['synthetic']:
                raise ValueError('Run provenance mismatch')
            audited=audit_run(d)
            if 'environment' in manifest:
                G.require_environment(manifest['environment'],G.signature(load(d/'environment.json'),manifest['synthetic']))
            if not manifest['synthetic']:
                env=load(d/'environment.json')
                signature=(env['kernel'],env['python'],tuple(sorted((n,v[0]['Image']) for n,v in env['nodes'].items())))
                environments.add(signature)
            rows+=audited
        except Exception as error:issues.append(dict(run=d.name,error=str(error)))
    extra=[p.name for p in folder.iterdir() if p.is_dir() and p.name not in {ident(c) for c in expected}]
    issues += [dict(run=p,error='Unexpected folder') for p in extra]
    if len(environments)>1:issues.append(dict(run='CAMPAIGN',error='Kernel/Python/container image changed across runs'))
    return manifest,rows,issues

def boot(values):
    by=collections.defaultdict(list)
    for h,v in values:by[h].append(v)
    hs=sorted(by);rng=random.Random(77419);estimates=[]
    for _ in range(2500):
        selected=rng.choices(hs,k=len(hs))
        estimates.append(statistics.mean(statistics.mean(rng.choices(by[h],k=len(by[h]))) for h in selected))
    estimates.sort();return estimates[int(.025*2499)],estimates[int(.975*2499)]

def analyze(source,out,history_root=None,history_audit=None):
    if out.exists() or out==source or source in out.parents:raise ValueError('Choose new output outside campaign')
    if history_root and history_audit is None:raise ValueError('--history requires --history-audit from certify_history.py')
    if load(source / 'campaign.json')['name'] in PAIRED_STAGES:
        if history_root or history_audit:
            raise ValueError('Use the paired campaign directly for likelihood analysis')
        from likelihood_analysis import analyze_paired
        return analyze_paired(source, out)
    historical_receipt=None
    if history_root:
        from history_provenance import verify
        historical_receipt=verify(history_root,history_audit,ROOT)
    out.mkdir(parents=True);manifest,rows,issues=campaign_scores(source)
    write_csv(out/'issues.csv',issues);write_csv(out/'scores.csv',rows)
    status=dict(planned=len(manifest['configs']),valid=len({r['run'] for r in rows}),issues=issues,synthetic=manifest['synthetic'])
    dump(out/'audit_summary.json',status)
    if issues:raise ValueError('Campaign incomplete/invalid. Audit saved, inference stopped.')
    groups=collections.defaultdict(list);pairs=collections.defaultdict(dict)
    for r in rows:
        groups[(r['k'],r['profile'],r['mode'],r['budget'])].append(r)
        pairs[(r['k'],r['profile'],r['hash_seed'],r['flow_seed'],r['budget'])][r['mode']]=r
    summaries=[]
    metrics=('correct','map_tie_count','tie_fractional_accuracy','logloss','brier','n_branches','coverage','training_elapsed_s','selection_total_s','update_total_s','capture_total_s','baseline_s','configure_s','initialization_s')
    if all(r.get('timing_contract')=='T04' for r in rows):
        metrics+=('sanity_s','algorithm_total_s','recording_total_s','training_other_s','holdout_s','method_total_s','measured_run_s','cleanup_s')
    for key,rr in sorted(groups.items()):
        row=dict(zip(('k','profile','mode','budget'),key));row.update(n_runs=len(rr),n_hash_seeds=len({r['hash_seed'] for r in rr}))
        for metric in metrics:
            vs=[r[metric] for r in rr];row['mean_'+metric]=statistics.mean(vs);row['sd_'+metric]=statistics.stdev(vs) if len(vs)>1 else 0
        lo,hi=boot([(r['hash_seed'],r['logloss']) for r in rr]);row.update(logloss_ci_low=lo,logloss_ci_high=hi)
        summaries.append(row)
    write_csv(out/'summary.csv',summaries)
    deltas=[]
    for key,rr in pairs.items():
        if set(rr)!=set(M.METHODS):raise ValueError('Unpaired methods')
        for baseline in ('sequential','random'):
            row=dict(zip(('k','profile','hash_seed','flow_seed','budget'),key));row['baseline']=baseline
            for metric in ('logloss','brier','correct','coverage','selection_total_s'):
                row['delta_'+metric]=rr[baseline][metric]-rr['eig'][metric]
            deltas.append(row)
    write_csv(out/'paired_differences.csv',deltas)
    grouped=collections.defaultdict(list)
    for r in deltas:grouped[(r['k'],r['profile'],r['budget'],r['baseline'])].append(r)
    differences=[]
    for key,rr in sorted(grouped.items()):
        row=dict(zip(('k','profile','budget','baseline'),key));row['n_pairs']=len(rr)
        for metric in ('logloss','brier','correct','coverage','selection_total_s'):
            lo,hi=boot([(r['hash_seed'],r['delta_'+metric]) for r in rr]);row.update({f'mean_delta_{metric}':statistics.mean(r['delta_'+metric] for r in rr),f'{metric}_ci_low':lo,f'{metric}_ci_high':hi})
        differences.append(row)
    write_csv(out/'paired_ci.csv',differences)
    by_seed=[]
    for key,rr in groups.items():
        for h in sorted({r['hash_seed'] for r in rr}):
            subset=[r for r in rr if r['hash_seed']==h]
            by_seed.append(dict(zip(('k','profile','mode','budget'),key))|dict(hash_seed=h,n=len(subset),accuracy=statistics.mean(r['correct'] for r in subset),logloss=statistics.mean(r['logloss'] for r in subset)))
    write_csv(out/'by_hash_seed.csv',by_seed)
    from analysis_extra import diagnostics,grouped_diagnostics,first_hit_summary
    raw_diagnostics=[]
    for cfg in manifest['configs']:
        d=source/ident(cfg);trials=[]
        for mode in M.METHODS:
            baseline=load(d/f'baseline_{mode}.json')[0]['egress']
            trials.append((mode,baseline,load(d/f'training_{mode}.json'),load(d/f'holdout_{mode}.json')))
        raw_diagnostics+=diagnostics(trials,cfg,B.interfaces(cfg['k']))
    write_csv(out/'likelihood_observations.csv',raw_diagnostics)
    write_csv(out/'likelihood_check.csv',grouped_diagnostics(raw_diagnostics))
    calibration_groups=collections.defaultdict(list)
    for row in grouped_diagnostics(raw_diagnostics):
        calibration_groups[(row['k'],row['profile'],row['mode'],row['phase'],row['group'])].append(row)
    calibration=[]
    for key,rr in sorted(calibration_groups.items()):
        lo,hi=boot([(r['hash_seed'],r['observed_minus_predicted']) for r in rr])
        calibration.append(dict(zip(('k','profile','mode','phase','group'),key))|dict(
            n_flow_sets=len(rr),n_hash_seeds=len({r['hash_seed'] for r in rr}),
            observed_switch=statistics.mean(r['observed_switch'] for r in rr),
            predicted_switch=statistics.mean(r['predicted_switch'] for r in rr),
            mean_residual=statistics.mean(r['observed_minus_predicted'] for r in rr),
            residual_ci_low=lo,residual_ci_high=hi,
            interpretation='Exploratory grouped residual under known-truth model. No refit; repeated effective keys use observed training history.'))
    write_csv(out/'likelihood_summary.csv',calibration)
    separation=[]
    for k in (2,4):
        history=M.observation_history('eth2')
        probes={g:next(f for f in M.pools(1)[0] if f['group']==g) for g in M.GROUPS}
        for h1,h2 in itertools.combinations(M.HYPOTHESES,2):
            distances={}
            for group,flow in probes.items():
                a=M.conditional(h1,flow,history,B.interfaces(k));b=M.conditional(h2,flow,history,B.interfaces(k))
                distances[group]=sum(abs(a[i]-b[i]) for i in B.interfaces(k))/2
            separation.append(dict(k=k,h1=h1,h2=h2,max_total_variation=max(distances.values()),
                                   sport_tv=distances['sport'],dport_tv=distances['dport'],both_tv=distances['both']))
    write_csv(out/'model_identifiability.csv',separation)
    # Retain censored runs when reporting first-hit probe efficiency.
    efficiency=[]
    for key,rr in sorted(groups.items()):
        k,profile,mode,budget=key
        for metric in ('retrospective_first95','first_all_branches'):
            report=first_hit_summary([r[metric] for r in rr],budget)
            if metric=='retrospective_first95':
                reached=[r for r in rr if r[metric] is not None]
                report['n_confident_wrong_at_first_hit']=sum(r['correct_at_first95']==0 for r in reached)
                report['wrong_fraction_among_reached']=statistics.mean(1-r['correct_at_first95'] for r in reached) if reached else None
            efficiency.append(dict(k=k,profile=profile,mode=mode,budget=budget,criterion=metric,**report))
    write_csv(out/'probe_efficiency_censored.csv',efficiency)
    comparisons=[]
    if history_root:
        h=history_root.resolve()
        for k in (2,4):
            for profile in M.PROFILES:
                if k==2 and profile not in ('l3','both'):continue
                oldfile=(h/'packages/CTN_Giai_doan_4'/('results_policy'+('0' if profile=='l3' else '1'))/'audit_runs.csv') if k==2 else (h/'packages/CTN_Giai_doan_5_4ECMP'/('results_gd5_'+profile+'_4ecmp')/'audit_gd5.csv')
                if not oldfile.is_file():raise ValueError('Historical results missing: '+str(oldfile))
                with oldfile.open() as f:oldrows=list(csv.DictReader(f))
                for mode in ('eig','random'):
                    rr=[r for r in oldrows if r['mode']==mode];new=[r for r in rows if r['k']==k and r['profile']==profile and r['mode']==mode and r['budget']==32]
                    comparisons.append(dict(k=k,profile=profile,mode=mode,historical_source=str(oldfile),historical_n=len(rr),historical_observed_accuracy=statistics.mean(int(r['correct_map']) for r in rr),new_n=len(new),new_accuracy_at32=statistics.mean(r['correct'] for r in new),interpretation='Separate designs, budgets, likelihood and flow seeds. Descriptive historical alignment; no paired significance or pooled accuracy.'))
        v6=h/'GD6_V6_OUTPUT/main/campaign.json'
        if not v6.is_file():raise ValueError('Missing completed G6 source')
    write_csv(out/'historical_alignment.csv',comparisons)
    if history_root:
        from history_provenance import verify
        if verify(history_root,history_audit,ROOT)!=historical_receipt:raise ValueError('Historical source changed during analysis')
        dump(out/'historical_source_sha256.json',historical_receipt)
    plot(out,summaries,manifest['synthetic'])
    from timing import cost_contract
    dump(out/'cost.json',cost_contract(len(manifest['configs']),manifest['synthetic']))
    write_csv(out/'runtime_breakdown.csv',[{k:r[k] for k in ('run','k','profile','mode','budget','training_elapsed_s','algorithm_total_s','capture_total_s','recording_total_s','training_other_s','baseline_s','sanity_s','configure_s','initialization_s','holdout_s','method_total_s','measured_run_s','cleanup_s') if k in r} for r in rows])
    primary=[r for r in summaries if r['budget']==8]
    lines=['# Kết quả đối chứng giai đoạn 7','','Dữ liệu '+('SYNTHETIC chỉ để kiểm thử phần mềm.' if manifest['synthetic'] else 'packet thật, đã replay raw capture và ground truth.'),'',
           'So sánh cùng pool, holdout và 32 training probe. Primary đã khóa là accuracy tại budget 8, báo riêng hai topology và bốn ground truth. Log-loss, Brier, coverage, thời gian và các budget khác là bổ sung. CI bootstrap có tính mô tả trên ba hash seed cùng kernel. Không coi mọi packet hoặc prefix là run độc lập.','',
           '| K | Profile | Method | N | Accuracy at 8 | Logloss at 8 | Coverage at 8 |','|---|---|---|---|---|---|---|']
    lines += [f"| {r['k']} | {r['profile']} | {r['mode']} | {r['n_runs']} | {r['mean_correct']:.4f} | {r['mean_logloss']:.6f} | {r['mean_coverage']:.4f} |" for r in primary]
    lines += ['', 'Pilot kiểm tra tính vận hành và replay, không ép accuracy hoặc lợi ích EIG đạt giá trị định trước. Likelihood V3 là mô hình random-function theo effective key, có latent egress chung cho input hash trùng nhau, cập nhật từ lịch sử. Xem likelihood_check.csv và giữ trường hợp sai mô hình. Ngưỡng posterior .95 không bảo đảm accuracy .95. Dữ liệu G6 OOD cũ vẫn thuộc hồ sơ đánh giá, không được thay thế bằng các kết quả closed-set mới.', '',
              'historical_alignment.csv đối chiếu riêng G4/G5 với phần suy luận trường hash mới. Bài toán trạng thái route G6 được báo trong history_analysis.py cùng raw dataset đã đóng băng. Không gộp các bài toán thành một accuracy. Các thiết kế mới được đề xuất sau khi đã xem G1–G6, cần ghi rõ mốc phát triển đó trong báo cáo.', '',
              'MAP hòa được ghi map_tie_count và tie_fractional_accuracy để phát hiện lệ thuộc quy tắc phá hòa. correct dùng nhãn đầu tiên theo thứ tự giả thuyết khai báo, nên phải báo cùng tie count khi ngân sách thấp. Các giá trị first_all_branches và retrospective_first95 trong scores.csv là first-hit trên chuỗi đo đủ 32 packet. Khi chưa đạt, ô để trống. Không tính trung bình chỉ trên các run đạt để tuyên bố tiết kiệm. Có thể báo tỷ lệ đạt theo budget và số probe đã phát thực tế của fixed-budget.']
    (out/'KET_QUA.md').write_text('\n'.join(lines)+'\n')
    print('ANALYSIS PASS',out)

def plot(out,summary,synthetic):
    os.environ.setdefault('MPLCONFIGDIR',str(out/'.mplconfig'))
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colors={'sequential':'#996f16','random':'#777777','eig':'#245eb3'}
    for metric,label in [('correct','Observed state accuracy'),('logloss','Holdout egress log-loss (nats)'),('coverage','Training branch coverage'),('selection_total_s','Cumulative selection time (s)')]:
        fig,axes=plt.subplots(2,4,figsize=(15,7),constrained_layout=True)
        for row,k in zip(axes,(2,4)):
            for ax,profile in zip(row,M.PROFILES):
                for mode in M.METHODS:
                    rr=sorted([r for r in summary if r['k']==k and r['profile']==profile and r['mode']==mode],key=lambda r:r['budget'])
                    ax.plot([r['budget'] for r in rr],[r['mean_'+metric] for r in rr],'o-',label=mode,color=colors[mode],markersize=3)
                ax.set(title=f'{k}-way / {profile}',xlabel='Training probes',ylabel=label);ax.set_xticks(M.BUDGETS);ax.grid(alpha=.2)
                if metric in ('correct','coverage'):ax.set_ylim(-.03,1.03)
        axes[0,-1].legend(fontsize=8)
        fig.suptitle(('SYNTHETIC SOFTWARE CHECK — ' if synthetic else '')+'CTN G7 V3 history-aware paired evaluation')
        fig.savefig(out/(metric+'.png'),dpi=170);plt.close(fig)

def check():
    B.C.check_tools();print('Source route',B.C.check_lab());route=B.route_get()
    if B.hops(route)!=B.expected_hops(4):raise ValueError('Expected canonical four-way route after setup')
    for name in ('fib_multipath_hash_policy','fib_multipath_hash_fields','fib_multipath_hash_seed'):print(name,B.sys_get(name))
    B.C.docker('s','ping','-n','-c','3','-W','2',B.C.DST_IP)
    print('CHECK PASS. Pilot must verify real packets and custom field masks.')

def main():
    ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True)
    sub.add_parser('verify');sub.add_parser('check')
    q=sub.add_parser('run');q.add_argument('campaign',choices=['pilot','full',*PAIRED_STAGES]);q.add_argument('--output',required=True);q.add_argument('--simulate',action='store_true');q.add_argument('--limit',type=int)
    for name in ('audit','analyze'):
        q=sub.add_parser(name);q.add_argument('--input',required=True);q.add_argument('--output',required=True)
        if name=='analyze':
            q.add_argument('--history');q.add_argument('--history-audit')
    q=sub.add_parser('archive');q.add_argument('--input',required=True);q.add_argument('--output',required=True)
    a=ap.parse_args()
    if a.cmd=='verify':
        expected=load(ROOT/'MANIFEST.json')
        if expected!=hashes():raise ValueError('Package differs from manifest')
        print('PACKAGE PASS');return
    if a.cmd=='check':check();return
    if a.cmd=='run':
        out=Path(a.output).expanduser().resolve()
        if out==ROOT or ROOT in out.parents:raise ValueError('Output must be outside package')
        if a.simulate and 'SYNTHETIC' not in str(out):raise ValueError('Synthetic output must contain SYNTHETIC')
        if not a.simulate and os.geteuid()!=0:raise ValueError('Real run requires sudo')
        with lock():
            package_code=G.verify_package(ROOT,hashes)
            environment=G.current_environment(a.simulate)
            if a.campaign in ('full', 'likelihood-dev', 'likelihood-confirm'):
                pilot_name = 'pilot' if a.campaign == 'full' else 'likelihood-pilot'
                pm,pr,pi=campaign_scores(out.parent / pilot_name)
                if pi or pm['name']!=pilot_name or pm['synthetic']!=a.simulate or len({r['run'] for r in pr})!=len(configs(pilot_name)):
                    raise ValueError('Complete same-package pilot required before full')
                G.require_environment(pm['environment'],environment)
            plan=dict(name=a.campaign,code=package_code,configs=configs(a.campaign),synthetic=a.simulate,environment=environment)
            out.mkdir(parents=True,exist_ok=True)
            if (out/'campaign.json').exists():
                if load(out/'campaign.json')!=plan:raise ValueError('Campaign identity/environment changed')
            else:
                if any(out.iterdir()):raise ValueError('Output nonempty without manifest')
                dump(out/'campaign.json',plan)
            if not a.simulate:B.C.install_interrupt_handling()
            print('PLAN',len(plan['configs']),'configuration runs;',len(plan['configs'])*195,'probes; synthetic=',a.simulate,flush=True)
            for i,cfg in enumerate(plan['configs']):
                if a.limit is not None and i>=a.limit:break
                if hashes()!=package_code:raise ValueError('Code changed during campaign')
                G.require_environment(environment,G.current_environment(a.simulate))
                d=out/ident(cfg)
                if d.exists():
                    md=load(d/'metadata.json')
                    if md['config']!=cfg or md['code']!=package_code or md['synthetic']!=a.simulate:raise ValueError('Existing run provenance mismatch')
                    G.require_environment(environment,G.signature(load(d/'environment.json'),a.simulate))
                    audit_run(d);print('SKIP VERIFIED',i+1,flush=True);continue
                print('RUN',i+1,cfg,flush=True)
                run(d,cfg,a.simulate,expected_environment=environment,expected_code=package_code)
                if hashes()!=package_code:raise ValueError('Code changed during run; keep data for inspection')

        return
    source=Path(a.input).expanduser().resolve();out=Path(a.output).expanduser().resolve()
    if a.cmd=='audit':
        if out.exists() or out==source or source in out.parents:raise ValueError('Audit output must be new and outside input')
        out.mkdir(parents=True);manifest,rows,issues=campaign_scores(source)
        result=dict(planned=len(manifest['configs']),valid=len({r['run'] for r in rows}),issues=issues,synthetic=manifest['synthetic'])
        dump(out/'audit_summary.json',result);write_csv(out/'issues.csv',issues)
        if issues:raise ValueError('AUDIT FAIL; inspect issues.csv')
        print('AUDIT PASS',result);return
    if a.cmd=='analyze':analyze(source,out,Path(a.history) if a.history else None,Path(a.history_audit) if a.history_audit else None);return
    if a.cmd=='archive':
        if out.exists() or out==source or source in out.parents:raise ValueError('Choose new archive outside input')
        def filter_member(info):
            if '__pycache__' in Path(info.name).parts or '.mplconfig' in Path(info.name).parts:return None
            return info
        with tarfile.open(out,'w:gz') as t:t.add(source,arcname=source.name,filter=filter_member)
        print('ARCHIVE PASS',out)

if __name__=='__main__':
    try:main()
    except (Exception,KeyboardInterrupt) as error:print('STOP',repr(error),file=sys.stderr);sys.exit(1)
