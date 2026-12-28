import unittest,math
import model as M
class SensitivityTests(unittest.TestCase):
    def test_eig_and_bayes_consistent_across_parameters(self):
        history=M.observation_history('eth2');flow=dict(sport=41001,dport=33434)
        for eps in (.005,.02,.05,.1):
            p=M.prior(dict(zip(M.HYPOTHESES,(4.,1.,1.,1.))))
            for interfaces in (('eth2','eth3'),('eth2','eth3','eth4','eth5')):
                q=M.predictive(p,flow,history,interfaces,eps)
                expected=sum(v*M.entropy(M.update_observation(p,flow,y,history,interfaces,eps).values()) for y,v in q.items())
                self.assertAlmostEqual(M.flow_gain(p,flow,history,interfaces,eps),M.entropy(p.values())-expected)
                self.assertAlmostEqual(sum(q.values()),1)
    def test_bad_parameters_rejected(self):
        for eps in (0,1,-.1,float('nan'),True):
            with self.assertRaises(ValueError):M.conditional('H_L3',M.baseline_flow(),[],('eth2','eth3'),eps)
        with self.assertRaises(ValueError):M.prior(dict.fromkeys(M.HYPOTHESES,0))
    def test_default_matches_explicit_parameters(self):
        flow=dict(sport=41001,dport=33434);h=M.observation_history('eth2');p=M.prior();i=('eth2','eth3')
        self.assertEqual(M.predictive(p,flow,h,i),M.predictive(p,flow,h,i,.02))
if __name__=='__main__':unittest.main(verbosity=2)
