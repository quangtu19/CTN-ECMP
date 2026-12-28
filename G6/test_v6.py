#!/usr/bin/env python3
import contextlib,io,json,math,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import model_v6 as M
import backend_v6 as B
import experiment_v6 as E
from audit_v6 import audit_run
from ctn_v6 import configs,ident,all_scores,calibrate,assess
class TestV6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.cfg=configs('pilot')[0];cls.runpath=cls.root/'base'
        with contextlib.redirect_stdout(io.StringIO()):E.run(cls.runpath,cls.cfg,True)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def test_probabilities(self):
        for s in M.STATES:
            for i in M.IFACES:
                for eps in [.005,.02,.1]:self.assertAlmostEqual(sum(M.likelihood(i,s,eps).values()),1)
        self.assertAlmostEqual(M.likelihood('eth3','remove_eth3',.02)['eth2'],.98/3+.005)
    def test_fixed_schedule_independent_of_data(self):
        self.assertEqual(M.fixed_schedule(.02,'uniform',12),M.fixed_schedule(.02,'uniform',12))
        self.assertEqual(len(M.fixed_schedule(.02,'uniform',12)),12)
    def test_end_to_end(self):
        rows=audit_run(self.runpath);self.assertEqual(len(rows),16)
        self.assertEqual(E.load(self.runpath/'metadata.json')['physical_probe_count'],296)
    def clone(self,name):
        d=self.root/name;shutil.copytree(self.runpath,d);return d
    def test_real_log_parser(self):
        d=self.clone('raw');meta=E.load(d/'metadata.json');meta['synthetic']=False;E.dump(d/'metadata.json',meta);(d/'FINISHED').write_text('REAL\n')
        packets=[json.loads(x) for x in (d/'packets.jsonl').read_text().splitlines()]
        for filename,direction,key in [('tcpdump_r1.log','Out','egress'),('tcpdump_d.log','In','ingress')]:
            text=''.join(f"12:00:00.000001 {r[key]} {direction}  IP 10.0.1.2.{r['sport']} > 10.0.99.2.{r['dport']}: UDP, length 7\n" for r in packets)
            text+=f'# {len(packets)} packets captured\n# 0 packets dropped by kernel\n';(d/filename).write_text(text)
        self.assertEqual(len(audit_run(d)),16)
        with (d/'tcpdump_d.log').open('a') as f:f.write('# 1 packets dropped by kernel\n')
        with self.assertRaises(ValueError):audit_run(d)
    def test_tampered_posterior_rejected(self):
        d=self.clone('posterior');r=E.load(d/'training_eig.json');r[0]['posterior']['equal4']=.777;E.dump(d/'training_eig.json',r)
        with self.assertRaises(ValueError):audit_run(d)
    def test_tampered_tuple_rejected(self):
        d=self.clone('tuple');r=E.load(d/'holdout_random.json');r[0]['sport']+=1;E.dump(d/'holdout_random.json',r)
        with self.assertRaises(ValueError):audit_run(d)
    def test_route_tamper_rejected(self):
        d=self.clone('route');r=E.load(d/'route_events.json');r[1]['route'][0]['nexthops'][0]['weight']=9;E.dump(d/'route_events.json',r)
        with self.assertRaises(ValueError):audit_run(d)
    def test_mapping(self):
        d=self.root/'map';cfg=configs('mapping')[0]
        with contextlib.redirect_stdout(io.StringIO()):E.run(d,cfg,True)
        rows=audit_run(d);self.assertEqual(rows[0]['n_flow'],256);self.assertEqual(rows[0]['physical_probes'],1024)
    def test_unknown_and_mask(self):
        for target in ['ood_weight','ood_remove2','ood_reseed','ood_reverse']:
            d=self.root/target;c=self.cfg|{'target':target,'mask_rate':.25}
            with contextlib.redirect_stdout(io.StringIO()):E.run(d,c,True)
            rows=audit_run(d);self.assertTrue(all(x['correct'] is None for x in rows));self.assertTrue(any(x['observed']<x['budget'] for x in rows))
    def test_failure_keeps_data_and_closes(self):
        d=self.root/'failed';closed=[]
        class Bad(B.Simulated):
            def probe(self,f):raise RuntimeError('injected failure')
            def close(self):closed.append(True)
        with patch.object(B,'Simulated',Bad):
            with self.assertRaises(RuntimeError):E.run(d,self.cfg,True)
        self.assertTrue(closed);self.assertFalse((d/'FINISHED').exists());self.assertEqual(E.load(d/'metadata.json')['status'],'FAILED')
    def test_rotation_balanced(self):
        orders=[E.method_order(self.cfg|{'flow_seed':i}) for i in range(4)]
        for col in zip(*orders):self.assertEqual(set(col),set(M.METHODS))
    def test_calibration_and_independent_assessment(self):
        root=self.root/'calibration';root.mkdir();cs=[self.cfg|{'flow_seed':9000+i} for i in range(20)]
        E.dump(root/'campaign.json',{'configs':cs,'synthetic':True,'code':E.code_hashes()})
        with contextlib.redirect_stdout(io.StringIO()):
            for c in cs:E.run(root/ident(c),c,True)
            threshold=self.root/'threshold.json';calibrate(root,threshold)
            test=self.root/'assessment';test.mkdir();cc=self.cfg|{'flow_seed':9900,'target':'ood_weight'}
            E.dump(test/'campaign.json',{'configs':[cc],'synthetic':True,'code':E.code_hashes()});E.run(test/ident(cc),cc,True)
            assess(test,threshold,self.root/'decisions')
        self.assertTrue((self.root/'decisions/decision_summary.csv').is_file())
        # Exact train/test flow-seed overlap must be rejected before inference.
        threshold_data=E.load(threshold);threshold_data['calibration_flow_seeds'].append(9900);E.dump(threshold,threshold_data)
        with self.assertRaises(ValueError):assess(test,threshold,self.root/'bad_decisions')
    def test_campaign_disjoint(self):
        cal={c['flow_seed'] for c in configs('calibration')}
        for name in ['main','ood','negative_control']:
            self.assertFalse(cal & {c['flow_seed'] for c in configs(name)})
if __name__=='__main__':unittest.main(verbosity=2)
