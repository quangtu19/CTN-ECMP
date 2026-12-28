#!/usr/bin/env python3
"""Read-only final evaluation of the audited CTN stages 1–6."""
import argparse
import collections
import csv
import hashlib
import importlib.util
import itertools
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

sys.dont_write_bytecode = True
CAMPAIGNS = ('pilot', 'main', 'extended_states', 'mapping', 'calibration',
             'ood', 'negative_control', 'sensitivity', 'missing_observation')
BUDGETS = (2, 4, 8, 12)
METHODS = ('random', 'round_robin', 'fixed_schedule', 'eig')
LABELS = {'random': 'Random', 'round_robin': 'Round-robin',
          'fixed_schedule': 'Fixed schedule', 'eig': 'EIG'}
COLORS = {'random': '#777777', 'round_robin': '#c17c12',
          'fixed_schedule': '#2d8a69', 'eig': '#245eb3'}

def read_json(p):
    return json.loads(p.read_text())

def save_json(p, value):
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')

def save_csv(p, rows):
    if not rows:
        p.write_text('')
        return
    columns = list(dict.fromkeys(k for row in rows for k in row))
    with p.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

def csv_rows(p):
    with p.open(newline='') as handle:
        return list(csv.DictReader(handle))

def fingerprint(root):
    """Hash regular research files, excluding container runtime and bytecode."""
    hashes = {}
    for current, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith('clab-') and d != '__pycache__')
        for name in sorted(files):
            p = Path(current) / name
            if p.is_symlink() or name.endswith('.pyc'):
                continue
            h = hashlib.sha256()
            with p.open('rb') as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b''):
                    h.update(block)
            hashes[str(p.relative_to(root))] = h.hexdigest()
    return hashes

def table(rows, fields, names=None):
    names = names or fields
    lines = ['| ' + ' | '.join(names) + ' |', '| ' + ' | '.join('---' for _ in fields) + ' |']
    for row in rows:
        values = []
        for field in fields:
            value = row.get(field)
            values.append(f'{value:.6f}' if isinstance(value, float) else str(value))
        lines.append('| ' + ' | '.join(values) + ' |')
    return '\n'.join(lines)

def groups(rows, fields):
    answer = collections.defaultdict(list)
    for row in rows:
        answer[tuple(row[k] for k in fields)].append(row)
    return answer

def summary_rows(rows, evaluator):
    fields = ('campaign', 'target', 'epsilon', 'prior', 'mask_rate', 'mode', 'budget')
    metrics = ('correct', 'logloss', 'brier', 'confidence', 'elapsed_s', 'observed',
               'branches_training', 'branch_fraction_training')
    result = []
    for key, rr in sorted(groups(rows, fields).items()):
        record = dict(zip(fields, key))
        record.update(n_runs=len(rr), n_hash_seeds=len({r['hash_seed'] for r in rr}))
        for metric in metrics:
            values = [(r['hash_seed'], r[metric]) for r in rr if r.get(metric) is not None]
            if not values:
                continue
            lo, hi = evaluator.boot_pair(values) if record['campaign'] in ('main', 'extended_states') else (None, None)
            vs = [v for _, v in values]
            record.update({f'mean_{metric}': statistics.mean(vs),
                           f'{metric}_ci_low': lo, f'{metric}_ci_high': hi,
                           f'sd_{metric}': statistics.stdev(vs) if len(vs) > 1 else 0.0})
        result.append(record)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, help='Root of the completed stages 1–6 run')
    parser.add_argument('--output', required=True, help='A NEW folder outside input')
    args = parser.parse_args()
    root = Path(args.input).expanduser().resolve()
    out = Path(args.output).expanduser().resolve()
    code = root / 'packages/CTN_GD6_V6_FULL'
    if not (code / 'ctn_v6.py').is_file():
        raise SystemExit('Input must contain packages/CTN_GD6_V6_FULL/ctn_v6.py')
    if out == root or root in out.parents or out.exists():
        raise SystemExit('Choose a NEW output folder outside the input data')
    if importlib.util.find_spec('matplotlib') is None:
        raise SystemExit('Install python3-matplotlib to generate the required figures')
    out.mkdir(parents=True)
    (out / 'figures').mkdir()
    script_dir = Path(__file__).resolve().parent
    status = {'state': 'INCOMPLETE', 'input': str(root), 'output': str(out),
              'scope': 'Evaluation of existing measurements; protocol gaps remain explicit.'}
    save_json(out / 'status.json', status)
    started = time.monotonic()
    try:
        before = fingerprint(root)
        save_json(out / 'input_sha256.json', before)
        helper_env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', MPLCONFIGDIR=str(out / '.mplconfig'))
        for name, output in [('audit_history.py', 'historical_raw_audit.json'),
                             ('audit_adaptive.py', 'adaptive_raw_audit.json')]:
            print('RAW AUDIT', name, flush=True)
            proc = subprocess.run([sys.executable, '-B', str(script_dir / name), str(root), str(out / output)],
                                  text=True, capture_output=True, env=helper_env)
            (out / (name + '.log')).write_text(proc.stdout + proc.stderr)
            if proc.returncode:
                raise ValueError('Raw audit failed. Inspect ' + name + '.log')
        v5audit = out / 'v5_raw_audit'
        proc = subprocess.run([sys.executable, '-B', str(code / 'v5_offline/enrich_v5.py'),
                               '--input', str(root / 'GD6_V5_RESULTS'), '--output', str(v5audit)],
                              text=True, capture_output=True, env=helper_env)
        (out / 'v5_audit.log').write_text(proc.stdout + proc.stderr)
        if proc.returncode:
            raise ValueError('V5 raw audit failed. Inspect v5_audit.log')
        # Import the frozen campaign implementation, matching the original replay.
        sys.path.insert(0, str(code))
        import ctn_v6 as V
        import model_v6 as M
        audits = []
        scores = []
        packet_costs = []
        training = []
        decisions = []
        threshold = read_json(root / 'GD6_V6_OUTPUT/thresholds.json')
        saved_comparisons = []
        for campaign in CAMPAIGNS:
            print('REPLAY', campaign, flush=True)
            campaign_root = root / 'GD6_V6_OUTPUT' / campaign
            manifest, rr, issues = V.all_scores(campaign_root)
            if issues or manifest['synthetic']:
                raise ValueError(f'Campaign {campaign} invalid or synthetic: {issues}')
            planned = len(manifest['configs'])
            if len({r['run'] for r in rr}) != planned:
                raise ValueError('Campaign has missing scores: ' + campaign)
            saved_paths = sorted((root / 'GD6_V6_OUTPUT').glob(campaign + '_analysis_*/scores.csv'))
            if not saved_paths:
                raise ValueError('Missing saved analysis for ' + campaign)
            saved = csv_rows(saved_paths[-1])
            index = {(r['run'], r.get('mode', ''), str(r.get('budget', ''))): r for r in rr}
            if len(saved) != len(rr):
                raise ValueError('Saved/replayed row count differs: ' + campaign)
            for row in saved:
                replay = index[(row['run'], row.get('mode', ''), row.get('budget', ''))]
                for metric in ('logloss', 'brier', 'correct', 'confidence', 'rate'):
                    a, b = row.get(metric, ''), replay.get(metric, '')
                    b = '' if b is None else b
                    if str(a) != str(b):
                        raise ValueError(f'Saved/replayed mismatch {campaign}/{row["run"]}/{metric}')
            saved_comparisons.append({'campaign': campaign, 'saved_scores': str(saved_paths[-1]),
                                      'rows': len(saved), 'differences': 0})
            total = 0
            for cfg in manifest['configs']:
                d = campaign_root / V.ident(cfg)
                md = read_json(d / 'metadata.json')
                count = md['physical_probe_count']
                total += count
                packet_costs.append({'campaign': campaign, 'run': d.name, 'kind': cfg['kind'],
                                     'physical_packets': count, 'baseline_shared': cfg['catalog'] if cfg['kind'] == 'fixed' else 0,
                                     'sanity_all_methods': 32 if cfg['kind'] == 'fixed' else 0,
                                     'training_all_methods': 48 if cfg['kind'] == 'fixed' else 0,
                                     'holdout_all_methods': 4 * cfg['holdout'] if cfg['kind'] == 'fixed' else 0,
                                     'hash_seed': cfg['hash_seed'], 'flow_seed': cfg['flow_seed']})
                if cfg['kind'] != 'fixed':
                    continue
                for mode in METHODS:
                    tr = read_json(d / ('training_' + mode + '.json'))
                    seen = set()
                    for row in tr:
                        seen.add(row['egress'])
                        # Physical coverage includes successfully captured packets even when masked.
                        training.append({'campaign': campaign, 'run': d.name, 'target': cfg['target'],
                                         'hash_seed': cfg['hash_seed'], 'flow_seed': cfg['flow_seed'],
                                         'epsilon': cfg['epsilon'], 'prior': cfg['prior'], 'mask_rate': cfg['mask_rate'],
                                         'mode': mode, 'step': row['step'], 'n_branches_physical': len(seen),
                                         'masked': row['masked'], 'baseline_egress': row['old'], 'egress': row['egress'],
                                         'confidence': max(row['posterior'].values()),
                                         'map_state': max(row['posterior'], key=row['posterior'].get)})
                    for r in rr:
                        if r['run'] != d.name or r.get('mode') != mode:
                            continue
                        seen_prefix = {row['egress'] for row in tr[:r['budget']]}
                        active = sum(w > 0 for w in M.WEIGHTS[cfg['target']])
                        r.update(branches_training=len(seen_prefix), branch_fraction_training=len(seen_prefix) / active,
                                 n_active_configured=active, source_run=str(d))
                if campaign in ('ood', 'negative_control'):
                    if threshold['code'] != manifest['code'] or threshold['synthetic'] != manifest['synthetic']:
                        raise ValueError('Calibration provenance mismatch')
                    if cfg['flow_seed'] in threshold['calibration_flow_seeds'] or list(V.signature(cfg)) not in threshold['signatures']:
                        raise ValueError('Calibration/test overlap or uncalibrated configuration')
            for r in rr:
                r['campaign'] = campaign
                if r['kind'] == 'fixed':
                    scores.append(r)
                    if campaign in ('ood', 'negative_control'):
                        surprise = r['mean_surprise']
                        rejected = surprise is not None and surprise > threshold['thresholds'][f'{r["mode"]}:{r["budget"]}']
                        decision = 'REJECT_MODEL' if rejected else 'ABSTAIN' if r['confidence'] < .95 else 'IDENTIFY'
                        decisions.append({**r, 'decision': decision, 'ood': r['target'] not in M.STATES,
                                          'confident_wrong': decision == 'IDENTIFY' and r['correct'] != 1})
            audits.append({'campaign': campaign, 'planned': planned, 'audited': planned,
                           'physical_probes': total, 'issues': [], 'synthetic': False})
        save_json(out / 'audit_summary.json', audits)
        save_csv(out / 'saved_vs_replayed.csv', saved_comparisons)
        save_csv(out / 'scores_replayed.csv', scores)
        save_csv(out / 'cost_by_run.csv', packet_costs)
        save_csv(out / 'training_prefixes.csv', training)
        save_csv(out / 'decisions_replayed.csv', decisions)
        print('SUMMARIZE metrics and paired uncertainty', flush=True)
        metric_summary = summary_rows(scores, V)
        save_csv(out / 'metrics_by_budget.csv', metric_summary)
        pair_rows = []
        fields = ('campaign', 'hash_seed', 'flow_seed', 'target', 'epsilon', 'prior', 'mask_rate', 'budget')
        for key, rr in groups(scores, fields).items():
            by_mode = {r['mode']: r for r in rr}
            if set(by_mode) != set(METHODS):
                raise ValueError('Unpaired methods')
            for baseline in METHODS[:-1]:
                row = dict(zip(fields, key))
                row['baseline'] = baseline
                for metric in ('logloss', 'brier', 'elapsed_s', 'correct'):
                    if by_mode[baseline][metric] is not None:
                        row['delta_' + metric] = by_mode[baseline][metric] - by_mode['eig'][metric]
                pair_rows.append(row)
        save_csv(out / 'paired_differences.csv', pair_rows)
        pair_summary = []
        fields = ('campaign', 'target', 'epsilon', 'prior', 'mask_rate', 'budget', 'baseline')
        for key, rr in sorted(groups(pair_rows, fields).items()):
            row = dict(zip(fields, key))
            row.update(n_pairs=len(rr), n_hash_seeds=len({r['hash_seed'] for r in rr}))
            for metric in ('logloss', 'brier', 'elapsed_s', 'correct'):
                values = [(r['hash_seed'], r['delta_' + metric]) for r in rr if 'delta_' + metric in r]
                if values:
                    lo, hi = V.boot_pair(values) if row['campaign'] in ('main', 'extended_states') else (None, None)
                    row.update({f'mean_delta_{metric}': statistics.mean(v for _, v in values),
                                f'{metric}_ci_low': lo, f'{metric}_ci_high': hi})
            pair_summary.append(row)
        save_csv(out / 'paired_summary.csv', pair_summary)
        seeds = []
        fields = ('campaign', 'target', 'epsilon', 'prior', 'mask_rate', 'hash_seed', 'mode', 'budget')
        for key, rr in sorted(groups(scores, fields).items()):
            row = dict(zip(fields, key)); row['n'] = len(rr)
            for metric in ('logloss', 'brier', 'correct'):
                values = [r[metric] for r in rr if r[metric] is not None]
                row['mean_' + metric] = statistics.mean(values) if values else None
            seeds.append(row)
        save_csv(out / 'metrics_by_hash_seed.csv', seeds)
        stopping = []
        fields = ('campaign', 'run', 'target', 'hash_seed', 'flow_seed', 'mode', 'epsilon', 'prior', 'mask_rate')
        for key, rr in groups(training, fields).items():
            if key[0] not in ('main', 'extended_states'):
                continue
            ordered = sorted(rr, key=lambda r: r['step'])
            first = next((r for r in ordered if r['confidence'] >= .95), None)
            row = dict(zip(fields, key))
            row.update(retrospective_first_posterior95=first['step'] if first else None,
                       correct_at_first_crossing=int(first['map_state'] == row['target']) if first else None,
                       threshold_reached=first is not None, measured_training_sent=12,
                       note='Retrospective diagnostic; run measured all 12 probes. No savings claimed from this field.')
            stopping.append(row)
        save_csv(out / 'retrospective_threshold.csv', stopping)
        decision_summary = []
        fields = ('campaign', 'target', 'mode', 'budget')
        for key, rr in sorted(groups(decisions, fields).items()):
            row = dict(zip(fields, key)); row['n'] = len(rr)
            row.update(reject_rate=statistics.mean(r['decision'] == 'REJECT_MODEL' for r in rr),
                       abstain_rate=statistics.mean(r['decision'] == 'ABSTAIN' for r in rr),
                       confident_wrong_rate=statistics.mean(r['confident_wrong'] for r in rr))
            decision_summary.append(row)
        save_csv(out / 'decision_summary.csv', decision_summary)
        # Stage 7 explicitly records missing requirements instead of relabeling baselines.
        gaps = [
            {'requirement': 'Sequential, Random, EIG', 'status': 'NEEDS_ADDITIONAL_MEASUREMENT',
             'evidence': 'V6 methods are random, round_robin, fixed_schedule, eig',
             'action': 'Add a declared deterministic flow-order Sequential policy in a new version and run all methods on the same fresh catalogs.'},
            {'requirement': 'Comparable inference on 2-way and 4-way', 'status': 'NEEDS_ADDITIONAL_DESIGN_AND_MEASUREMENT',
             'evidence': 'G4/G5 infer hash fields; G6 infers forwarding states',
             'action': 'Use one defined inferential task and identifiable hypotheses for both topologies, or obtain an explicit scope revision.'},
            {'requirement': 'Branch discovery', 'status': 'PARTIAL_EXISTING_DATA',
             'evidence': 'Training-prefix coverage can be calculated; catalog already contains every branch',
             'action': 'Label metric as training-prefix branch coverage with known baseline; add cold-start discovery only if retaining that claim.'},
            {'requirement': 'Runtime including EIG overhead', 'status': 'PARTIAL_EXISTING_DATA',
             'evidence': 'elapsed_s includes orchestration and capture; fixed_schedule preparation is outside training timer',
             'action': 'Report measured timing scope; use common instrumentation and separately measure preparation/selection for an overhead claim.'},
            {'requirement': 'Same budget and uncertainty', 'status': 'AVAILABLE_WITH_LIMITS',
             'evidence': 'Budgets 2,4,8,12; paired cluster bootstrap, three selected hash seeds',
             'action': 'Keep budget 8 primary; describe intervals as exploratory and keep seed-level tables.'},
            {'requirement': 'Failure analysis and reproducibility', 'status': 'AVAILABLE_WITH_LIMITS',
             'evidence': 'Raw journals, metadata, code checksums, OOD, negative controls, interruption logs',
             'action': 'Report OOD failures, model assumptions, same-kernel scope and the sudo interruption.'},
        ]
        save_csv(out / 'requirements_alignment.csv', gaps)
        make_plots(metric_summary, pair_summary, decision_summary, out)
        make_report(root, out, audits, metric_summary, pair_summary, decision_summary, gaps)
        after = fingerprint(root)
        if before != after:
            changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            save_json(out / 'input_changed.json', changed)
            raise ValueError('Input changed during evaluation. Inspect input_changed.json')
        status.update(state='ANALYSIS_COMPLETE_WITH_PROTOCOL_GAPS', input_unchanged=True,
                      v6_runs=sum(r['audited'] for r in audits),
                      v6_probes=sum(r['physical_probes'] for r in audits),
                      elapsed_s=time.monotonic()-started,
                      stage7_original_outline_complete=False)
        save_json(out / 'status.json', status)
        output_hashes = fingerprint(out)
        save_json(out / 'output_sha256.json', output_hashes)
        print('ANALYSIS COMPLETE. Protocol gaps remain in requirements_alignment.csv', flush=True)
        print('REPORT', out / 'KET_QUA_GIAI_DOAN_7.md', flush=True)
    except BaseException as error:
        status.update(state='FAILED', error=repr(error))
        save_json(out / 'status.json', status)
        raise

def make_plots(summary, pairs, decisions, out):
    os.environ.setdefault('MPLCONFIGDIR', str(out / '.mplconfig'))
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10})
    targets = ('weighted4', 'remove_eth3')
    for metric, ylabel in [('correct', 'Observed state accuracy'), ('logloss', 'Holdout egress log-loss (nats)'),
                           ('branch_fraction_training', 'Training-prefix branch coverage'), ('elapsed_s', 'Elapsed training-prefix time (s)')]:
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), constrained_layout=True)
        for ax, target in zip(axes, targets):
            for mode in METHODS:
                rr = sorted([r for r in summary if r['campaign'] == 'main' and r['target'] == target and r['mode'] == mode], key=lambda r: r['budget'])
                xs = [r['budget'] for r in rr]; ys = [r['mean_' + metric] for r in rr]
                ax.plot(xs, ys, 'o-', color=COLORS[mode], label=LABELS[mode])
                ax.fill_between(xs, [r[metric + '_ci_low'] for r in rr], [r[metric + '_ci_high'] for r in rr], color=COLORS[mode], alpha=.10)
            ax.set(title=target, xlabel='Sent post-change training probes', ylabel=ylabel)
            ax.set_xticks(BUDGETS); ax.grid(alpha=.2)
            if metric in ('correct', 'branch_fraction_training'):
                ax.set_ylim(-.03, 1.03)
        axes[-1].legend(loc='best', fontsize=8)
        fig.suptitle('Selected Linux hash seeds; exploratory 95% cluster-bootstrap intervals', fontsize=10)
        fig.savefig(out / 'figures' / (metric + '_by_budget.png'), dpi=180)
        plt.close(fig)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.6), constrained_layout=True)
    for ax, target in zip(axes, targets):
        rr = sorted([r for r in pairs if r['campaign'] == 'main' and r['target'] == target and r['budget'] == 8], key=lambda r: r['baseline'])
        for pos, row in enumerate(rr):
            ax.plot(row['mean_delta_logloss'], pos, 'o', color=COLORS[row['baseline']])
            ax.hlines(pos, row['logloss_ci_low'], row['logloss_ci_high'], color=COLORS[row['baseline']])
        ax.axvline(0, color='black', linewidth=.8)
        ax.set_yticks(range(len(rr)), [LABELS[r['baseline']] for r in rr])
        ax.set(title=target, xlabel='Baseline minus EIG log-loss at budget 8 (nats)')
        ax.grid(axis='x', alpha=.2)
    fig.suptitle('Exploratory paired 95% intervals; positive values favor EIG', fontsize=10)
    fig.savefig(out / 'figures/paired_primary.png', dpi=180); plt.close(fig)
    fig, ax = plt.subplots(figsize=(10, 5), constrained_layout=True)
    ood_targets = ('ood_weight', 'ood_remove2', 'ood_reseed', 'ood_reverse')
    for j, mode in enumerate(METHODS):
        rr = [next(r for r in decisions if r['campaign'] == 'ood' and r['mode'] == mode and r['target'] == t and r['budget'] == 8) for t in ood_targets]
        ax.bar([i+(j-1.5)*.18 for i in range(4)], [r['confident_wrong_rate'] for r in rr], width=.18, color=COLORS[mode], label=LABELS[mode])
    ax.set_xticks(range(4), ood_targets)
    ax.set(ylabel='Confident-wrong fraction', title='Out-of-model failures at budget 8', ylim=(0, 1.08))
    ax.legend(fontsize=8); ax.grid(axis='y', alpha=.2)
    fig.savefig(out / 'figures/ood_confident_wrong.png', dpi=180); plt.close(fig)

def make_report(root, out, audits, metrics, pairs, decisions, gaps):
    primary = [r for r in metrics if r['campaign'] == 'main' and r['budget'] == 8 and r['target'] in ('weighted4', 'remove_eth3')]
    delta = [r for r in pairs if r['campaign'] == 'main' and r['budget'] == 8 and r['target'] in ('weighted4', 'remove_eth3')]
    ood = [r for r in decisions if r['campaign'] == 'ood' and r['mode'] == 'eig' and r['budget'] in (8, 12)]
    text = f'''# Kết quả đánh giá giai đoạn 7 trên dữ liệu đã kiểm thử

Bộ dữ liệu nguồn là {root}. Báo cáo này tổng hợp lại dữ liệu G1–G6, replay audit và xác định những yêu cầu còn thiếu để đáp ứng nguyên văn giai đoạn 7 của đề cương. Phiên phân tích này không thu phép đo mạng mới.

## Tình trạng hoàn thành

Có {sum(r['audited'] for r in audits)} run V6 được replay, tổng {sum(r['physical_probes'] for r in audits):,} UDP probe. Input được kiểm tra checksum trước và sau. Trạng thái ANALYSIS_COMPLETE_WITH_PROTOCOL_GAPS xác nhận hoàn thành phần phân tích hiện có. Cột stage7_original_outline_complete trong status.json vẫn bằng false.

{table(audits, ['campaign','planned','audited','physical_probes'])}

## Bài toán và đối chứng

G4–G5 suy luận các trường port ảnh hưởng hash. G6 nhận diện trạng thái chuyển tiếp sau thời điểm thay đổi có kiểm soát, sử dụng catalog đã đo trước đó. Bốn phương pháp V6 là Random, Round-robin, Fixed schedule và EIG. Cần bổ sung Sequential theo thứ tự flow nếu giữ yêu cầu đó của đề cương. Fixed schedule là lịch lớp egress tính bằng mô hình, Round-robin luân phiên lớp, mỗi lớp vẫn chọn flow bằng RNG. Không thể đổi tên một phương pháp thành Sequential theo port để lấp khoảng thiếu.

Chưa có cùng mô hình G6 được đánh giá trên topology hai nhánh. Kết quả G4 hai nhánh và G5 bốn nhánh có giá trị theo phạm vi của từng phép đo. Sự khác nhau của likelihood, tập giả thuyết và công cụ khiến so sánh trực tiếp entropy không xác nhận khả năng mở rộng của G6.

## Kết quả chính tại ngân sách 8

{table(primary, ['target','mode','n_runs','mean_correct','mean_logloss','mean_brier','mean_elapsed_s'])}

{table(delta, ['target','baseline','mean_delta_logloss','logloss_ci_low','logloss_ci_high'])}

Delta bằng baseline trừ EIG. CI là bootstrap mô tả theo hash-seed cluster và tập flow ghép cặp. Chỉ ba hash seed được chọn trên cùng kernel, chưa điều chỉnh nhiều phép so sánh. Giữ budget 8 và hai trạng thái trọng tâm như PROTOCOL.md. Tỷ lệ đúng 30/30 là kết quả mẫu; bootstrap accuracy có thể cho khoảng [1,1] khi mọi kết quả đúng, không thể dùng khoảng suy biến đó làm bảo đảm dân số. Xem bảng từng hash seed để đánh giá tính không đồng nhất.

## Hiệu quả probe và chi phí

V6 đo đầy đủ 12 training probe cho mỗi phương pháp rồi chấm các prefix 2/4/8/12. retrospective_threshold.csv tính lần đầu posterior vượt .95 để phân tích hậu nghiệm. Chỉ số này không phải một lượt dừng sớm đã được thực hiện và không tự chứng minh tiết kiệm probe trong vận hành. Dữ liệu Adaptive lưu phép dừng sớm thực tế và dùng để báo số probe đã phát, cùng accuracy và thất bại.

Mỗi run fixed V6 có 120 baseline chung, 32 sanity, 48 training và 96 holdout, tổng 296 probe cho bốn phương pháp. Catalog được chia sẻ trong thí nghiệm ghép cặp. Báo cả training sau thay đổi và các thành phần chi phí. Thời gian elapsed_s có phát/bắt gói, tiến trình Python và ghi dữ liệu. Chuẩn bị Fixed schedule nằm ngoài bộ đếm training và cache khác nhau giữa phương pháp. Bảng thời gian hiện tại có ý nghĩa trong phạm vi công cụ đã đo, chưa định lượng riêng overhead EIG hay lợi ích thời gian tổng thể.

## Bao phủ nhánh

branches_training đếm nhánh quan sát trong prefix training sau thay đổi. branch_fraction_training chia số đó cho số next-hop hoạt động đã biết từ cấu hình. Tất cả phương pháp đã có catalog trước thay đổi. Vì vậy đây là bao phủ nhánh của chuỗi training với baseline đã biết. Catalog ban đầu đã có đủ nhánh, cần đưa chi phí đó vào phân tích. Nhánh egress là quan sát tại một router trong topology này.

## Thất bại ngoài mô hình

{table(ood, ['target','mode','budget','n','reject_rate','abstain_rate','confident_wrong_rate'])}

Giữ nguyên các trường hợp tự tin sai. Với ood_weight và ood_remove2, lớp baseline eth3 ánh xạ sang eth2 giống weighted4. EIG tiếp tục chọn lớp ấy nên các quan sát thu được vẫn phù hợp giả thuyết trong mô hình. Có thể giải thích thất bại bằng khả năng phân biệt của phép đo. Mọi cải tiến về thăm dò khám phá hoặc từ chối cần phiên bản và dữ liệu xác nhận mới, ghi nhận việc đã xem các kết quả hiện tại.

## Đối chiếu yêu cầu đề cương

{table(gaps, ['requirement','status','evidence','action'])}

## Cấu trúc chương kết quả đề xuất

1. Môi trường và nguồn dữ liệu tái lập, gồm kernel, image, seed, route và capture.
2. Kiểm chứng hệ thống G1–G3, minh họa per-flow và ảnh hưởng port.
3. Prototype G4–G5 và lý do xác định bài toán G6.
4. Mô hình likelihood, Bayes, EIG, baseline và giả định quan sát.
5. So sánh G6 tại cùng ngân sách, metric dự đoán và state accuracy.
6. Chi phí, mapping, kiểm tra likelihood, sensitivity và thiếu quan sát.
7. OOD, negative control, trường hợp không hơn đối chứng và giới hạn.
8. Các yêu cầu được đáp ứng, phần còn cần đo bổ sung, kết luận theo phạm vi.

Không gộp accuracy các bài toán khác nhau thành một tỷ lệ chung. Giữ riêng hai nhánh và bốn nhánh, các phiên bản và các đơn vị lấy mẫu. Mốc budget 16/32/64/128 trong đề cương là ví dụ; không kéo dài đường cong dữ liệu G6 vượt 12 bằng nội suy hoặc lặp packet.
'''
    (out / 'KET_QUA_GIAI_DOAN_7.md').write_text(text)

if __name__ == '__main__':
    main()
