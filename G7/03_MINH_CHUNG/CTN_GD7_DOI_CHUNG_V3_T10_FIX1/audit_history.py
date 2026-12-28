from pathlib import Path
import collections,csv,json,struct,sys,re,math
ROOT=Path(sys.argv[1]).resolve()
P=ROOT/'packages';result={}
def rows(p):
 with p.open() as f:return list(csv.DictReader(f))
def pcaps(path):
 with path.open('rb') as f:
  h=f.read(24);endian={'d4c3b2a1':'<','a1b2c3d4':'>','4d3cb2a1':'<','a1b23c4d':'>'}[h[:4].hex()];link=struct.unpack(endian+'I',h[20:24])[0]
  while header:=f.read(16):
   cap=struct.unpack(endian+'IIII',header)[2];b=f.read(cap);assert len(b)==cap
   if link==1:
    typ=struct.unpack('!H',b[12:14])[0];off=14
    if typ==0x8100:typ=struct.unpack('!H',b[16:18])[0];off=18
    if typ!=0x800:continue
   elif link==113:
    if struct.unpack('!H',b[14:16])[0]!=0x800:continue
    off=16
   elif link==276:
    if struct.unpack('!H',b[:2])[0]!=0x800:continue
    off=20
   elif link in (101,228):off=0
   else:raise ValueError(link)
   ip=b[off:]
   if len(ip)<20 or ip[0]>>4!=4 or ip[9]!=17:continue
   u=ip[(ip[0]&15)*4:struct.unpack('!H',ip[2:4])[0]]
   if len(u)<8:continue
   sp,dp,n,_=struct.unpack('!HHHH',u[:8])
   yield '.'.join(map(str,ip[12:16])),'.'.join(map(str,ip[16:20])),sp,dp,u[8:n],struct.unpack('!H',ip[4:6])[0]
def drops(folder,pattern):
 files=list(folder.glob(pattern));assert files
 for p in files:assert re.findall(r'(\d+) packets dropped by kernel',p.read_text())==['0'],p
for name in ['l3','l4']:
 d=P/'ctn-ecmp-stage1/captures';expected=collections.Counter((int(x['sport']),int(x['dport']),x['payload'].encode()) for x in rows(d/(name+'-probes.csv')));observed=collections.Counter()
 for b in ['r2','r3']:
  for src,dst,sp,dp,body,_ in pcaps(d/(name+'-'+b+'.pcap')):
   if src=='10.0.1.2' and dst=='10.0.99.2':observed[(sp,dp,body)]+=1
 assert expected==observed;drops(d,name+'-r*.log');result['g1_'+name]=sum(observed.values())
for mode in ['l3','l4']:
 for field in ['sport','dport']:
  d=P/'ctn-ecmp-stage1/captures/2b';name=mode+'-'+field;expected=collections.Counter((int(x['sport']),int(x['dport']),x['payload'].encode()) for x in rows(d/(name+'-probes.csv')));observed=collections.Counter()
  for b in ['r2','r3']:
   for src,dst,sp,dp,body,_ in pcaps(d/(name+'-'+b+'.pcap')):
    if src=='10.0.1.2' and dst=='10.0.99.2':observed[(sp,dp,body)]+=1
  assert expected==observed;drops(d,name+'-r*.log');result['g2_'+name]=sum(observed.values())
for policy in [0,1]:
 d=P/'CTN_G3_rebuilt/runs'/('policy'+str(policy));plan=json.loads((d/'plan.json').read_text());got=collections.defaultdict(collections.Counter)
 for iface in plan['egress']:
  for src,dst,sp,dp,body,ipid in pcaps(d/('egress_'+iface+'.pcap')):
   if src==plan['src_ip'] and dst==plan['dst_ip'] and ipid==plan['ip_id']:
    assert body==plan['payload_ascii'].encode();got[(sp,dp)][iface]+=1
 rr=rows(d/'flows.csv');assert len(rr)==len(got)==65
 for x in rr:
  c=got[(int(x['sport']),int(x['dport']))];assert sum(c.values())==5 and len(c)==1
  assert dict(c)==json.loads(x['counts_per_egress']) and next(iter(c))==x['path']
 assert (d/'router_routes_before.txt').read_text()==(d/'router_routes_after.txt').read_text();drops(d,'tcpdump*.log');result['g3_policy'+str(policy)]=325
sys.path.insert(0,str(P/'CTN_Giai_doan_4'));import phase4 as G4
for policy in [0,1]:
 count=0
 for d in (P/'CTN_Giai_doan_4'/('results_policy'+str(policy))).glob('seed_*/*'):
  rr=rows(d/'observations.csv');md=json.loads((d/'metadata.json').read_text());s=json.loads((d/'summary.json').read_text());raw=[]
  for line in (d/'tcpdump_raw.log').read_text().splitlines():
   a=G4.IF_PATTERN.search(line);b=G4.IP_PATTERN.search(line)
   if a and b and a['iface'] in md['egress_ifaces']:raw.append((a['iface'],int(b['sport']),int(b['dport'])))
  expected=[(x,40000,33434) for x in s['baseline_repetitions']]+[(x['egress'],int(x['src_port']),int(x['dst_port'])) for x in rr]
  assert raw==expected and len(rr)==s['n_probes']==s['n_observed']==24
  post=dict.fromkeys(G4.HYPOTHESES,.25)
  for x in rr:
   post=G4.update_posterior(post,x['variation'],x['egress']!=s['baseline_egress']);assert all(abs(post[h]-float(x[h]))<5.1e-7 for h in post)
  assert all(abs(post[h]-s['posterior'][h])<1e-10 for h in post)
  drops(d,'tcpdump*.log');count+=1
 result['g4_policy'+str(policy)+'_audited_runs']=count
sys.path.insert(0,str(P/'CTN_Giai_doan_5_4ECMP'));import ctn_gd5_probe_4ecmp as G5
for profile,policy,mask in [('l3','0',None),('l4','1',None),('sport','3','23'),('dport','3','39'),('both','3','55')]:
 count=0
 for d in (P/'CTN_Giai_doan_5_4ECMP'/('results_gd5_'+profile+'_4ecmp')).glob('seed_*/*'):
  md=json.loads((d/'metadata.json').read_text());bs=json.loads((d/'baseline.json').read_text());tr=rows(d/'observations.csv');ho=rows(d/'holdout.csv')
  assert md['hash_policy']==policy and (mask is None or md['hash_fields']==mask)
  assert len(tr)==36 and len(ho)==36 and all(x['status']=='OK' for x in bs+tr+ho)
  base=bs[0]['router_egress'];post=dict.fromkeys(G5.HYP,.25)
  for x in tr:
   post=G5.bayes_update(post,x['group'],x['egress'],base);assert all(abs(post[h]-float(x[h]))<1e-10 for h in post)
  for x in ho:
   pred=sum(post[h]*(G5.P_SWITCH_RELEVANT if G5.relevant(h,x['group']) else G5.P_SWITCH_IRRELEVANT) for h in post)
   loss=-math.log(pred if int(x['changed']) else 1-pred);assert abs(loss-float(x['log_loss_nats']))<1e-10
  seq=[(40000,33434,x['router_egress']) for x in bs]+[(int(x['sport']),int(x['dport']),x['egress']) for x in tr+ho]
  for fn,direction in [('tcpdump_router.log','Out'),('tcpdump_destination.log','In')]:
   raw=[]
   for line in (d/fn).read_text().splitlines():
    a=G5.PAT_IF.search(line);b=G5.PAT_IP.search(line)
    if a and b:raw.append((int(b['sport']),int(b['dport']),a['iface']))
   expected=[(sp,dp,i if direction=='Out' else G5.D_INGRESSES[i]) for sp,dp,i in seq];assert raw==expected,(d,fn)
  drops(d,'tcpdump*.log');count+=1
 result['g5_'+profile+'_audited_runs']=count
Path(sys.argv[2]).write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
