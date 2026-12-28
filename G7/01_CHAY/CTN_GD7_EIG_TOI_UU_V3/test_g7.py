"""Offline regression checks. Synthetic outputs must never be thesis results."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import model as M
import backend as B
import experiment as E
from audit import audit_run
from g7 import configs

class G7Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='CTN_G7_SYNTHETIC_')
        self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def simulated(self,name,cfg):
        d=self.root/name
        with contextlib.redirect_stdout(io.StringIO()):E.run(d,cfg,True)
        return d
    def test_probability_and_information_identity(self):
        for k in (2,4):
            interfaces=B.interfaces(k);post=M.prior();evidence=M.observation_history('eth2')
            for flow in M.pools(12001)[0][:8]:
                for h in M.HYPOTHESES:
                    self.assertAlmostEqual(sum(M.conditional(h,flow,evidence,interfaces).values()),1.)
                predictive=M.predictive(post,flow,evidence,interfaces)
                expected=sum(p*M.entropy(M.update_observation(post,flow,y,evidence,interfaces).values()) for y,p in predictive.items())
                self.assertAlmostEqual(M.flow_gain(post,flow,evidence,interfaces),M.entropy(post.values())-expected)
    def test_common_pools_and_sequential(self):
        train,hold=M.pools(12001)
        self.assertEqual((len(train),len(hold)),(96,24))
        self.assertEqual(len({(f['sport'],f['dport']) for f in train+hold}),120)
        chosen=M.choose('sequential',train,M.prior(),'eth2',B.interfaces(4),M.method_rng(12001,'sequential'))
        self.assertEqual(chosen,min([f for f in train if f['group']=='sport'],key=lambda f:(f['sport'],f['dport'])))
        remaining=train[:];selected=[]
        for _ in range(32):
            flow=M.choose('sequential',remaining,M.prior(),'eth2',B.interfaces(4),M.method_rng(12001,'sequential'))
            selected.append(flow['group']);remaining.remove(flow)
        self.assertEqual(selected,[M.GROUPS[i%3] for i in range(32)])
    def test_all_topologies_profiles_end_to_end(self):
        for cfg in configs('pilot')[::2]:
            d=self.simulated(f"k{cfg['k']}_{cfg['profile']}",cfg)
            scores=audit_run(d)
            self.assertEqual(len(scores),15)
            self.assertTrue(all(r['physical_probes']==195 and r['synthetic'] for r in scores))
    def test_candidate_posterior_groundtruth_tampering(self):
        source=self.simulated('base',configs('pilot')[0])
        for name,file,change in [
            ('posterior','training_eig.json',lambda x:x[0]['posterior'].__setitem__('H_L3',.123)),
            ('tuple','holdout_random.json',lambda x:x[0].__setitem__('sport',1)),
            ('route','route_events.json',lambda x:x[0]['route'][0]['nexthops'][0].__setitem__('weight',4))]:
            d=self.root/name;shutil.copytree(source,d);value=E.load(d/file);change(value);E.dump(d/file,value)
            with self.assertRaises(ValueError):audit_run(d)
    def test_real_format_parser_and_drop_detection(self):
        d=self.simulated('raw',configs('pilot')[0]);md=E.load(d/'metadata.json');md['synthetic']=False;E.dump(d/'metadata.json',md)
        (d/'FINISHED').write_text('REAL\n')
        # This is still a fixture, not real traffic: convert T02 send evidence too.
        md['probe_counts']['send_confirmed']=195;md['probe_counts']['simulated']=0
        md['physical_probes_basis']='SENDTO_ACK';E.dump(d/'metadata.json',md)
        events=[json.loads(line) for line in (d/'attempts.jsonl').read_text().splitlines()]
        for event in events:
            if event['event']=='END':
                event['send_state']='CONFIRMED'
                event['sender']=dict(returncode=0,stdout=B.C.SEND_ACK+'\n',stderr='')
        (d/'attempts.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))
        snapshot=[{'dst':B.C.DST_IP,'nexthops':B.expected_hops(4)}]
        sysctls={'fib_multipath_hash_policy':'0','fib_multipath_hash_fields':'7','fib_multipath_hash_seed':'12345'}
        E.dump(d/'environment.json',dict(route=snapshot,sysctls=sysctls,kernel='fixture',nodes={'r1':[dict(Id='fixture',Image='fixture')]}))
        import restoration as R
        steps=['capture.close','route.restore']+['sysctl.restore.'+n for n in R.SYSCTLS]+['route.readback']+['sysctl.readback.'+n for n in R.SYSCTLS]+['route.compare']
        E.dump(d/'restoration.json',dict(restored=True,configuration_restored=True,route=snapshot,sysctls=sysctls,errors=[],deferred_signals=[],steps=[dict(step=n,ok=True) for n in steps]))
        E.dump(d/'recovery_snapshot.json',dict(format='CTN-G7-T03-RECOVERY',prefix=B.C.PREFIX,r1_id='fixture',r1_image='fixture',kernel='fixture',route=snapshot,sysctls=sysctls))
        packets=[json.loads(x) for x in (d/'packets.jsonl').read_text().splitlines()]
        for filename,direction,key in [('tcpdump_r1.log','Out','egress'),('tcpdump_d.log','In','ingress')]:
            content=''.join(f"{r[key]} {direction} IP 10.0.1.2.{r['sport']} > 10.0.99.2.{r['dport']}: UDP, length 7\n" for r in packets)
            content+='# 195 packets captured\n# 0 packets dropped by kernel\n';(d/filename).write_text(content)
        self.assertEqual(len(audit_run(d)),15)
        with (d/'tcpdump_d.log').open('a') as handle:handle.write('# 1 packets dropped by kernel\n')
        with self.assertRaises(ValueError):audit_run(d)
    def test_failure_cleanup_and_no_success_marker(self):
        closed=[]
        class Failing(B.Simulated):
            def probe(self,flow):raise RuntimeError('injected')
            def close(self):closed.append(True);return super().close()
        d=self.root/'failure'
        with patch.object(B,'Simulated',Failing):
            with self.assertRaises(RuntimeError):E.run(d,configs('pilot')[0],True)
        self.assertTrue(closed);self.assertFalse((d/'FINISHED').exists());self.assertEqual(E.load(d/'metadata.json')['status'],'FAILED')
    def test_hypotheses_identifiable_under_declared_model(self):
        import itertools
        for k in (2,4):
            for first,second in itertools.combinations(M.HYPOTHESES,2):
                distances=[]
                for group in M.GROUPS:
                    a=M.likelihood(first,group,'eth2',B.interfaces(k))
                    b=M.likelihood(second,group,'eth2',B.interfaces(k))
                    distances.append(sum(abs(a[i]-b[i]) for i in B.interfaces(k))/2)
                self.assertGreater(max(distances),0)
    def test_map_ties_are_reported(self):
        hold=[dict(group='sport',sport=41001,dport=33434,egress='eth2')]
        score=M.scores(M.prior(),hold,'eth2',B.interfaces(2),'H_BOTH')
        self.assertEqual(score['map_tie_count'],4)
        self.assertEqual(score['tie_fractional_accuracy'],.25)
    def test_all_methods_use_same_holdout_and_new_training_flows(self):
        d=self.simulated('fairness',configs('pilot')[6])
        held=[]
        for mode in M.METHODS:
            tr=E.load(d/f'training_{mode}.json');ho=E.load(d/f'holdout_{mode}.json')
            self.assertEqual(len({r['flow_id'] for r in tr}),32)
            self.assertFalse({r['flow_id'] for r in tr}&{r['flow_id'] for r in ho})
            held.append([(r['flow_id'],r['sport'],r['dport'],r['egress']) for r in ho])
        self.assertEqual(held[0],held[1]);self.assertEqual(held[0],held[2])
    def test_misspecified_data_does_not_get_forced_correct(self):
        class Collapsed(B.Simulated):
            def probe(self,flow):
                return dict(egress='eth2',ingress=B.C.D_INGRESSES['eth2'],status='OK')
        d=self.root/'misspecified';cfg=configs('pilot')[6]
        self.assertEqual(cfg['profile'],'both')
        with patch.object(B,'Simulated',Collapsed),contextlib.redirect_stdout(io.StringIO()):
            E.run(d,cfg,True)
        scores=audit_run(d)
        self.assertTrue(any(r['correct']==0 and r['budget']==32 for r in scores))
        self.assertTrue((d/'FINISHED').exists())
    def test_effective_key_reuse_matches_latent_enumeration(self):
        import itertools,math
        interfaces=B.interfaces(2);base=M.baseline_flow()
        first=dict(sport=41001,dport=33434,group='sport',flow_id=1)
        repeated=dict(sport=41001,dport=45000,group='both',flow_id=2)
        evidence=[(base,'eth2'),(first,'eth3')]
        # Independently enumerate every assignment of latent branches to keys.
        def sequence_mass(h,observations):
            keys=list(dict.fromkeys(M.effective_key(h,f) for f,y in observations))
            total=0.
            for assignment in itertools.product(interfaces,repeat=len(keys)):
                mapping=dict(zip(keys,assignment));probability=(1/len(interfaces))**len(keys)
                for flow,outcome in observations:
                    probability*=((1-M.EPSILON)*int(mapping[M.effective_key(h,flow)]==outcome)+M.EPSILON/len(interfaces))
                total+=probability
            return total
        for h in M.HYPOTHESES:
            conditional=M.conditional(h,repeated,evidence,interfaces)
            for y in interfaces:
                exact=sequence_mass(h,evidence+[(repeated,y)])/sequence_mass(h,evidence)
                self.assertAlmostEqual(conditional[y],exact,places=10)
        self.assertGreater(M.conditional('H_SPORT',repeated,evidence,interfaces)['eth3'],.97)
        self.assertAlmostEqual(M.conditional('H_BOTH',repeated,evidence,interfaces)['eth3'],.5)
    def test_heldout_scoring_does_not_update_history(self):
        evidence=M.observation_history('eth2');before=evidence.copy()
        hold=[dict(sport=41001,dport=33434,group='sport',egress='eth3')]
        M.scores(M.prior(),hold,'eth2',B.interfaces(2),'H_SPORT',evidence)
        self.assertEqual(evidence,before)
    def test_censoring_keeps_non_achievers(self):
        from analysis_extra import first_hit_summary
        r=first_hit_summary([2,None,8],8)
        self.assertEqual(r['n_not_reached'],1)
        self.assertAlmostEqual(r['restricted_mean_probes'],6.)
        self.assertEqual(first_hit_summary([None,None],8)['restricted_mean_probes'],8)
        self.assertIsNone(first_hit_summary([None,None],8)['reached_only_mean'])
    def test_baseline_cross_method_drift_is_rejected(self):
        d=self.simulated('baseline_drift',configs('pilot')[0])
        mode=E.load(d/'metadata.json')['method_order'][1]
        rows=E.load(d/f'baseline_{mode}.json')
        for r in rows:r['egress']='eth3' if r['egress']=='eth2' else 'eth2'
        E.dump(d/f'baseline_{mode}.json',rows)
        with self.assertRaises(ValueError):audit_run(d)
    def test_second_capture_initialization_failure_closes_first(self):
        closed=[];calls=[]
        class FakeCapture:
            def __init__(self,*args):
                calls.append(True)
                if len(calls)==2:raise RuntimeError('second capture failed')
            def close(self):closed.append(True)
        with patch.object(B.C,'pid_of',return_value=1),patch.object(B.C,'Capture',FakeCapture):
            with self.assertRaises(RuntimeError):B.C.Prober(self.root)
        self.assertEqual(closed,[True])
    def test_sequential_posterior_matches_joint_enumeration(self):
        import itertools
        interfaces=B.interfaces(2)
        observations=[(M.baseline_flow(),'eth2'),
                      (dict(sport=41001,dport=33434,group='sport'),'eth3'),
                      (dict(sport=41001,dport=45001,group='both'),'eth3'),
                      (dict(sport=40000,dport=45001,group='dport'),'eth2')]
        masses={}
        for h in M.HYPOTHESES:
            keys=list(dict.fromkeys(M.effective_key(h,f) for f,y in observations));mass=0.
            for assignment in itertools.product(interfaces,repeat=len(keys)):
                mapping=dict(zip(keys,assignment));q=(1/len(interfaces))**len(keys)
                for f,y in observations:q*=((1-M.EPSILON)*int(y==mapping[M.effective_key(h,f)])+M.EPSILON/len(interfaces))
                mass+=q
            masses[h]=mass
        p=M.prior();history=[]
        for f,y in observations:
            p=M.update_observation(p,f,y,history,interfaces);history.append((f,y))
        for h in M.HYPOTHESES:self.assertAlmostEqual(p[h],masses[h]/sum(masses.values()),places=10)
    def test_eig_identity_after_reused_key(self):
        interfaces=B.interfaces(4);p=M.prior();history=M.observation_history('eth2')
        first=dict(sport=41001,dport=33434,group='sport')
        p=M.update_observation(p,first,'eth3',history,interfaces);history.append((first,'eth3'))
        candidate=dict(sport=41001,dport=45001,group='both')
        predictive=M.predictive(p,candidate,history,interfaces)
        expected=sum(q*M.entropy(M.update_observation(p,candidate,y,history,interfaces).values()) for y,q in predictive.items())
        self.assertAlmostEqual(M.flow_gain(p,candidate,history,interfaces),M.entropy(p.values())-expected,places=10)
    def test_orders_and_disjoint_campaigns(self):
        self.assertEqual(len({tuple(M.method_order(s)) for s in range(6)}),6)
        self.assertFalse({c['flow_seed'] for c in configs('pilot')}&{c['flow_seed'] for c in configs('full')})
        self.assertEqual(len(configs('pilot')),16);self.assertEqual(len(configs('full')),240)

if __name__=='__main__':unittest.main(verbosity=2)
