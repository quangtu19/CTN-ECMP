"""CTN G7. Lệnh mặc định chỉ đọc dữ liệu đã lưu."""
import csv,json,hashlib,sys,math,subprocess,statistics,tempfile
from pathlib import Path
from datetime import datetime
root=Path(__file__).resolve().parent
code=root/'01_CHAY'
v3=code/'CTN_GD7_EIG_TOI_UU_V3'
driver=code/'G7_CAI_TIEN_10/verify_final.py'
res=root/'02_KET_QUA'
ev=root/'03_MINH_CHUNG'
fix=ev/'CTN_GD7_DOI_CHUNG_V3_T10_FIX1'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def require(ok,name):
    if not ok:raise SystemExit('Kiểm tra lại '+str(name))
def call(script,*args):
    subprocess.run([sys.executable,'-B',str(script),*map(str,args)],check=True)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check_dev():
    data=rows(res/'TN03/scores.csv')
    ref=rows(res/'TN03/primary_at8.csv')
    require(len(ref)==8 and len(data)==7200,'bộ phát triển')
    for item in ref:
        for eps,label in [(0.02,'control'),(0.005,'candidate')]:
            block=[r for r in data if r['mode']=='eig' and r['budget']=='8' and float(r['epsilon'])==eps and r['k']==item['k'] and r['profile']==item['profile']]
            require(len(block)==30 and len({(r['flow_seed'],r['hash_seed']) for r in block})==30,'TN03 số cặp')
            for k in ('correct','coverage','logloss'):
                x=[float(r[k]) for r in block]
                actual=sum(x) if k=='correct' else statistics.mean(x)
                require(math.isclose(actual,float(item[k+'_'+label]),abs_tol=1e-12),'TN03 '+k)
    print('TN03 • 8 nhóm, 2 mức nhiễu, số lượt đúng, độ phủ và log loss khớp.')
def check():
    for path,m in [(v3,v3/'MANIFEST.json'),(fix,fix/'MANIFEST.json'),(ev/'FIX1',res/'TN01/input_sha256.json'),(ev/'CT10',res/'TN04/raw_sha256.json')]:
        files=load(m)
        for name,h in files.items():
            f=path/name
            require(f.is_file() and sha(f)==h,f)
        print('Khớp',len(files),'tệp',path.name)
    for line in (root/'SHA256SUMS.txt').read_text().splitlines():
        h,s=line.split('  ',1)
        require(sha(root/s)==h,s)
    call(v3/'g7.py','verify')
    require(load(res/'TN03/decision.json')['decision']=='KEEP_EPSILON_0.02','epsilon')
    check_dev()
    eq=load(res/'TN01/equivalence_full.json')
    require(sha(v3/'model.py')==eq['optimized_sha256'] and sha(fix/'model.py')==eq['reference_sha256'],'phiên bản thuật toán')
    print('Đã đối chiếu toàn bộ danh sách tệp phát hành.')
def show():
    print('TN01 • FIX1 | 240 điều kiện mỗi phương pháp')
    print('Gói   Phương pháp   Đúng    Chính xác    Độ phủ   Log loss   Brier')
    for r in rows(res/'tong_hop.csv'):
        print('{goi:>3}   {phuong_phap:12} {dung:>4}     {chinh_xac_pct:>6}%   {do_phu_pct:>6}%   {log_loss}  {brier}'.format(**r))
    print('TN03 •',load(res/'TN03/decision.json')['decision'])
    for r in rows(res/'TN04/paired_summary.csv'):
        if r['metric']=='measured_run_s':
            print("TN04 •",r['k'],'nhánh | %.3f s → %.3f s | %.2f lần'%tuple(float(r[k]) for k in ('reference_median_s','candidate_median_s','median')))
def replay():
    sys.path.insert(0,str(fix))
    import g7
    _,score,issues=g7.campaign_scores(ev/'FIX1')
    require(not issues,issues[:2])
    saved=rows(res/'TN01/scores_replayed.csv')
    require(len(saved)==len(score)==3600,'số dòng TN01')
    for a,b in zip(score,saved):
        require(a.keys()==b.keys(),'cột dữ liệu')
        for k,x in a.items():
            y=b[k]
            ok=math.isclose(x,float(y),abs_tol=1e-12,rel_tol=0) if type(x) in (int,float) else y==('' if x is None else str(x))
            require(ok,(a['run'],k))
    print('TN01 • 3.600 dòng và mọi trường khớp T12.',flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/'audit'
        call(driver,'audit',ev/'CT10',out)
        a=load(out/'audit.json')
        require(a['status']=='PASS' and a['blocks']==16 and a['exact_packet_posterior_and_score_equivalence'],'CT10')
        print('TN04 • 16 cặp đạt kiểm tra.')
def live(which):
    call(v3/'g7.py','verify')
    target=root.parent/('G7_OUTPUT_'+which+'_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    print('Kết quả mới tại',target,flush=True)
    call(driver,which,target)
    call(driver,'audit',target,str(target)+'_audit')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('lenh',nargs='?',default='xem',choices=['xem','kiem-tra','doi-chieu','demo','do-cap'])
    cmd=p.parse_args().lenh
    if cmd=='xem':show()
    elif cmd in ('kiem-tra','doi-chieu'):
        check()
        if cmd=='doi-chieu':replay()
    else:live('demo' if cmd=='demo' else 'run')
