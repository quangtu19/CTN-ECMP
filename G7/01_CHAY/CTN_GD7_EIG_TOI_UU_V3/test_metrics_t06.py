import unittest
import model as M
from analysis_extra import first_hit_summary
class MetricTests(unittest.TestCase):
    def test_tie_is_independent_of_dictionary_order(self):
        p=dict.fromkeys(reversed(M.HYPOTHESES),.25)
        self.assertEqual(M.map_decision(p)[0],'H_L3')
        self.assertEqual(len(M.map_decision(p)[1]),4)
    def test_near_tie_does_not_change_exact_argmax(self):
        p=dict(zip(M.HYPOTHESES,(.5-5e-13,.5+5e-13,0.,0.)))
        self.assertEqual(M.map_decision(p)[0],'H_SPORT')
        self.assertIn('H_SPORT',M.map_decision(p)[1])
    def test_unreached_and_confident_wrong_remain_visible(self):
        self.assertEqual(first_hit_summary([None,2],8)['restricted_mean_probes'],5)
        p=dict(zip(M.HYPOTHESES,(.99,.003,.003,.004)))
        score=M.scores(p,[dict(sport=41001,dport=33434,egress='eth2')],'eth2',('eth2','eth3'),'H_BOTH')
        self.assertEqual(score['correct'],0);self.assertEqual(score['confidence'],.99)
if __name__=='__main__':unittest.main(verbosity=2)
