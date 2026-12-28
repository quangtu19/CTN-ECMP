"""Tie historical aggregate values to audited run summaries and exact input hashes.

Checksums detect changes relative to this local receipt, not malicious re-signing.
The original history_analysis raw replay must complete first.
"""
import csv
import hashlib
from pathlib import Path
import audit_schema as S
from history_analysis import fingerprint

REPLAY_CODE=('history_analysis.py','audit_history.py','audit_adaptive.py','history_provenance.py','certify_history.py','audit_schema.py')

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def source_tables(root):
    out=[]
    for policy,profile in ((0,'l3'),(1,'both')):
        folder=Path(root)/'packages/CTN_Giai_doan_4'/f'results_policy{policy}'
        out.append(dict(k=2,profile=profile,stage=4,folder=folder,csv=folder/'audit_runs.csv'))
    for profile in ('l3','sport','dport','both'):
        folder=Path(root)/'packages/CTN_Giai_doan_5_4ECMP'/f'results_gd5_{profile}_4ecmp'
        out.append(dict(k=4,profile=profile,stage=5,folder=folder,csv=folder/'audit_gd5.csv'))
    return out

def reconcile_table(table):
    with table['csv'].open(newline='') as handle:rows=list(csv.DictReader(handle))
    actual={};labels=('H_L3','H_SPORT','H_DPORT','H_BOTH')
    truth='H_L3' if table['profile']=='l3' else 'H_'+table['profile'].upper()
    for summary_path in sorted(table['folder'].glob('seed_*/*/summary.json')):
        folder=summary_path.parent;md=S.load(folder/'metadata.json');summary=S.load(summary_path)
        key=(int(md['seed']),md['mode'])
        S.require(key not in actual,'Duplicate historical run summary')
        posterior=summary['posterior'];S.posterior(posterior,'historical summary posterior')
        mapped=max(labels,key=lambda h:posterior[h])
        actual[key]=dict(correct=int(mapped==truth),map_hypothesis=mapped,n_probes=summary['n_probes'],kernel=md['kernel'])
    S.require(len(rows)==len(actual)==60,'Historical table must contain all 30 seeds x 2 methods')
    seen=set()
    for row in rows:
        key=(int(row['seed']),row['mode'])
        S.require(key not in seen and key in actual,'Historical aggregate duplicate/missing run')
        seen.add(key);source=actual[key]
        S.require(int(row['correct_map'])==source['correct'],'Historical aggregate accuracy disagrees with audited summary')
        S.require(row['map_hypothesis']==source['map_hypothesis'],'Historical aggregate MAP disagrees with audited summary')
        S.require(int(row['n_probes'])==source['n_probes'] and row['kernel']==source['kernel'],'Historical aggregate metadata disagrees with summary')
        truth_field='expected_hypothesis' if table['stage']==4 else 'ground_truth'
        S.require(row[truth_field]==truth,'Historical aggregate ground truth mismatch')
    S.require(seen=={(seed,mode) for seed in range(1,31) for mode in ('eig','random')},'Unexpected seed/method set')
    return rows

def certify(root,evidence,package):
    root=Path(root).resolve();evidence=Path(evidence).resolve();package=Path(package).resolve()
    status=S.load(evidence/'status.json')
    S.require(status['state']=='ANALYSIS_COMPLETE_WITH_PROTOCOL_GAPS' and status['input_unchanged'] is True,'Historical raw replay not complete')
    S.require(Path(status['input']).resolve()==root and status['v6_runs']==831 and status['v6_probes']==254712,'Wrong historical dataset/replay scope')
    recorded=S.load(evidence/'input_sha256.json');current=fingerprint(root)
    S.require(recorded==current,'Historical source changed since raw replay')
    # Replay produced these exact outputs; reject later alteration or missing output.
    outputs=S.load(evidence/'output_sha256.json')
    for relative,digest in outputs.items():
        relative_path=Path(relative)
        S.require(not relative_path.is_absolute() and '..' not in relative_path.parts,'Unsafe replay output path')
        # Matplotlib's machine-local cache is not research evidence and archives omit it.
        if '.mplconfig' in relative_path.parts:continue
        S.require(sha(evidence/relative)==digest,'Historical replay output changed: '+relative)
    tables=[]
    for table in source_tables(root):
        rows=reconcile_table(table)
        relative=str(table['csv'].relative_to(root))
        S.require(recorded[relative]==sha(table['csv']),'Aggregate not bound to audited input')
        tables.append(dict(k=table['k'],profile=table['profile'],path=relative,sha256=recorded[relative],rows=len(rows)))
    code={name:sha(package/name) for name in REPLAY_CODE}
    return dict(format='CTN-G7-T09-HISTORY',source_root=str(root),source_files=len(recorded),
                source_manifest_sha256=sha(evidence/'input_sha256.json'),
                replay_output_manifest_sha256=sha(evidence/'output_sha256.json'),
                replay_status_sha256=sha(evidence/'status.json'),replay_code=code,tables=tables,
                v6_runs=831,v6_probes=254712,
                limitation='Local consistency/replay receipt, not a cryptographic signature against coordinated tampering. G4/G5 descriptive only; G6 separate including OOD.')

def verify(root,evidence,package):
    evidence=Path(evidence);receipt=S.load(evidence/'history_receipt.json')
    actual=certify(root,evidence,package)
    S.require(receipt==actual,'Historical receipt or source/code has changed')
    return receipt
