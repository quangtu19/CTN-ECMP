from pathlib import Path
import csv,json,re,sys,math,collections
root=Path(sys.argv[1]).resolve()
code=root/'packages/CTN_Giai_doan_6_Adaptive_ECMP';sys.path.insert(0,str(code))
import ctn_gd6_core as C,ctn_gd6_model as M
PAT=re.compile(r'\s(eth\d+)\s+(Out|In)\s+IP 10\.0\.1\.2\.(\d+) > 10\.0\.99\.2\.(\d+):')
def rows(p):
 with p.open() as f:return list(csv.DictReader(f))
def capture(d,seq):
 for fn,direction in [('tcpdump_r1.log','Out'),('tcpdump_d.log','In')]:
  text=(d/fn).read_text();raw=[m.groups() for line in text.splitlines() if (m:=PAT.search(line))]
  expected=[(eg if direction=='Out' else C.D_INGRESSES[eg],direction,str(sp),str(dp)) for sp,dp,eg in seq]
  assert raw==expected,(d,fn)
  assert re.findall(r'# (\d+) packets dropped by kernel',text)==['0']
counts=collections.Counter();physical=0
for d in (code/'results_gd6').iterdir():
 if not d.is_dir():continue
 assert (d/'FINISHED').is_file();md=json.loads((d/'metadata.json').read_text());s=json.loads((d/'summary.json').read_text());seq=[]
 if d.name.startswith('map_'):
  rr=rows(d/'observations.csv');seq=[(int(x['sport']),int(x['dport']),x['egress']) for x in rr];capture(d,seq);counts['mapping']+=1
 else:
  base=rows(d/'baseline_catalog.csv');bm={x['flow_id']:x for x in base};seq=[(int(x['sport']),int(x['dport']),x['egress']) for x in base]
  sanity=sorted(base,key=lambda x:int(x['flow_id']))[:8]
  mode_order=[x['mode'] for x in json.loads((d/'route_events.json').read_text())]
  assert set(mode_order)=={'eig','random'}
  for mode in mode_order:
   seq += [(int(x['sport']),int(x['dport']),x['egress']) for x in sanity]
   tr=rows(d/('training_'+mode+'.csv'));ho=rows(d/('holdout_'+mode+'.csv'));post=M.uniform_prior()
   for x in tr:
    b=bm[x['flow_id']];assert x['sport']==b['sport'] and x['dport']==b['dport'] and x['baseline_egress']==b['egress']
    post=M.update(post,x['baseline_egress'],x['new_egress']);assert all(abs(post[h]-float(x[h]))<1e-10 for h in post)
   assert all(abs(post[h]-s['modes'][mode]['posterior'][h])<1e-10 for h in post)
   losses=[]
   for x in ho:
    b=bm[x['flow_id']];assert x['sport']==b['sport'] and x['dport']==b['dport']
    pred=M.predict(post,x['baseline_egress']);loss=-math.log(pred[x['new_egress']]);losses.append(loss);assert abs(loss-float(x['log_loss_nats']))<1e-10
   assert abs(sum(losses)/len(losses)-s['modes'][mode]['holdout_mean_logloss_nats'])<1e-10
   seq += [(int(x['sport']),int(x['dport']),x['new_egress']) for x in tr+ho]
  capture(d,seq);counts['detection_pairs']+=1
 physical+=len(seq)
result={'raw_audited':dict(counts),'physical_probes':physical,'issues':[]}
Path(sys.argv[2]).write_text(json.dumps(result,indent=2));print(result)
