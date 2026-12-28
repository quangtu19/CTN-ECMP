"""Identical isolated corruptions, synthetic software evidence only."""
import argparse
import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

def cases():
    result=[]
    def row(name,file,key,value,index=0):
        result.append((name,file,lambda x,k=key,v=value,i=index:x[i].__setitem__(k,v)))
    row('phase_status','training_eig.json','status','MISSING')
    row('journal_group','packets.jsonl','group','invented')
    row('journal_packet_timer','packets.jsonl','packet_elapsed_s',123.)
    row('phase_packet_timer','baseline_eig.json','packet_elapsed_s',123.)
    row('holdout_status','holdout_random.json','status','MISMATCH')
    row('sanity_negative_timer','sanity_eig.json','packet_elapsed_s',-1.)
    row('journal_boolean_seq','packets.jsonl','seq',True)
    row('phase_boolean_port','training_eig.json','sport',True)
    row('unknown_packet_field','packets.jsonl','ignored_field',42)
    for label,value in [('negative',-1.),('nan',float('nan')),('infinity',float('inf')),('boolean',True),('string','0.1')]:
        result.append(('configure_timer_'+label,'histories.json',lambda x,v=value:x['eig'].__setitem__('configure_s',v)))
    result.extend([
        ('pool_timer_negative','metadata.json',lambda x:x.__setitem__('pool_preparation_s',-1.)),
        ('baseline_timer_nan','histories.json',lambda x:x['random'].__setitem__('baseline_s',float('nan'))),
        ('initialization_timer_negative','histories.json',lambda x:x['eig'].__setitem__('initialization_s',-1.)),
        ('aggregate_negative','histories.json',lambda x:x['eig']['history']['2'].__setitem__('selection_total_s',-1.)),
        ('aggregate_nan','histories.json',lambda x:x['eig']['history']['2'].__setitem__('capture_total_s',float('nan'))),
        ('elapsed_boolean','histories.json',lambda x:x['eig']['history']['2'].__setitem__('training_elapsed_s',True)),
        ('posterior_extra_label','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_FAKE',.1)),
        ('posterior_negative','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',-.1)),
        ('posterior_over_one','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',1.1)),
        ('posterior_nan','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',float('nan'))),
        ('posterior_boolean','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',True)),
        ('posterior_not_normalized','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',x[0]['posterior']['H_L3']+1e-10)),
        ('prefix_extra_label','histories.json',lambda x:x['eig']['history']['2']['posterior'].__setitem__('H_FAKE',.1)),
        ('extra_history_budget','histories.json',lambda x:x['eig']['history'].__setitem__('3',x['eig']['history']['2'])),
        ('synthetic_string','metadata.json',lambda x:x.__setitem__('synthetic','false')),
        ('restored_string','restoration.json',lambda x:x.__setitem__('restored','false')),
        ('count_string','metadata.json',lambda x:x.__setitem__('physical_probes','195')),
        ('duplicate_json_key','metadata.json','duplicate'),
        ('overflow_json_number','metadata.json','overflow'),
        ('negative_infinity','metadata.json','minus_inf'),
    ])
    return result

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--package',required=True);ap.add_argument('--output',required=True);a=ap.parse_args()
    package=Path(a.package).resolve();sys.path.insert(0,str(package))
    import experiment as E
    from audit import audit_run
    from g7 import configs
    out=Path(a.output);out.mkdir(parents=True,exist_ok=False);results=[]
    with tempfile.TemporaryDirectory(prefix='CTN_G7_T01_SYNTHETIC_') as td:
        root=Path(td);base=root/'base'
        with contextlib.redirect_stdout(io.StringIO()):E.run(base,configs('pilot')[6],True)
        valid=audit_run(base);assert len(valid)==15
        shutil.copytree(base,out/'valid_SYNTHETIC_run')
        for name,file,change in cases():
            d=root/name;shutil.copytree(base,d);p=d/file
            if change=='duplicate':
                text=p.read_text();p.write_text(text.replace('"synthetic": true','"synthetic": false, "synthetic": true'))
            elif change in ('overflow','minus_inf'):
                data=json.loads(p.read_text());data['unvalidated_extra']=float('inf') if change=='overflow' else -float('inf')
                text=json.dumps(data);p.write_text(text.replace('Infinity','1e309') if change=='overflow' else text)
            else:
                data=[json.loads(s) for s in p.read_text().splitlines()] if file.endswith('jsonl') else json.loads(p.read_text())
                change(data)
                p.write_text(('\n'.join(json.dumps(r) for r in data)+'\n') if file.endswith('jsonl') else json.dumps(data))
            try:audit_run(d);rejected=False;error=''
            except Exception as e:rejected=True;error=type(e).__name__+': '+str(e)
            results.append(dict(case=name,file=file,rejected=rejected,error=error))
    report=dict(package=str(package),synthetic_only=True,valid_run_pass=True,valid_score_rows=len(valid),
        total_mutations=len(results),rejected=sum(r['rejected'] for r in results),accepted=sum(not r['rejected'] for r in results),cases=results)
    (out/'mutation_results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='cases'},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
